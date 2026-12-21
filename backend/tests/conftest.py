from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

os.environ.setdefault(
    "CREDVOICE_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@localhost:5432/credentialing_test",
)
os.environ["CREDVOICE_ENV"] = "test"
os.environ["CREDVOICE_LLM_PROVIDER"] = "rules"
os.environ["CREDVOICE_VOICE_CHANNEL"] = "simulated"
os.environ["CREDVOICE_VERIFICATION_MODE"] = "fixtures"
os.environ["CREDVOICE_SCHEDULER_ENABLED"] = "false"

import httpx
import pytest
from sqlalchemy import text

from app.core.db import Base, get_engine
from app.core.security import login_throttle
from app.main import app

CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        check=True,
        env=os.environ.copy(),
        capture_output=True,
    )


@pytest.fixture(autouse=True)
async def clean_database() -> AsyncIterator[None]:
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with get_engine().begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        for table in CHECKPOINT_TABLES:
            if await conn.scalar(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}):
                await conn.execute(text(f"TRUNCATE {table}"))
    login_throttle.reset()


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def signup(
    client: httpx.AsyncClient, org: str = "Acme Billing", email: str = "admin@acmebilling.com"
) -> dict[str, str]:
    response = await client.post(
        "/api/auth/signup",
        json={
            "organization_name": org,
            "full_name": "Ada Admin",
            "email": email,
            "password": "Sup3r-secret-pw",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def admin(client: httpx.AsyncClient) -> dict[str, str]:
    return await signup(client)
