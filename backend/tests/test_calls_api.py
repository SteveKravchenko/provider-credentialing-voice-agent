from __future__ import annotations

from tests.factories import create_enrollment, create_payer, create_provider


async def test_place_call_and_read_transcript(client, admin):
    await client.patch("/api/organization", headers=admin, json={"tax_id": "12-3456789"})
    provider = await create_provider(client, admin, npi="1003000001")
    payer = await create_payer(client, admin)
    enrollment = await create_enrollment(client, admin, provider["id"], payer["id"])

    response = await client.post(f"/api/enrollments/{enrollment['id']}/calls", headers=admin)
    assert response.status_code == 201, response.text
    call = response.json()
    assert call["status"] == "completed"
    assert call["channel"] == "simulated"
    assert call["outcome_status"] in {
        "approved",
        "in_review",
        "pending_info",
        "denied",
        "not_found",
    }
    assert call["confidence"] > 0
    assert call["hold_seconds"] > 0
    speakers = {e["speaker"] for e in call["events"]}
    assert {"agent", "ivr", "rep", "system"} <= speakers
    disclosures = [e for e in call["events"] if e["kind"] == "disclosure"]
    assert len(disclosures) == 1
    # identifiers keyed into the phone menu are not echoed into the transcript text
    assert all("1003000001" not in e["text"] for e in call["events"] if e["kind"] == "dtmf")

    listed = (
        await client.get(f"/api/calls?enrollment_id={enrollment['id']}", headers=admin)
    ).json()
    assert listed["total"] == 1
    assert listed["items"][0]["summary"].startswith("Payer reports")
    audit = (await client.get("/api/audit?action=call.completed", headers=admin)).json()
    assert audit["total"] == 1
