from __future__ import annotations

from datetime import date, timedelta

from app.core.db import get_sessionmaker
from app.services.enrollments import due_for_follow_up
from tests.conftest import signup
from tests.factories import create_enrollment, create_payer, create_provider


async def test_payer_crud(client, admin):
    payer = await create_payer(
        client, admin, ivr_profile={"menu": [{"match": ["provider"], "digits": "2"}]}
    )
    assert payer["ivr_profile"]["menu"][0]["digits"] == "2"
    bad = await client.post(
        "/api/payers",
        headers=admin,
        json={"name": "Bad", "ivr_profile": {"menu": [{"match": ["x"], "digits": "abc"}]}},
    )
    assert bad.status_code == 422
    updated = await client.patch(
        f"/api/payers/{payer['id']}", headers=admin, json={"followup_interval_days": 7}
    )
    assert updated.json()["followup_interval_days"] == 7
    assert len((await client.get("/api/payers", headers=admin)).json()) == 1


async def test_enrollment_lifecycle_and_follow_up_schedule(client, admin):
    provider = await create_provider(client, admin)
    payer = await create_payer(client, admin, followup_interval_days=10)
    enrollment = await create_enrollment(client, admin, provider["id"], payer["id"])
    assert enrollment["next_follow_up_on"] == str(date.today() + timedelta(days=10))
    assert enrollment["days_in_process"] == 30
    assert enrollment["payer_name"] == "Lone Star Health Plan"

    pending = await client.patch(
        f"/api/enrollments/{enrollment['id']}", headers=admin, json={"status": "pending_info"}
    )
    assert pending.json()["next_follow_up_on"] == str(date.today() + timedelta(days=7))

    approved = await client.patch(
        f"/api/enrollments/{enrollment['id']}",
        headers=admin,
        json={"status": "approved", "effective_date": "2027-01-01"},
    )
    body = approved.json()
    assert body["status"] == "approved"
    assert body["effective_date"] == "2027-01-01"
    assert body["next_follow_up_on"] is None

    await client.post(
        f"/api/enrollments/{enrollment['id']}/notes", headers=admin, json={"text": "Welcome letter"}
    )
    detail = (await client.get(f"/api/enrollments/{enrollment['id']}", headers=admin)).json()
    kinds = [e["kind"] for e in detail["events"]]
    assert kinds == ["note", "status_changed", "status_changed", "created"]
    assert detail["events"][1]["to_status"] == "approved"

    in_use = await client.delete(f"/api/payers/{payer['id']}", headers=admin)
    assert in_use.status_code == 409


async def test_due_list_and_filters(client, admin):
    provider = await create_provider(client, admin)
    payer = await create_payer(client, admin)
    due = await create_enrollment(client, admin, provider["id"], payer["id"])
    await client.patch(
        f"/api/enrollments/{due['id']}",
        headers=admin,
        json={"next_follow_up_on": str(date.today() - timedelta(days=1))},
    )
    await create_enrollment(client, admin, provider["id"], payer["id"], status="not_submitted")

    listed = (await client.get("/api/enrollments?due=true", headers=admin)).json()
    assert [e["id"] for e in listed["items"]] == [due["id"]]
    assert listed["items"][0]["is_due"] is True
    assert (await client.get("/api/enrollments?open_only=true", headers=admin)).json()["total"] == 1
    assert (await client.get("/api/enrollments", headers=admin)).json()["total"] == 2

    me = (await client.get("/api/auth/me", headers=admin)).json()
    async with get_sessionmaker()() as session:
        rows = await due_for_follow_up(session, me["organization"]["id"])
    assert [str(r.id) for r in rows] == [due["id"]]


async def test_enrollments_are_tenant_scoped(client, admin):
    provider = await create_provider(client, admin)
    payer = await create_payer(client, admin)
    enrollment = await create_enrollment(client, admin, provider["id"], payer["id"])
    other = await signup(client, org="Other", email="o@otherorg.com")
    assert (
        await client.get(f"/api/enrollments/{enrollment['id']}", headers=other)
    ).status_code == 404
    cross = await client.post(
        "/api/enrollments",
        headers=other,
        json={"provider_id": provider["id"], "payer_id": payer["id"]},
    )
    assert cross.status_code == 404
