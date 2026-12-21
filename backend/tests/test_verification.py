from __future__ import annotations

import httpx
import pytest

from app.core.db import get_sessionmaker
from app.services.verification import oig
from app.services.verification.nppes import LiveNppesClient
from tests.factories import add_credential, create_provider

LOPEZ = "1003000001"
CARTER = "1104000009"
HUGHES = "1306000005"


@pytest.fixture
async def leie():
    async with get_sessionmaker()() as session:
        await oig.import_sample(session)


def by_source(results):
    return {r["source"]: r for r in results if r["credential_id"] is None}


async def test_clean_provider_verifies(client, admin, leie):
    provider = await create_provider(client, admin, npi=LOPEZ, taxonomy_code="207Q00000X")
    await add_credential(client, admin, provider["id"], days=300)
    results = (await client.post(f"/api/providers/{provider['id']}/verify", headers=admin)).json()
    sources = by_source(results)
    assert sources["nppes"]["outcome"] == "verified"
    assert sources["oig_leie"]["outcome"] == "verified"
    board = [r for r in results if r["credential_id"]]
    assert board[0]["outcome"] == "verified"
    detail = (await client.get(f"/api/providers/{provider['id']}", headers=admin)).json()
    assert detail["credentials"][0]["verification_status"] == "verified"
    history = await client.get(f"/api/providers/{provider['id']}/verifications", headers=admin)
    assert len(history.json()) == 3


async def test_name_mismatch_and_unknown_npi(client, admin, leie):
    carter = await create_provider(
        client, admin, first_name="James", last_name="Carter", npi=CARTER
    )
    sources = by_source(
        (await client.post(f"/api/providers/{carter['id']}/verify", headers=admin)).json()
    )
    assert sources["nppes"]["outcome"] == "mismatch"
    assert sources["nppes"]["details"]["issues"][0]["field"] == "last_name"

    unknown = await create_provider(client, admin, first_name="Daniel", last_name="Kim")
    sources = by_source(
        (await client.post(f"/api/providers/{unknown['id']}/verify", headers=admin)).json()
    )
    assert sources["nppes"]["outcome"] == "not_found"


async def test_oig_exclusion_by_npi_and_possible_name_match(client, admin, leie):
    hughes = await create_provider(
        client, admin, first_name="Robert", last_name="Hughes", npi=HUGHES
    )
    sources = by_source(
        (await client.post(f"/api/providers/{hughes['id']}/verify", headers=admin)).json()
    )
    assert sources["oig_leie"]["outcome"] == "excluded"

    gary = await create_provider(client, admin, first_name="Gary", last_name="Whitfield")
    sources = by_source(
        (await client.post(f"/api/providers/{gary['id']}/verify", headers=admin)).json()
    )
    assert sources["oig_leie"]["outcome"] == "mismatch"

    linda = await create_provider(client, admin, first_name="Linda", last_name="Marsh")
    sources = by_source(
        (await client.post(f"/api/providers/{linda['id']}/verify", headers=admin)).json()
    )
    assert sources["oig_leie"]["outcome"] == "verified"  # reinstated


async def test_expired_licence_and_missing_exclusion_list(client, admin):
    provider = await create_provider(client, admin, npi=LOPEZ)
    cred = await add_credential(client, admin, provider["id"], days=-10)
    results = (await client.post(f"/api/providers/{provider['id']}/verify", headers=admin)).json()
    assert by_source(results)["oig_leie"]["outcome"] == "error"
    board = next(r for r in results if r["credential_id"] == cred["id"])
    assert board["outcome"] == "mismatch"
    status = (await client.get("/api/verification-sources/oig", headers=admin)).json()
    assert status["imported"] is False


async def test_live_nppes_client_parses_registry_and_retries():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        assert request.url.params["number"] == LOPEZ
        return httpx.Response(
            200,
            json={
                "result_count": 1,
                "results": [
                    {
                        "number": LOPEZ,
                        "basic": {"first_name": "MARIA", "last_name": "LOPEZ", "status": "A"},
                        "taxonomies": [{"code": "207Q00000X", "desc": "Family", "primary": True}],
                    }
                ],
            },
        )

    client = LiveNppesClient("https://registry.example/api/", httpx.MockTransport(handler))
    record = await client.lookup(LOPEZ)
    assert record is not None and record.last_name == "LOPEZ"
    assert calls["n"] == 2

    empty = LiveNppesClient(
        "https://registry.example/api/",
        httpx.MockTransport(lambda r: httpx.Response(200, json={"result_count": 0, "results": []})),
    )
    assert await empty.lookup("1234567893") is None


def test_leie_csv_parsing():
    rows = oig.parse_csv(oig.SAMPLE.read_text())
    assert len(rows) == 4
    hughes = rows[0]
    assert hughes.npi == HUGHES and str(hughes.excluded_on) == "2026-08-15"
    assert rows[1].npi is None
    assert rows[3].reinstated_on is not None
