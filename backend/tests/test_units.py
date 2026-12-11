from __future__ import annotations

import json
import warnings
from datetime import datetime, timedelta, timezone

warnings.filterwarnings("ignore")

import pytest

from app.db.seed import BUILTIN_RULES
from app.models.enums import HostResultStatus, LogLevel
from app.models.ops import NotificationChannel
from app.services.cluster import ClusterInput, LogCluster, detect_burst, mask
from app.services.notifier import build_request, send_once
from app.services.parser import LogParser, RuleSpec, infer_level_from_message, parse_timestamp
from app.services.ssh_collector import build_tail_command, decode_output

SAMPLES = {
    "syslog": ("Dec  7 10:00:01 web01 sshd[123]: Failed password for root", "ERROR", "sshd"),
    "nginx_access": ('127.0.0.1 - - [07/Dec/2026:10:00:01 +0800] "GET /health HTTP/1.1" 503 12', "ERROR", ""),
    "nginx_error": ("2026/12/07 10:00:01 [error] 12#0: upstream timed out", "ERROR", ""),
    "generic_iso8601": ("2026-12-07T10:00:01.123Z [ERROR] app.Svc - disk full", "ERROR", "app.Svc"),
    "squid_access": (
        "1796685324.766 0 172.16.236.16 TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070 - HIER_NONE/- text/html",
        "WARN",
        "172.16.236.16",
    ),
}

MULTILINE_SAMPLE = (
    "2026-12-07 10:00:01.123 [main] ERROR com.foo.Svc - boom\n"
    "    at com.foo.Svc.run(Svc.java:42)\n"
    "Caused by: java.lang.NullPointerException"
)


def build(rule: dict) -> LogParser:
    spec = RuleSpec(
        code=rule["code"],
        kind=rule["kind"],
        pattern=rule["pattern"],
        timestamp_format=rule["timestamp_format"],
        level_mapping=json.loads(rule["level_mapping"] or "{}"),
        continuation_pattern=rule["continuation_pattern"],
    )
    return LogParser(spec)


def test_builtin_rules_parse_expected_fields():
    for rule in BUILTIN_RULES:
        parser = build(rule)
        code = rule["code"]
        if code == "logback_java":
            entries = parser.parse(MULTILINE_SAMPLE)
            assert len(entries) == 1, "堆栈续行应归并到单条"
            assert "Caused by" in entries[0].message
            assert entries[0].level == LogLevel.ERROR.value
            assert entries[0].source == "com.foo.Svc"
            continue
        sample, expected_level, expected_source = SAMPLES[code]
        entries = parser.parse(sample)
        assert len(entries) == 1
        assert entries[0].is_parsed is True
        assert entries[0].level == expected_level
        assert entries[0].source == expected_source
        assert entries[0].ts is not None


def test_syslog_iso8601_timestamp_parses():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    entries = parser.parse(
        "2026-10-26T20:30:01.666738+08:00 xjfhnas02 CRON[2847025]: pam_unix(cron:session): session opened for user root"
    )
    assert len(entries) == 1
    assert entries[0].is_parsed is True
    assert entries[0].ts is not None
    assert entries[0].ts.year == 2026
    assert entries[0].source == "CRON"
    assert entries[0].level == LogLevel.INFO.value


def test_syslog_iso8601_timestamp_with_error_keyword():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    entries = parser.parse(
        "2026-10-26T20:30:01.666738+08:00 xjfhnas02 sshd[123]: Failed password for root"
    )
    assert len(entries) == 1
    assert entries[0].is_parsed is True
    assert entries[0].ts is not None
    assert entries[0].source == "sshd"
    assert entries[0].level == LogLevel.ERROR.value


def test_syslog_iso8601_timestamp_variants():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    for line in [
        "2026-10-26T20:30:01Z xjfhnas02 app[1]: started",
        "2026-10-26T20:30:01.123456-05:00 xjfhnas02 app[1]: started",
        "2026-10-26T20:30:01+08:00 xjfhnas02 app[1]: started",
    ]:
        entries = parser.parse(line)
        assert len(entries) == 1, line
        assert entries[0].is_parsed is True, line
        assert entries[0].ts is not None, line


def test_syslog_level_inferred_from_message_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "syslog"))
    cases = [
        ("Dec  7 10:00:01 web01 kernel: Kernel panic - not syncing", LogLevel.FATAL.value),
        ("Dec  7 10:00:01 web01 sshd[123]: Failed password for root", LogLevel.ERROR.value),
        ("Dec  7 10:00:01 web01 app[1]: connection refused by upstream", LogLevel.ERROR.value),
        ("Dec  7 10:00:01 web01 app[1]: warning: disk usage above 90%", LogLevel.WARN.value),
        ("Dec  7 10:00:01 web01 app[1]: deprecated API called by client", LogLevel.WARN.value),
        ("Dec  7 10:00:01 web01 systemd[1]: Started Daily apt download.", LogLevel.INFO.value),
        ("Dec  7 10:00:01 web01 app[1]: debug: cache miss for key user:42", LogLevel.DEBUG.value),
    ]
    for line, expected in cases:
        entries = parser.parse(line)
        assert len(entries) == 1
        assert entries[0].level == expected, line


def test_explicit_level_token_beats_message_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("2026-12-07T10:00:01.123Z [INFO] app.Svc - error count is 0")
    assert len(entries) == 1
    assert entries[0].level == LogLevel.INFO.value


def test_squid_access_parses_epoch_timestamp_and_client():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "squid_access"))
    entries = parser.parse(
        "1796685324.766 0 172.16.236.16 TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070 - HIER_NONE/- text/html"
    )
    assert len(entries) == 1
    assert entries[0].is_parsed is True
    assert entries[0].ts == datetime(2026, 12, 7, 23, 15, 24, 766000, tzinfo=timezone.utc)
    assert entries[0].source == "172.16.236.16"
    assert entries[0].level == LogLevel.WARN.value
    assert entries[0].message == "TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070 - HIER_NONE/- text/html"
    assert entries[0].raw_text.startswith("1796685324.766")


def test_squid_access_parses_human_readable_and_iso_timestamps():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "squid_access"))
    lines = "\n".join(
        [
            "2026-12-10 18:24:32.711 180009 10.18.13.22 TCP_TUNNEL/200 6976 CONNECT gplog.zijieapi.com:443 - HIER_DIRECT/218.12.78.90 -",
            "2026-12-10T18:24:34.577+08:00 148080 10.17.13.33 TCP_DENIED/403 41927 CONNECT daily-cloudcode-pa.googleapis.com:443 - HIER_DIRECT/172.217.115.4 -",
            "[10/Dec/2026:18:24:36 +0800] 1134 10.16.16.112 TCP_MISS/502 5850 CONNECT chatgpt.com:443 - HIER_DIRECT/172.64.155.209 -",
        ]
    )
    entries = parser.parse(lines)
    assert len(entries) == 3
    assert all(e.is_parsed for e in entries)
    assert all(e.ts is not None for e in entries)
    assert entries[0].ts.year == 2026 and entries[0].ts.month == 12 and entries[0].ts.day == 10
    assert entries[0].ts.hour == 18 and entries[0].ts.minute == 24 and entries[0].ts.second == 32
    assert entries[0].source == "10.18.13.22"
    assert entries[0].level == LogLevel.INFO.value
    assert entries[0].message.startswith("TCP_TUNNEL/200")
    assert entries[1].level == LogLevel.WARN.value
    assert entries[1].source == "10.17.13.33"
    assert entries[2].level == LogLevel.ERROR.value
    assert entries[2].source == "10.16.16.112"


def test_squid_fallback_works_even_under_other_rules():
    # 即使日志源绑定的是 syslog / generic_iso8601 / logback_java，Squid 格式行也能自动识别时间戳、客户端 IP 与状态码级别
    line = "2026-12-10 18:52:19.331  64978 10.18.13.22 TCP_TUNNEL/200 351 CONNECT feishu.doubao.com:443 - HIER_DIRECT/101.72.218.198 -"
    for rule_code in ("syslog", "generic_iso8601", "nginx_access", "logback_java"):
        parser = build(next(r for r in BUILTIN_RULES if r["code"] == rule_code))
        entries = parser.parse(line)
        assert len(entries) == 1
        assert entries[0].is_parsed is True
        assert entries[0].ts is not None
        assert entries[0].ts.hour == 18 and entries[0].ts.minute == 52 and entries[0].ts.second == 19
        assert entries[0].source == "10.18.13.22"
        assert entries[0].message.startswith("TCP_TUNNEL/200")


def test_squid_access_level_by_status():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "squid_access"))
    ok = parser.parse(
        "1796685326.947 90787 172.16.12.232 TCP_TUNNEL/200 6082 CONNECT daily-cloudcode-pa.googleapis.com:443 - HIER_DIRECT/172.217.117.4 -"
    )
    assert len(ok) == 1
    assert ok[0].is_parsed is True
    assert ok[0].level == LogLevel.INFO.value
    assert ok[0].source == "172.16.12.232"
    err = parser.parse(
        "1796685327.100 12 172.16.236.16 TCP_MISS/500 1234 GET http://example.com/ - HIER_NONE/- text/html"
    )
    assert err[0].level == LogLevel.ERROR.value


def test_epoch_timestamp_parsing():
    assert parse_timestamp("1796685324.766", "epoch") == datetime(
        2026, 12, 7, 23, 15, 24, 766000, tzinfo=timezone.utc
    )
    assert parse_timestamp("1796685324", "epoch") == datetime(2026, 12, 7, 23, 15, 24, tzinfo=timezone.utc)
    # 无显式格式时，纯数字时间戳也按 epoch 走 fallback
    assert parse_timestamp("1796685324.766", "") is not None
    # fmt=epoch 时若日志实际为可读日期也应自动回退解析成功
    human_ts = parse_timestamp("2026-12-10 18:24:32.711", "epoch")
    assert human_ts is not None and human_ts.hour == 18 and human_ts.minute == 24
    assert parse_timestamp("not-a-timestamp", "epoch") is None
    assert parse_timestamp("123", "epoch") is None  # 超出 2000-2100 的合理范围


def test_keyword_inference_matches_underscore_joined_tokens():
    # 下划线/连字符拼接的词（如 TCP_DENIED）之前因 \b 匹配不上而误判 INFO
    assert infer_level_from_message("TCP_DENIED/403 3878 CONNECT 38.244.21.29:8070") == LogLevel.ERROR.value
    assert infer_level_from_message("ERR_CONNECTION_REFUSED by upstream") == LogLevel.ERROR.value
    # 复数/派生词不误判
    assert infer_level_from_message("3 errors occurred") == LogLevel.INFO.value
    assert infer_level_from_message("erroneous input ignored") == LogLevel.INFO.value


def _channel(kind: str) -> NotificationChannel:
    return NotificationChannel(group_id=1, kind=kind, name="test")


def test_build_request_accepts_url_aliases_and_wecom():
    for config in (
        {"url": "https://example.com/hook"},
        {"webhook_url": "https://example.com/hook"},
        {"webhook": "https://example.com/hook"},
    ):
        url, _, body = build_request(_channel("feishu"), config, "hi")
        assert url == "https://example.com/hook"
        assert body["msg_type"] == "text"
    # 企业微信格式支持
    url, _, body = build_request(_channel("wecom"), {"url": "https://qyapi.weixin.qq.com/hook"}, "alert")
    assert url == "https://qyapi.weixin.qq.com/hook"
    assert body == {"msgtype": "text", "text": {"content": "alert"}}
    # url 优先于别名
    url, _, _ = build_request(
        _channel("feishu"), {"url": "https://a.example", "webhook": "https://b.example"}, "hi"
    )
    assert url == "https://a.example"
    # 钉钉加签仍走 secret
    url, _, body = build_request(
        _channel("dingtalk"),
        {"url": "https://oapi.dingtalk.com/robot/send?access_token=x", "secret": "SEC1"},
        "hi",
    )
    assert "timestamp=" in url and "sign=" in url
    assert body["msgtype"] == "text"


@pytest.mark.asyncio
async def test_send_once_without_url_raises():
    with pytest.raises(ValueError, match="缺少 url 配置"):
        await send_once(_channel("feishu"), {}, "hi")


def test_unmatched_line_level_inferred_from_keywords():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("something failed badly on node 3")
    assert len(entries) == 1
    assert entries[0].is_parsed is False
    assert entries[0].level == LogLevel.ERROR.value


def test_singleline_unmatched_line_is_unparsed():
    parser = build(next(r for r in BUILTIN_RULES if r["code"] == "generic_iso8601"))
    entries = parser.parse("not a structured log line")
    assert len(entries) == 1
    assert entries[0].is_parsed is False
    assert entries[0].raw_text == "not a structured log line"


def test_cluster_conservation_and_secondary_bucket_merging():
    base = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    # 两组同长度（6 token）、同首词（Connection）但后续不同的异常，应各自聚合而非拆成单条碎片
    inputs = [
        ClusterInput(level="ERROR", message="Connection timeout calling redis server 10.0.0.1", host_id=1, ts=base),
        *[
            ClusterInput(level="ERROR", message=f"Connection refused opening mysql database 10.0.0.{i}", host_id=1, ts=base)
            for i in range(5)
        ],
    ]
    results = LogCluster(threshold=0.7, limit=20).fit(inputs)
    assert len(results) == 2
    assert results[0].count == 5
    assert results[1].count == 1
    assert sum(r.count for r in results) == len(inputs)


def test_crypto_jwt_fallback_and_legacy_compatibility():
    from app.core.crypto import CredentialCipher

    legacy_cipher = CredentialCipher(master_key="")
    legacy_token = legacy_cipher.encrypt("old-ssh-password")

    upgraded_cipher = CredentialCipher(master_key="", fallback_secret="my-prod-jwt-secret")
    # 仍可平滑解密升级前用默认密钥加密的密文
    assert upgraded_cipher.decrypt(legacy_token) == "old-ssh-password"
    # 新加密使用 JWT 派生密钥，旧默认密钥无法解开
    new_token = upgraded_cipher.encrypt("new-ssh-password")
    assert upgraded_cipher.decrypt(new_token) == "new-ssh-password"
    from app.core.crypto import CredentialDecryptError

    with pytest.raises(CredentialDecryptError):
        legacy_cipher.decrypt(new_token)


def test_ai_desensitize_masks_third_party_ips_even_with_host_terms():
    from app.services.ai import desensitize

    raw = "host 10.0.0.10 user root failed connecting to upstream 172.16.88.99"
    masked = desensitize(raw, {"10.0.0.10": "HOST_1", "root": "USER_1"})
    assert "10.0.0.10" not in masked
    assert "root" not in masked
    assert "172.16.88.99" not in masked
    assert "HOST_1" in masked and "USER_1" in masked and "IP_1" in masked


def test_burst_detection():
    base = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
    inputs = [
        ClusterInput(level="ERROR", message="timeout calling upstream service", host_id=1, ts=base + timedelta(seconds=i))
        for i in range(6)
    ]
    results = LogCluster().fit(inputs)
    detect_burst(results, window_minutes=5, threshold=5)
    assert results[0].is_burst is True
    detect_burst(results, window_minutes=5, threshold=100)
    assert results[0].is_burst is False


def test_mask_replaces_variables():
    assert mask("ip 10.0.0.1:3306 count 42 uuid 550e8400-e29b-41d4-a716-446655440000") == "ip <*> count <*> uuid <*>"


def test_tail_command_quotes_path():
    assert build_tail_command("/var/log/app.log", 100, False) == "tail -n 100 /var/log/app.log"
    assert build_tail_command("/var/log/app.log", 100, True) == "sudo -n tail -n 100 /var/log/app.log"


def test_tail_command_prevents_injection():
    dangerous = build_tail_command("/tmp/a; rm -rf /", 10, False)
    assert dangerous == "tail -n 10 '/tmp/a; rm -rf /'"
    assert dangerous.startswith("tail -n 10 '") and dangerous.endswith("'")


def test_decode_output_counts_invalid_bytes():
    lines, invalid = decode_output(b"hello world\nsecond line")
    assert lines == ["hello world", "second line"]
    assert invalid == 0


async def test_llm_config_db_overrides_env(seeded_app):
    from app.db.session import get_session_factory
    from app.models.settings import SystemSetting
    from app.services.llm_settings import load_llm_config, save_llm_config

    async with get_session_factory()() as session:
        await save_llm_config(
            session,
            base_url="https://llm.example.com/v1",
            model="test-model",
            timeout_seconds=12,
            api_key="sk-test-secret-key",
        )
        await session.commit()
        stored = await session.get(SystemSetting, "llm_api_key")
        assert stored is not None
        assert stored.value != "sk-test-secret-key", "API Key must be stored encrypted"
        assert stored.value not in ("", "sk-test-secret-key")

    async with get_session_factory()() as session:
        config = await load_llm_config(session)
    assert config.api_key == "sk-test-secret-key"
    assert config.base_url == "https://llm.example.com/v1"
    assert config.model == "test-model"
    assert config.timeout_seconds == 12


async def test_llm_config_empty_api_key_keeps_existing(seeded_app):
    from app.db.session import get_session_factory
    from app.services.llm_settings import load_llm_config, save_llm_config

    async with get_session_factory()() as session:
        await save_llm_config(session, api_key="sk-first-key")
        await session.commit()
        await save_llm_config(session, base_url="https://llm.example.com/v1", api_key="")
        await session.commit()
        config = await load_llm_config(session)
    assert config.api_key == "sk-first-key"
    assert config.base_url == "https://llm.example.com/v1"


async def test_settings_llm_endpoints(client, auth_headers):
    response = await client.get("/api/settings/llm", headers=auth_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configured_in"] == "env"
    assert body["api_key_configured"] is False
    assert body["api_key_preview"] == ""
    assert "api_key" not in body, "API Key must never be returned"

    bad = await client.put(
        "/api/settings/llm",
        json={"base_url": "not-a-url", "model": "gpt-4o-mini", "timeout_seconds": 30},
        headers=auth_headers,
    )
    assert bad.status_code == 422

    saved = await client.put(
        "/api/settings/llm",
        json={
            "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini",
            "timeout_seconds": 5,
            "api_key": "sk-test-invalid-key-1234",
        },
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["configured_in"] == "db"
    assert body["api_key_configured"] is True
    assert body["api_key_preview"] == "...1234"

    kept = await client.put(
        "/api/settings/llm",
        json={"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "timeout_seconds": 5, "api_key": ""},
        headers=auth_headers,
    )
    assert kept.status_code == 200
    assert kept.json()["api_key_preview"] == "...1234", "空 API Key 应保留原有密钥"

    tested = await client.post("/api/settings/llm/test", headers=auth_headers)
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["ok"] is False, "无效 Key 不应测试通过"
    assert result["message"], "应返回中文错误信息"
    assert "sk-test-invalid" not in result["message"]


async def test_settings_llm_test_without_key_returns_chinese_error(client, auth_headers):
    tested = await client.post("/api/settings/llm/test", headers=auth_headers)
    assert tested.status_code == 200, tested.text
    result = tested.json()
    assert result["ok"] is False
    assert "未配置大模型 API Key" in result["message"]


async def test_settings_llm_requires_auth(client):
    response = await client.get("/api/settings/llm")
    assert response.status_code == 401
