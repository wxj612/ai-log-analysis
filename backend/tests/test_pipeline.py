from __future__ import annotations

import json
import warnings

warnings.filterwarnings("ignore")

import pytest
from httpx import AsyncClient

from app.db.session import get_session_factory
from app.models.assets import Host, HostGroup, LogSource
from app.models.enums import RuleKind, TaskStatus
from app.models.tasks import AnalysisReport, CollectionTask
from app.services.orchestrator import Orchestrator, get_orchestrator
from app.services.ssh_collector import HostTarget
from sqlalchemy import select

import app.services.orchestrator as orchestrator_module


JAVA_LOG = (
    "2026-12-07 10:00:01.123 [main] ERROR com.foo.OrderService - order fetch failed\n"
    "    at com.foo.OrderService.run(OrderService.java:42)\n"
    "Caused by: java.net.ConnectException: Connection refused\n"
    "2026-12-07 10:00:02.500 [main] ERROR com.foo.OrderService - order fetch failed\n"
    "    at com.foo.OrderService.run(OrderService.java:42)\n"
    "Caused by: java.net.ConnectException: Connection refused\n"
    "2026-12-07 10:00:03.900 [main] WARN com.foo.Cache - cache miss for key 12345\n"
)


class FakeAiClient:
    async def complete(self, system: str, user: str) -> str:
        return json.dumps(
            {
                "root_cause": "下游订单服务连接被拒绝",
                "confidence": 0.91,
                "suggestions": ["检查订单服务端口", "核对防火墙策略"],
            }
        )


async def fake_collect(target, path, scope_lines, timeout=None):
    from app.services.ssh_collector import CollectResult
    from app.models.enums import HostResultStatus

    return CollectResult(
        host_id=target.host_id,
        status=HostResultStatus.SUCCESS.value,
        lines=[line for line in JAVA_LOG.splitlines() if line.strip()],
        line_count=6,
        duration_ms=12,
    )


async def seed_assets() -> tuple[int, int, int]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        group = HostGroup(name="web-group", description="test")
        session.add(group)
        await session.flush()
        from app.core.crypto import get_cipher

        host = Host(
            group_id=group.id,
            name="web-01",
            address="10.0.0.10",
            port=22,
            username="root",
            credential_cipher=get_cipher().encrypt("secret"),
        )
        session.add(host)
        await session.flush()
        rule = await session.scalar(select(__import__("app.models.assets", fromlist=["x"]).ParsingRule).where(
            __import__("app.models.assets", fromlist=["x"]).ParsingRule.code == "logback_java"
        ))
        source = LogSource(group_id=group.id, rule_id=rule.id, name="app-log", path="/var/log/app.log")
        session.add(source)
        await session.flush()
        await session.commit()
        return group.id, host.id, source.id


@pytest.mark.asyncio
async def test_full_pipeline_produces_report(client, auth_headers, monkeypatch):
    group_id, host_id, source_id = await seed_assets()

    monkeypatch.setattr(orchestrator_module, "collect_host_logs", fake_collect)
    from app.services.ai import AiAnalysisService

    async def fake_analyze(self, patterns, group_name="", path="", desensitize_terms=None):
        result = AiAnalysisService._parse(
            json.dumps({"root_cause": "下游订单服务连接被拒绝", "confidence": 0.91, "suggestions": ["检查订单服务端口"]})
        )
        return result

    monkeypatch.setattr(AiAnalysisService, "analyze", fake_analyze)

    orchestrator = Orchestrator()
    task_id = await orchestrator.create_task(source_id=source_id, host_ids=[host_id])
    await orchestrator.run_task(task_id)

    async with get_session_factory()() as session:
        task = await session.get(CollectionTask, task_id)
        report = await session.scalar(select(AnalysisReport).where(AnalysisReport.task_id == task_id))

    assert task.status == TaskStatus.DONE.value
    assert report is not None
    assert report.ai_status == "success"
    assert "订单服务" in report.root_cause
    assert report.confidence == pytest.approx(0.91)

    response = await client.get(f"/api/reports/{report.id}", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["patterns"], "应生成异常模式"
    assert body["patterns"][0]["count"] >= 2

    export = await client.get(f"/api/reports/{report.id}/export", headers=auth_headers)
    assert export.status_code == 200
    assert "根因推断" in export.text

    all_entries = (await client.get(f"/api/reports/{report.id}/log-entries", headers=auth_headers)).json()
    assert len(all_entries) == 3
    # 默认第一页第一条必须是最新的日志（10:00:03.900），最后一条是最早的日志（10:00:01.123）
    assert "cache miss" in all_entries[0]["message"]
    assert all_entries[0]["ts"] > all_entries[-1]["ts"]

    asc_entries = (await client.get(f"/api/reports/{report.id}/log-entries?order=asc", headers=auth_headers)).json()
    assert asc_entries[0]["ts"] < asc_entries[-1]["ts"]

    search = await client.get(f"/api/reports/{report.id}/log-entries?keyword=order", headers=auth_headers)
    assert search.status_code == 200
    assert any("order" in entry["message"] for entry in search.json())

    # 验证历史未解析的 Squid 记录可在启动修复函数中自动补齐时间戳与来源
    from app.db.seed import repair_unparsed_log_entries
    from app.models.tasks import LogEntry

    async with get_session_factory()() as session:
        session.add(
            LogEntry(
                task_id=task_id,
                host_id=host_id,
                ts=None,
                level="INFO",
                source="",
                message="2026-12-10 18:52:19.331  64978 10.18.13.22 TCP_TUNNEL/200 351 CONNECT feishu.doubao.com:443 - HIER_DIRECT/101.72.218.198 -",
                raw_text="2026-12-10 18:52:19.331  64978 10.18.13.22 TCP_TUNNEL/200 351 CONNECT feishu.doubao.com:443 - HIER_DIRECT/101.72.218.198 -",
                is_parsed=False,
            )
        )
        await session.commit()
        repaired = await repair_unparsed_log_entries(session)
        assert repaired == 1

    refreshed = (await client.get(f"/api/reports/{report.id}/log-entries", headers=auth_headers)).json()
    assert refreshed[0]["source"] == "10.18.13.22"
    assert refreshed[0]["is_parsed"] is True
    assert refreshed[0]["ts"] is not None


@pytest.mark.asyncio
async def test_unauthenticated_request_rejected(client):
    response = await client.get("/api/hosts")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_host_crud_hides_credential(client, auth_headers):
    created = await client.post(
        "/api/host-groups", json={"name": "db-group", "description": "数据库组"}, headers=auth_headers
    )
    assert created.status_code == 201
    group_id = created.json()["id"]

    host = await client.post(
        "/api/hosts",
        json={
            "group_id": group_id,
            "name": "db-01",
            "address": "10.0.0.20",
            "port": 22,
            "username": "root",
            "credential": "super-secret",
        },
        headers=auth_headers,
    )
    assert host.status_code == 201
    body = host.json()
    assert "credential" not in body
    assert "super-secret" not in json.dumps(body, ensure_ascii=False)

    listed = await client.get("/api/hosts", headers=auth_headers)
    assert listed.status_code == 200
    assert all("credential" not in listing for listing in listed.json())


@pytest.mark.asyncio
async def test_alert_dispatch_and_new_features(client, auth_headers, monkeypatch):
    group_id, host_id, source_id = await seed_assets()

    # 配置一个企业微信告警渠道并 mock send_once
    sent_messages: list[str] = []
    import app.services.notifier as notifier_module

    async def fake_send_once(channel, config, content):
        sent_messages.append(content)

    monkeypatch.setattr(notifier_module, "send_once", fake_send_once)
    monkeypatch.setattr(orchestrator_module, "collect_host_logs", fake_collect)

    from app.services.ai import AiAnalysisService

    async def fake_analyze(self, patterns, group_name="", path="", desensitize_terms=None):
        return AiAnalysisService._parse(
            json.dumps({"root_cause": "连接被拒绝", "confidence": 0.85, "suggestions": ["重启下游"]})
        )

    async def fake_ask(self, question, patterns, root_cause="", suggestions=None, group_name="", path="", desensitize_terms=None):
        return f"排查建议：执行 ss -tlnp 检查端口（针对：{question}）"

    monkeypatch.setattr(AiAnalysisService, "analyze", fake_analyze)
    monkeypatch.setattr(AiAnalysisService, "ask", fake_ask)

    ch_resp = await client.post(
        "/api/notification-channels",
        headers=auth_headers,
        json={"group_id": group_id, "kind": "wecom", "name": "企微值班群", "config": {"url": "https://qyapi.example/hook"}},
    )
    assert ch_resp.status_code == 201, ch_resp.text

    orchestrator = Orchestrator()
    task_id = await orchestrator.create_task(source_id=source_id, host_ids=[host_id])
    await orchestrator.run_task(task_id)

    # 验证告警已自动触发并记录到告警历史
    assert len(sent_messages) == 1
    assert "连接被拒绝" in sent_messages[0]
    alerts_resp = await client.get("/api/notification-channels/alerts", headers=auth_headers)
    assert alerts_resp.status_code == 200
    assert len(alerts_resp.json()) == 1
    assert alerts_resp.json()[0]["status"] == "success"

    # 验证大盘统计接口
    dash = await client.get("/api/dashboard/summary", headers=auth_headers)
    assert dash.status_code == 200
    assert dash.json()["total_hosts"] == 1
    assert dash.json()["alerts_7d"] == 1

    # 获取报告并测试重新解析、差异对比、AI 追问
    rep_id = (await client.get(f"/api/collection-tasks/{task_id}/report-id", headers=auth_headers)).json()["report_id"]
    assert rep_id is not None

    reparse_resp = await client.post(f"/api/reports/{rep_id}/reparse", headers=auth_headers)
    assert reparse_resp.status_code == 200
    assert reparse_resp.json()["parsed_entries"] >= 3

    diff_resp = await client.get(f"/api/reports/{rep_id}/diff", headers=auth_headers)
    assert diff_resp.status_code == 200
    assert len(diff_resp.json()["new_patterns"]) >= 1

    ask_resp = await client.post(
        f"/api/reports/{rep_id}/ask",
        headers=auth_headers,
        json={"question": "如何检查端口监听？"},
    )
    assert ask_resp.status_code == 200
    assert "ss -tlnp" in ask_resp.json()["answer"]

    # 验证在线正则调试器 & 非法正则拦截
    bad_rule = await client.post(
        "/api/parsing-rules",
        headers=auth_headers,
        json={"code": "bad", "name": "坏正则", "kind": "single", "pattern": "(?P<unclosed"},
    )
    assert bad_rule.status_code == 422

    squid_rule = next(r for r in (await client.get("/api/parsing-rules", headers=auth_headers)).json() if r["code"] == "squid_access")
    play_resp = await client.post(
        "/api/parsing-rules/test",
        headers=auth_headers,
        json={
            "kind": squid_rule["kind"],
            "pattern": squid_rule["pattern"],
            "timestamp_format": squid_rule["timestamp_format"],
            "level_mapping": json.loads(squid_rule["level_mapping"]),
            "sample_text": "2026-12-10 18:24:32.711 180009 10.18.13.22 TCP_TUNNEL/200 6976 CONNECT gplog.zijieapi.com:443 - HIER_DIRECT/218.12.78.90 -",
        },
    )
    assert play_resp.status_code == 200
    play_body = play_resp.json()
    assert play_body["parsed_entries"] == 1
    assert play_body["entries"][0]["ts"] is not None
    assert play_body["entries"][0]["source"] == "10.18.13.22"

    # 验证修改密码接口
    pwd_resp = await client.post(
        "/api/auth/change-password",
        headers=auth_headers,
        json={"old_password": "wrong", "new_password": "newpassword123"},
    )
    assert pwd_resp.status_code == 400
    pwd_ok = await client.post(
        "/api/auth/change-password",
        headers=auth_headers,
        json={"old_password": "admin12345", "new_password": "newpassword123"},
    )
    assert pwd_ok.status_code == 200
