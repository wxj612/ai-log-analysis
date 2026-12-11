from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from app.core.config import settings

if TYPE_CHECKING:
    from app.services.llm_settings import LlmConfig

IP_PATTERN = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
DOMAIN_PATTERN = re.compile(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}\b")

SYSTEM_PROMPT = (
    "你是资深 SRE 专家。基于给定的异常日志模式，输出 JSON，字段包含 "
    "root_cause（根因推断字符串）、confidence（0 到 1 的置信度数字）、"
    "suggestions（处置建议字符串数组）。只输出 JSON，不要输出其他内容。"
)

QA_SYSTEM_PROMPT = (
    "你是资深 SRE 与系统故障排查专家。基于当前日志分析报告的异常模式、根因推断与样本，"
    "用简洁、可落地的中文回答运维工程师的追问（可给出具体排查命令、配置检查项或验证步骤）。"
    "输出 JSON，字段仅包含 answer（回答内容字符串，可使用 Markdown 格式）。只输出 JSON。"
)


@dataclass
class PatternBrief:
    template: str
    level: str
    count: int
    host_count: int
    first_seen: str = ""
    last_seen: str = ""
    is_burst: bool = False
    samples: list[str] = field(default_factory=list)


@dataclass
class AiResult:
    root_cause: str = ""
    confidence: float = 0.0
    suggestions: list[str] = field(default_factory=list)
    raw_response: str = ""


class AiClient(Protocol):
    async def complete(self, system: str, user: str) -> str: ...


def build_desensitizer(terms: dict[str, str]) -> dict[str, str]:
    return {term: replacement for term, replacement in terms.items() if term}


def desensitize(text: str, terms: dict[str, str]) -> str:
    result = text
    for term, replacement in sorted(terms.items(), key=lambda kv: len(kv[0]), reverse=True):
        result = result.replace(term, replacement)
    seen_ips: dict[str, str] = {}

    def replace_ip(match: re.Match[str]) -> str:
        ip = match.group(0)
        if ip not in seen_ips:
            seen_ips[ip] = f"IP_{len(seen_ips) + 1}" if terms else f"HOST_{len(seen_ips) + 1}"
        return seen_ips[ip]

    result = IP_PATTERN.sub(replace_ip, result)
    if terms:
        return result
    return DOMAIN_PATTERN.sub("DOMAIN", result)


def build_prompt(patterns: list[PatternBrief], group_name: str = "", path: str = "") -> str:
    lines = [
        f"主机组: {group_name or 'unknown'}",
        f"日志路径: {path or 'unknown'}",
        "异常模式按出现次数降序排列：",
    ]
    for index, pattern in enumerate(patterns, start=1):
        lines.append(
            f"{index}. [{pattern.level}] 次数={pattern.count} 主机数={pattern.host_count} "
            f"突增={pattern.is_burst} 模板={pattern.template}"
        )
        for sample in pattern.samples[:2]:
            lines.append(f"   样本: {sample[:500]}")
    lines.append("请给出根因推断、置信度与处置建议。")
    return "\n".join(lines)


class AiAnalysisService:
    def __init__(self, client: AiClient | None = None, config: LlmConfig | None = None) -> None:
        self._client = client
        self._config = config

    def _get_client(self) -> AiClient:
        if self._client is not None:
            return self._client
        from openai import AsyncOpenAI

        config = self._config
        api_key = config.api_key if config is not None else settings.llm_api_key
        base_url = config.base_url if config is not None else settings.llm_base_url
        model = config.model if config is not None else settings.llm_model
        timeout = config.timeout_seconds if config is not None else settings.llm_timeout_seconds
        if not api_key:
            raise AiAnalysisError("未配置大模型 API Key，请在 AI 设置中配置")
        openai_client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=float(timeout),
            max_retries=max(0, int(settings.llm_max_retries)),
        )

        class OpenAIClientAdapter:
            async def complete(self, system: str, user: str) -> str:
                response = await openai_client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    response_format={"type": "json_object"},
                )
                return response.choices[0].message.content or ""

        self._client = OpenAIClientAdapter()
        return self._client

    async def analyze(
        self,
        patterns: list[PatternBrief],
        group_name: str = "",
        path: str = "",
        desensitize_terms: dict[str, str] | None = None,
    ) -> AiResult:
        terms = build_desensitizer(desensitize_terms or {})
        safe_patterns = self._desensitize_patterns(patterns, terms)
        user_prompt = build_prompt(safe_patterns, group_name=desensitize(group_name, terms), path=path)
        try:
            client = self._get_client()
            raw = await client.complete(SYSTEM_PROMPT, user_prompt)
        except AiAnalysisError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AiAnalysisError(f"大模型调用失败: {exc}") from exc
        return self._parse(raw)

    async def ask(
        self,
        question: str,
        patterns: list[PatternBrief],
        root_cause: str = "",
        suggestions: list[str] | None = None,
        group_name: str = "",
        path: str = "",
        desensitize_terms: dict[str, str] | None = None,
    ) -> str:
        import json

        terms = build_desensitizer(desensitize_terms or {})
        safe_patterns = self._desensitize_patterns(patterns, terms)
        context_lines = [
            build_prompt(safe_patterns, group_name=desensitize(group_name, terms), path=path),
            f"已有根因推断: {desensitize(root_cause or '暂无', terms)}",
            f"已有处置建议: {', '.join(desensitize(s, terms) for s in (suggestions or [])) or '暂无'}",
            f"工程师追问: {desensitize(question.strip(), terms)}",
        ]
        try:
            client = self._get_client()
            raw = await client.complete(QA_SYSTEM_PROMPT, "\n".join(context_lines))
        except AiAnalysisError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AiAnalysisError(f"大模型调用失败: {exc}") from exc
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match is not None:
            try:
                payload: dict[str, Any] = json.loads(match.group(0))
                answer = str(payload.get("answer") or payload.get("response") or "").strip()
                if answer:
                    return answer[:8000]
            except (TypeError, ValueError):
                pass
        return raw.strip()[:8000]

    @staticmethod
    def _desensitize_patterns(patterns: list[PatternBrief], terms: dict[str, str]) -> list[PatternBrief]:
        return [
            PatternBrief(
                template=desensitize(pattern.template, terms),
                level=pattern.level,
                count=pattern.count,
                host_count=pattern.host_count,
                first_seen=pattern.first_seen,
                last_seen=pattern.last_seen,
                is_burst=pattern.is_burst,
                samples=[desensitize(sample, terms) for sample in pattern.samples],
            )
            for pattern in patterns
        ]

    @staticmethod
    def _parse(raw: str) -> AiResult:
        import json

        result = AiResult(raw_response=raw)
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match is None:
            return result
        try:
            payload: dict[str, Any] = json.loads(match.group(0))
        except (TypeError, ValueError):
            return result
        result.root_cause = str(payload.get("root_cause", ""))[:4000]
        try:
            result.confidence = max(0.0, min(1.0, float(payload.get("confidence", 0.0))))
        except (TypeError, ValueError):
            result.confidence = 0.0
        suggestions = payload.get("suggestions")
        if isinstance(suggestions, list):
            result.suggestions = [str(item)[:1000] for item in suggestions[:20]]
        elif isinstance(suggestions, str):
            result.suggestions = [suggestions[:1000]]
        return result


class AiAnalysisError(Exception):
    pass
