from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from app.core.db import get_engine
from app.services.expiry import expiry_state, worst
from app.services.npi import is_valid_npi
from tests.conftest import signup
from tests.factories import add_credential, create_provider, npi


def test_npi_check_digit():
    assert is_valid_npi("1234567893")
    assert not is_valid_npi("1234567890")
    assert not is_valid_npi("123456789")
    assert not is_valid_npi("3234567893")


def test_expiry_windows():
    today = date(2026, 1, 1)
    assert expiry_state(None, today) == "no_expiry"
    assert expiry_state(today - timedelta(days=1), today) == "expired"
    assert expiry_state(today, today) == "expiring_30"
    assert expiry_state(today + timedelta(days=45), today) == "expiring_60"
    assert expiry_state(today + timedelta(days=90), today) == "expiring_90"
    assert expiry_state(today + timedelta(days=91), today) == "current"
    assert worst(["ok", "notice", "critical", "warning"]) == "critical"


async def test_provider_crud_and_validation(client, admin):
    bad = await client.post(
        "/api/providers",
        headers=admin,
        json={"first_name": "A", "last_name": "B", "npi": "1234567890"},
    )
    assert bad.status_code == 422

    provider = await create_provider(client, admin)
    assert provider["display_name"] == "Maria Lopez, MD"
    assert provider["worst_severity"] == "ok"

    dup = await client.post(
        "/api/providers",
        headers=admin,
        json={"first_name": "A", "last_name": "B", "npi": provider["npi"]},
    )
    assert dup.status_code == 409

    patched = await client.patch(
        f"/api/providers/{provider['id']}", headers=admin, json={"specialty": "Cardiology"}
    )
    assert patched.json()["specialty"] == "Cardiology"

    listing = await client.get("/api/providers?search=lop", headers=admin)
    assert listing.json()["total"] == 1
    assert (await client.get("/api/providers?search=zzz", headers=admin)).json()["total"] == 0

    deleted = await client.delete(f"/api/providers/{provider['id']}", headers=admin)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/providers/{provider['id']}", headers=admin)).status_code == 404


async def test_credentials_expiry_and_masking(client, admin):
    provider = await create_provider(client, admin)
    pid = provider["id"]
    lic = await add_credential(client, admin, pid, days=20)
    assert lic["expiry_state"] == "expiring_30"
    assert lic["severity"] == "warning"
    assert lic["number_masked"] == "••2345"
    await add_credential(client, admin, pid, kind="dea", number="BL1234563", days=-3, state=None)
    await add_credential(client, admin, pid, kind="board_certification", days=None, state=None)

    detail = (await client.get(f"/api/providers/{pid}", headers=admin)).json()
    assert detail["credential_count"] == 3
    assert detail["worst_severity"] == "critical"
    assert detail["credentials"][0]["kind"] == "dea"

    expiring = (await client.get("/api/credentials/expiring?within_days=30", headers=admin)).json()
    assert [c["kind"] for c in expiring] == ["dea", "state_license"]
    assert expiring[0]["provider_name"] == "Maria Lopez, MD"

    flagged = await client.get("/api/providers?severity=critical", headers=admin)
    assert flagged.json()["total"] == 1

    revealed = await client.post(f"/api/credentials/{lic['id']}/reveal", headers=admin)
    assert revealed.json() == {"number": "Q12345"}
    audit = (await client.get("/api/audit?action=credential.revealed", headers=admin)).json()
    assert audit["total"] == 1

    async with get_engine().connect() as conn:
        raw = await conn.scalar(text("SELECT number FROM credentials WHERE kind = 'dea'"))
    assert "BL1234563" not in raw

    renewed = await client.patch(
        f"/api/credentials/{lic['id']}",
        headers=admin,
        json={"expires_on": str(date.today() + timedelta(days=700))},
    )
    assert renewed.json()["expiry_state"] == "current"


async def test_credential_validation(client, admin):
    provider = await create_provider(client, admin)
    url = f"/api/providers/{provider['id']}/credentials"
    no_state = await client.post(url, headers=admin, json={"kind": "state_license"})
    assert no_state.status_code == 422
    bad_dea = await client.post(url, headers=admin, json={"kind": "dea", "number": "12"})
    assert bad_dea.status_code == 422
    bad_dates = await client.post(
        url,
        headers=admin,
        json={"kind": "dea", "issued_on": "2026-01-02", "expires_on": "2025-01-01"},
    )
    assert bad_dates.status_code == 422


async def test_provider_isolation_and_viewer_is_read_only(client, admin):
    provider = await create_provider(client, admin)
    other = await signup(client, org="Other", email="o@otherorg.com")
    assert (await client.get(f"/api/providers/{provider['id']}", headers=other)).status_code == 404
    assert (await client.get("/api/providers", headers=other)).json()["total"] == 0

    await client.post(
        "/api/users",
        headers=admin,
        json={
            "email": "v@acmebilling.com",
            "full_name": "Vic Viewer",
            "role": "viewer",
            "password": "Viewer-pass-1",
        },
    )
    token = (
        await client.post(
            "/api/auth/login", json={"email": "v@acmebilling.com", "password": "Viewer-pass-1"}
        )
    ).json()["access_token"]
    viewer = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/providers", headers=viewer)).status_code == 200
    blocked = await client.post(
        "/api/providers", headers=viewer, json={"first_name": "A", "last_name": "B", "npi": npi()}
    )
    assert blocked.status_code == 403
