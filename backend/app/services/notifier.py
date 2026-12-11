from __future__ import annotations

import asyncio
import json
import hashlib
import hmac
import base64
import time
import urllib.parse
from dataclasses import dataclass

from sqlalchemy import select

import httpx

from app.core.config import settings
from app.core.crypto import get_cipher
from app.models.assets import HostGroup, LogSource
from app.models.enums import AlertStatus, ChannelKind
from app.models.ops import AlertRecord, NotificationChannel
from app.models.tasks import AbnormalPattern, AnalysisReport, CollectionTask

MAX_RETRIES = 3
RETRY_INTERVAL = 5


@dataclass
class AlertPayload:
    group_name: str
    source_name: str
    new_patterns: list[AbnormalPattern]
    burst_patterns: list[AbnormalPattern]
    report_id: int
    root_cause: str = ""


def build_content(payload: AlertPayload) -> str:
    lines = [
        "【AI 日志异常告警】",
        f"主机组: {payload.group_name}",
        f"日志源: {payload.source_name}",
        f"报告: #{payload.report_id}",
    ]
    if payload.root_cause:
        lines.append(f"AI 根因推断: {payload.root_cause[:300]}")
    if payload.new_patterns:
        lines.append(f"新增异常 ({len(payload.new_patterns)} 项):")
        for pattern in payload.new_patterns[:5]:
            lines.append(f"- [{pattern.level}] {pattern.template} (次数={pattern.count}, 主机数={pattern.host_count})")
    if payload.burst_patterns:
        lines.append(f"突增异常 ({len(payload.burst_patterns)} 项):")
        for pattern in payload.burst_patterns[:5]:
            lines.append(f"- [{pattern.level}] {pattern.template} (次数={pattern.count}, 主机数={pattern.host_count})")
    return "\n".join(lines)


def sign_dingtalk(secret: str) -> tuple[str, str]:
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(secret.encode(), string_to_sign.encode(), digestmod=hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
    return timestamp, sign


def channel_url(config: dict) -> str:
    """取渠道的 Webhook 地址。

    后端认 url，但前端表单占位示例长期写的是 webhook，不少已建渠道
    存的也是 {"webhook": "..."}，导致测试时报“通知渠道缺少 url 配置”。
    兼容三者，url 优先。
    """
    for key in ("url", "webhook_url", "webhook"):
        value = (config.get(key) or "").strip()
        if value:
            return value
    return ""


def build_request(channel: NotificationChannel, config: dict, content: str) -> tuple[str, dict, dict]:
    url = channel_url(config)
    secret = config.get("secret", "")
    kind = channel.kind
    if kind == ChannelKind.DINGTALK.value:
        timestamp, sign = sign_dingtalk(secret) if secret else ("", "")
        sep = "&" if "?" in url else "?"
        target = f"{url}{sep}timestamp={timestamp}&sign={sign}" if secret else url
        return target, {"Content-Type": "application/json"}, {"msgtype": "text", "text": {"content": content}}
    if kind == ChannelKind.FEISHU.value:
        return url, {"Content-Type": "application/json"}, {"msg_type": "text", "content": {"text": content}}
    if kind == ChannelKind.WECOM.value:
        return url, {"Content-Type": "application/json"}, {"msgtype": "text", "text": {"content": content}}
    return url, {"Content-Type": "application/json"}, {"text": content, "content": content}


async def send_once(channel: NotificationChannel, config: dict, content: str) -> None:
    url, headers, body = build_request(channel, config, content)
    if not url:
        raise ValueError("通知渠道缺少 url 配置")
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(url, json=body, headers=headers)
        response.raise_for_status()
        # 钉钉 / 飞书 / 企微在 token 或签名错误时仍返回 HTTP 200，需检查业务错误码
        if channel.kind in {ChannelKind.DINGTALK.value, ChannelKind.FEISHU.value, ChannelKind.WECOM.value}:
            try:
                data = response.json()
            except ValueError:
                data = None
            if isinstance(data, dict):
                errcode = data.get("errcode", data.get("code", 0))
                if errcode not in (0, "0", None):
                    errmsg = data.get("errmsg") or data.get("msg") or str(data)
                    raise RuntimeError(f"Webhook 返回错误({errcode}): {errmsg}")


async def dispatch_alert(session, channel: NotificationChannel, payload: AlertPayload) -> bool:
    content = build_content(payload)
    try:
        config = json.loads(get_cipher().decrypt(channel.config_cipher)) if channel.config_cipher else {}
    except Exception:
        config = {}
    if not isinstance(config, dict):
        config = {}
    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            await send_once(channel, config, content)
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"[:500]
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_INTERVAL)
            continue
        session.add(AlertRecord(report_id=payload.report_id, channel_id=channel.id, status=AlertStatus.SUCCESS.value, retry_count=attempt - 1))
        return True
    session.add(AlertRecord(report_id=payload.report_id, channel_id=channel.id, status=AlertStatus.FAILED.value, retry_count=MAX_RETRIES, error_message=last_error))
    return False


async def check_and_alert(session_factory, task_id: int) -> None:
    async with session_factory() as session:
        task = await session.get(CollectionTask, task_id)
        if task is None:
            return
        report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))
        if report is None:
            return
        source = await session.get(LogSource, task.source_id)
        if source is None:
            return
        previous = await session.scalar(
            select(AnalysisReport)
            .join(CollectionTask, CollectionTask.id == AnalysisReport.task_id)
            .where(CollectionTask.source_id == task.source_id, AnalysisReport.id < report.id)
            .order_by(AnalysisReport.id.desc())
        )
        old_templates = set()
        if previous is not None:
            old_templates = {p.template for p in await session.scalars(select(AbnormalPattern).where(AbnormalPattern.task_id == previous.task_id))}
        patterns = list(await session.scalars(select(AbnormalPattern).where(AbnormalPattern.task_id == task_id)))
        new_patterns = [p for p in patterns if p.template not in old_templates]
        burst_patterns = [p for p in patterns if p.is_burst]
        if not new_patterns and not burst_patterns:
            return
        channels = list(await session.scalars(select(NotificationChannel).where(NotificationChannel.group_id == source.group_id, NotificationChannel.enabled == True)))
        if not channels:
            return
        group = await session.get(HostGroup, source.group_id)
        payload = AlertPayload(
            group_name=group.name if group else "",
            source_name=source.name,
            new_patterns=new_patterns,
            burst_patterns=burst_patterns,
            report_id=report.id,
            root_cause=report.root_cause or "",
        )
        for channel in channels:
            await dispatch_alert(session, channel, payload)
        await session.commit()
