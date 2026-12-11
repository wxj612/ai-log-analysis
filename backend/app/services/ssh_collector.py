from __future__ import annotations

import asyncio
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path

import asyncssh

from app.core.config import settings
from app.models.enums import HostResultStatus

STAGE_CONNECT = "connect"
STAGE_AUTH = "auth"
STAGE_COMMAND = "command"
STAGE_UNKNOWN = "unknown"


class CollectError(Exception):
    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.message = message


@dataclass
class HostTarget:
    host_id: int
    address: str
    port: int = 22
    username: str = ""
    credential: str = ""
    use_sudo: bool = False


@dataclass
class CollectResult:
    host_id: int
    status: str = HostResultStatus.PENDING.value
    lines: list[str] = field(default_factory=list)
    line_count: int = 0
    duration_ms: int = 0
    error_message: str = ""
    stage: str = STAGE_UNKNOWN
    invalid_bytes: int = 0


def _build_auth_kwargs(target: HostTarget, known_hosts: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "host": target.address,
        "port": target.port,
        "username": target.username or None,
        "known_hosts": known_hosts,
    }
    credential = target.credential or ""
    if "PRIVATE KEY" in credential:
        kwargs["client_keys"] = [asyncssh.import_private_key(credential)]
    elif credential:
        kwargs["password"] = credential
    return kwargs


def _known_hosts_option() -> object:
    if not settings.ssh_verify_host_key:
        return None
    path = Path(settings.ssh_known_hosts_path).expanduser()
    if path.exists():
        return str(path)
    return None


def build_tail_command(path: str, scope_lines: int, use_sudo: bool) -> str:
    quoted = shlex.quote(path)
    command = f"tail -n {max(1, int(scope_lines))} {quoted}"
    if use_sudo:
        command = f"sudo -n {command}"
    return command


def _classify(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, asyncssh.PermissionDenied):
        return STAGE_AUTH, "SSH 认证失败"
    if isinstance(exc, asyncssh.ConnectionLost):
        return STAGE_CONNECT, "SSH 连接中断"
    if isinstance(exc, (asyncssh.DisconnectError, asyncssh.ChannelOpenError)):
        return STAGE_CONNECT, f"SSH 连接失败: {exc}"
    if isinstance(exc, OSError):
        return STAGE_CONNECT, f"主机不可达: {exc}"
    if isinstance(exc, asyncssh.ProcessError):
        return STAGE_COMMAND, f"命令执行失败: {exc.stderr.strip() or exc.reason}"
    return STAGE_UNKNOWN, f"{type(exc).__name__}: {exc}"


def decode_output(raw: bytes) -> tuple[list[str], int]:
    invalid = len(raw) - len(raw.decode("utf-8", errors="ignore").encode("utf-8", errors="ignore"))
    text = raw.decode("utf-8", errors="ignore")
    lines = [line for line in text.splitlines() if line.strip()]
    return lines, max(0, invalid)


async def open_connection(target: HostTarget, timeout: float | None = None) -> asyncssh.SSHClientConnection:
    kwargs = _build_auth_kwargs(target, _known_hosts_option())
    timeout = timeout if timeout is not None else float(settings.host_timeout_seconds)
    try:
        return await asyncio.wait_for(asyncssh.connect(**kwargs), timeout=timeout)
    except asyncio.TimeoutError as exc:
        raise CollectError(STAGE_CONNECT, f"连接超时（{timeout:.0f} 秒）") from exc
    except Exception as exc:  # noqa: BLE001
        stage, message = _classify(exc)
        raise CollectError(stage, message) from exc


async def test_connection(target: HostTarget, timeout: float = 5.0) -> tuple[bool, str, str]:
    started = time.perf_counter()
    try:
        conn = await open_connection(target, timeout=timeout)
    except CollectError as exc:
        return False, exc.stage, exc.message
    try:
        await conn.run("echo ok", check=True)
    except Exception as exc:  # noqa: BLE001
        stage, message = _classify(exc)
        return False, stage, message
    finally:
        conn.close()
        await conn.wait_closed()
    return True, STAGE_COMMAND, "连接正常"


async def collect_host_logs(
    target: HostTarget,
    path: str,
    scope_lines: int,
    timeout: float | None = None,
) -> CollectResult:
    started = time.perf_counter()
    result = CollectResult(host_id=target.host_id)
    command = build_tail_command(path, scope_lines, target.use_sudo)
    try:
        conn = await open_connection(target, timeout=timeout)
    except CollectError as exc:
        result.status = (
            HostResultStatus.AUTH_FAILED.value
            if exc.stage == STAGE_AUTH
            else HostResultStatus.UNREACHABLE.value
        )
        result.stage = exc.stage
        result.error_message = exc.message
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result
    try:
        completed = await asyncio.wait_for(conn.run(command), timeout=timeout)
    except asyncio.TimeoutError:
        result.status = HostResultStatus.TIMEOUT.value
        result.stage = STAGE_COMMAND
        result.error_message = f"采集超时（{timeout:.0f} 秒）"
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result
    except Exception as exc:  # noqa: BLE001
        stage, message = _classify(exc)
        result.status = HostResultStatus.READ_FAILED.value
        result.stage = stage
        result.error_message = message
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result
    finally:
        conn.close()
        await conn.wait_closed()

    if completed.exit_status != 0:
        stderr = (completed.stderr or "").strip()
        result.status = HostResultStatus.READ_FAILED.value
        result.stage = STAGE_COMMAND
        result.error_message = stderr or f"命令退出码 {completed.exit_status}"
        result.duration_ms = int((time.perf_counter() - started) * 1000)
        return result

    raw = completed.stdout.encode("utf-8", errors="ignore") if isinstance(completed.stdout, str) else completed.stdout
    lines, invalid = decode_output(raw)
    result.lines = lines
    result.line_count = len(lines)
    result.invalid_bytes = invalid
    result.status = HostResultStatus.SUCCESS.value
    result.stage = STAGE_COMMAND
    result.duration_ms = int((time.perf_counter() - started) * 1000)
    return result
