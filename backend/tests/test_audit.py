from __future__ import annotations

from sqlalchemy import text

from app.core.db import get_engine


async def test_audit_chain_records_and_detects_tampering(client, admin):
    await client.patch("/api/organization", headers=admin, json={"name": "Acme Renamed"})
    log = await client.get("/api/audit", headers=admin)
    assert log.status_code == 200
    actions = [e["action"] for e in log.json()["items"]]
    assert actions == ["organization.updated", "organization.created"]

    verified = (await client.get("/api/audit/verify", headers=admin)).json()
    assert verified == {"valid": True, "entries": 2, "broken_at": None}

    async with get_engine().begin() as conn:
        await conn.execute(
            text(
                'UPDATE audit_log SET data = \'{"name": "forged"}\' '
                "WHERE action = 'organization.updated'"
            )
        )
    tampered = (await client.get("/api/audit/verify", headers=admin)).json()
    assert tampered["valid"] is False
    assert tampered["broken_at"] == 2


async def test_health_endpoints(client):
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    ready = (await client.get("/readyz")).json()
    assert ready["status"] == "ready"
    response = await client.get("/healthz")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-request-id" in response.headers
