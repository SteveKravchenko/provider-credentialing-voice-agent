"""Production guards, response headers and single-runner scheduling."""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from sqlalchemy import text

import app.main as main_module
import app.worker as worker
from app.core.config import Settings
from app.core.db import get_engine
from app.worker import _lock_key, ensure_leie_loaded, exclusive

STRONG = "x" * 40


def production(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "env": "production",
        "secret_key": STRONG,
        "encryption_key": Fernet.generate_key().decode(),
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_production_settings_refuse_unsafe_values():
    assert production().env == "production"
    with pytest.raises(ValidationError, match="SECRET_KEY must be set"):
        production(secret_key="dev-only-secret-change-me-0123456789abcdef")
    with pytest.raises(ValidationError, match="at least 32"):
        production(secret_key="short")
    with pytest.raises(ValidationError, match="ENCRYPTION_KEY"):
        production(encryption_key=None)
    twilio = {
        "voice_channel": "twilio",
        "twilio_account_sid": "AC123",
        "twilio_auth_token": "token",
        "twilio_from_number": "+15125550100",
        "public_base_url": "https://credvoice.example.com",
    }
    assert production(**twilio).voice_channel == "twilio"
    with pytest.raises(ValidationError, match="signature checks"):
        production(**twilio, validate_twilio_signature=False)
    with pytest.raises(ValidationError, match="must be https"):
        production(**{**twilio, "public_base_url": "http://credvoice.example.com"})
    with pytest.raises(ValidationError, match="ENCRYPTION_KEY"):
        production(encryption_key="  ")
    # an empty key lets the SDK fall back to ANTHROPIC_API_KEY or a CLI login
    assert Settings(_env_file=None, anthropic_api_key="").anthropic_api_key is None


async def test_security_headers(client):
    page = await client.get("/healthz")
    assert page.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "strict-transport-security" not in page.headers
    api = await client.get("/api/workflows")
    assert "content-security-policy" not in api.headers
    assert api.headers["x-content-type-options"] == "nosniff"


def test_production_app_hides_api_docs(monkeypatch):
    monkeypatch.setattr(main_module, "get_settings", production)
    app = main_module.create_app()
    paths = {getattr(route, "path", "") for route in app.routes}
    assert "/api/docs" not in paths
    assert "/api/openapi.json" not in paths


async def test_scheduled_jobs_run_on_one_replica_at_a_time():
    calls: list[str] = []

    async def job(label: str) -> str:
        calls.append(label)
        return label

    assert await exclusive("demo", job, "first") == "first"
    async with get_engine().connect() as raw:
        other = await raw.execution_options(isolation_level="AUTOCOMMIT")
        await other.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _lock_key("demo")})
        try:
            assert await exclusive("demo", job, "second") is None
        finally:
            await other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _lock_key("demo")})
    assert await exclusive("demo", job, "third") == "third"
    assert calls == ["first", "third"]


async def test_live_install_loads_the_exclusion_list_once(monkeypatch):
    loads: list[str] = []

    async def fake_refresh() -> None:
        loads.append("refresh")

    monkeypatch.setattr(worker, "refresh_leie", fake_refresh)
    await ensure_leie_loaded()  # fixtures mode: nothing to do
    monkeypatch.setattr(worker.get_settings(), "verification_mode", "live")
    async with get_engine().begin() as conn:
        has_import = await conn.scalar(text("SELECT count(*) FROM dataset_imports"))
    await ensure_leie_loaded()
    assert loads == ([] if has_import else ["refresh"])
