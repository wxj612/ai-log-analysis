from __future__ import annotations

import warnings
from collections.abc import AsyncIterator

warnings.filterwarnings("ignore")

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

import app.models as models
from app.core.config import settings
from app.core.crypto import init_cipher
from app.core.security import hash_password
from app.db.session import dispose_engine, get_session_factory, init_engine
from app.models.assets import User

TEST_DB_URL = "sqlite+aiosqlite:///./pytest.db"
settings.database_url = TEST_DB_URL
settings.jwt_secret_key = "test-secret-key-012345678901234567890123"
settings.credential_master_key = "test-master-key"
settings.admin_username = "admin"
settings.admin_password = "admin12345"


async def reset_database() -> None:
    await dispose_engine()
    engine = init_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.run_sync(models.Base.metadata.drop_all)
        await conn.run_sync(models.Base.metadata.create_all)
    async with get_session_factory()() as session:
        session.add(
            User(
                username=settings.admin_username,
                password_hash=hash_password(settings.admin_password),
            )
        )
        await session.commit()


@pytest_asyncio.fixture
async def seeded_app() -> AsyncIterator[tuple]:
    await reset_database()
    init_cipher(settings.credential_master_key, settings.credential_key_version)
    from app.db.seed import seed_parsing_rules
    from app.main import app as fastapi_app

    async with get_session_factory()() as session:
        await seed_parsing_rules(session)
    async with fastapi_app.router.lifespan_context(fastapi_app):
        yield fastapi_app
    await dispose_engine()


@pytest_asyncio.fixture
async def client(seeded_app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=seeded_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict[str, str]:
    response = await client.post(
        "/api/auth/login", json={"username": settings.admin_username, "password": settings.admin_password}
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
