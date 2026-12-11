"""定时任务（巡检调度）接口回归测试。

覆盖 2026-12-08 的新建定时任务 500：scheduler.next_fire_time 曾访问
APScheduler Job 上不存在的 next_fire_time 属性（应为 next_run_time），
导致 POST /api/schedules 在写回下次触发时间时抛 AttributeError。
"""

import warnings

warnings.filterwarnings("ignore")

import pytest
from httpx import AsyncClient

from test_pipeline import seed_assets


async def create_schedule(client: AsyncClient, auth_headers: dict[str, str], source_id: int) -> dict:
    resp = await client.post(
        "/api/schedules",
        headers=auth_headers,
        json={"source_id": source_id, "name": "每五分钟执行", "cron_expr": "*/5 * * * *", "enabled": True},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_create_schedule_returns_next_fire_time(client: AsyncClient, auth_headers: dict[str, str]):
    _, _, source_id = await seed_assets()
    data = await create_schedule(client, auth_headers, source_id)
    assert data["name"] == "每五分钟执行"
    assert data["cron_expr"] == "*/5 * * * *"
    assert data["next_fire_at"] is not None

    resp = await client.get("/api/schedules", headers=auth_headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1


@pytest.mark.asyncio
async def test_update_schedule_cron_refreshes_next_fire_time(client: AsyncClient, auth_headers: dict[str, str]):
    _, _, source_id = await seed_assets()
    data = await create_schedule(client, auth_headers, source_id)

    resp = await client.patch(
        f"/api/schedules/{data['id']}",
        headers=auth_headers,
        json={"cron_expr": "0 * * * *"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["cron_expr"] == "0 * * * *"
    assert resp.json()["next_fire_at"] is not None


@pytest.mark.asyncio
async def test_create_schedule_with_bad_cron_is_400(client: AsyncClient, auth_headers: dict[str, str]):
    _, _, source_id = await seed_assets()
    resp = await client.post(
        "/api/schedules",
        headers=auth_headers,
        json={"source_id": source_id, "name": "坏表达式", "cron_expr": "not-a-cron", "enabled": True},
    )
    assert resp.status_code == 400, resp.text
