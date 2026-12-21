from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update

from app.agents.runner import runner
from app.core.db import get_sessionmaker
from app.core.enums import WorkflowName
from app.models.call import Call, CallEvent
from app.models.tenant import Tenant
from app.services.audit import Actor
from app.worker import purge_transcripts, run_for_all_tenants
from tests.factories import add_credential, create_enrollment, create_payer, create_provider

# simulator outcomes are deterministic per application reference
APPROVED_REF, DENIED_REF = "APP-1001", "APP-1019"


async def due_enrollment(client, headers, provider_id, payer_id, ref):
    enrollment = await create_enrollment(
        client, headers, provider_id, payer_id, application_ref=ref
    )
    response = await client.patch(
        f"/api/enrollments/{enrollment['id']}",
        headers=headers,
        json={"next_follow_up_on": str(date.today())},
    )
    assert response.status_code == 200, response.text
    return enrollment


async def start(client, headers, name):
    response = await client.post(f"/api/workflows/{name}/runs", headers=headers)
    assert response.status_code == 202, response.text
    # BackgroundTasks finish before the ASGI test transport returns
    detail = await client.get(f"/api/workflow-runs/{response.json()['id']}", headers=headers)
    return detail.json()


async def test_catalogue_lists_both_workflows(client, admin):
    workflows = (await client.get("/api/workflows", headers=admin)).json()
    assert [w["name"] for w in workflows] == ["credential_monitor", "enrollment_followup"]
    assert workflows[0]["runs"] == 0 and workflows[0]["success_rate"] is None
    assert [n["id"] for n in workflows[1]["nodes"]] == [
        "select_due",
        "place_calls",
        "triage",
        "review_gate",
        "update_records",
    ]


async def test_monitor_pauses_for_critical_finding_then_flags_provider(client, admin):
    provider = await create_provider(client, admin, npi="1003000001")
    await add_credential(client, admin, provider["id"], days=-3)

    run = await start(client, admin, "credential_monitor")
    assert run["status"] == "awaiting_approval", run
    statuses = {s["node"]: s["status"] for s in run["steps"]}
    assert statuses == {
        "load": "done",
        "verify_sources": "done",
        "evaluate": "done",
        "approval_gate": "waiting",
        "apply": "pending",
    }
    tasks = run["review_tasks"]
    assert any("expired" in t["title"] for t in tasks)
    assert all(t["kind"] == "credential_alert" and t["status"] == "open" for t in tasks)
    assert (await client.get("/api/reviews", headers=admin)).json()["total"] == len(tasks)

    # the checkpoint lives in Postgres: a fresh pool (as after a restart) still resumes
    await runner.close()
    for i, task in enumerate(tasks):
        response = await client.post(
            f"/api/reviews/{task['id']}/decision", headers=admin, json={"decision": "approve"}
        )
        assert response.status_code == 200, response.text
        status = (await client.get(f"/api/workflow-runs/{run['id']}", headers=admin)).json()
        expected = "completed" if i == len(tasks) - 1 else "awaiting_approval"
        assert status["status"] == expected

    run = (await client.get(f"/api/workflow-runs/{run['id']}", headers=admin)).json()
    assert run["status"] == "completed", run
    assert run["steps_done"] == run["steps_total"] == 5
    assert run["summary"]["flagged"] == len(tasks) and run["summary"]["critical"] >= 1
    provider = (await client.get(f"/api/providers/{provider['id']}", headers=admin)).json()
    assert provider["status"] == "flagged"

    again = await client.post(
        f"/api/reviews/{task['id']}/decision", headers=admin, json={"decision": "approve"}
    )
    assert again.status_code == 409
    workflows = (await client.get("/api/workflows", headers=admin)).json()
    assert workflows[0]["runs"] == 1 and workflows[0]["success_rate"] == 1.0
    actions = {e["action"] for e in (await client.get("/api/audit", headers=admin)).json()["items"]}
    assert {
        "workflow.started",
        "review.approved",
        "provider.flagged",
        "workflow.completed",
    } <= actions


async def test_monitor_without_critical_findings_skips_the_gate(client, admin):
    provider = await create_provider(client, admin, npi="1003000001")
    await add_credential(client, admin, provider["id"], days=400)
    run = await start(client, admin, "credential_monitor")
    assert run["status"] == "completed", run
    gate = next(s for s in run["steps"] if s["node"] == "approval_gate")
    assert gate["status"] == "skipped"
    assert run["review_tasks"] == []


async def test_followup_calls_triage_and_review(client, admin):
    await client.patch("/api/organization", headers=admin, json={"tax_id": "12-3456789"})
    payer = await create_payer(client, admin)
    p1 = await create_provider(client, admin, npi="1003000001")
    p2 = await create_provider(
        client, admin, npi="1104000009", first_name="Ana", last_name="Carter-Smith"
    )
    approved = await due_enrollment(client, admin, p1["id"], payer["id"], APPROVED_REF)
    denied = await due_enrollment(client, admin, p2["id"], payer["id"], DENIED_REF)
    not_due = await create_enrollment(
        client, admin, p1["id"], payer["id"], application_ref="APP-2000"
    )

    run = await start(client, admin, "enrollment_followup")
    assert run["status"] == "awaiting_approval", run
    steps = {s["node"]: s for s in run["steps"]}
    assert steps["place_calls"]["output"]["calls"] == 2
    assert steps["triage"]["output"]["review"] >= 1

    calls = (await client.get("/api/calls", headers=admin)).json()["items"]
    assert {c["enrollment_id"] for c in calls} == {approved["id"], denied["id"]}
    assert all(c["workflow_run_id"] == run["id"] for c in calls)
    assert not_due["id"] not in {c["enrollment_id"] for c in calls}

    tasks = run["review_tasks"]
    denied_task = next(t for t in tasks if t["payload"]["enrollment_id"] == denied["id"])
    assert denied_task["kind"] == "call_result" and denied_task["severity"] == "critical"
    rejected = await client.post(
        f"/api/reviews/{denied_task['id']}/decision", headers=admin, json={"decision": "reject"}
    )
    assert rejected.status_code == 422
    for task in tasks:
        response = await client.post(
            f"/api/reviews/{task['id']}/decision", headers=admin, json={"decision": "approve"}
        )
        assert response.status_code == 200, response.text

    run = (await client.get(f"/api/workflow-runs/{run['id']}", headers=admin)).json()
    assert run["status"] == "completed", run
    assert run["summary"]["calls"] == 2 and run["summary"]["reached_rep"] == 2
    assert run["summary"]["results"] == {"approved": 1, "denied": 1}
    assert (await client.get(f"/api/enrollments/{approved['id']}", headers=admin)).json()[
        "status"
    ] == "approved"
    assert (await client.get(f"/api/enrollments/{denied['id']}", headers=admin)).json()[
        "status"
    ] == "denied"

    dashboard = (await client.get("/api/dashboard", headers=admin)).json()
    assert dashboard["calls_7d"] == 2 and dashboard["open_reviews"] == 0
    assert dashboard["enrollments_due"] == 0 and dashboard["recent_runs"][0]["id"] == run["id"]


async def test_rejected_call_result_schedules_a_new_call(client, admin):
    payer = await create_payer(client, admin)
    provider = await create_provider(client, admin, npi="1003000001")
    enrollment = await due_enrollment(client, admin, provider["id"], payer["id"], DENIED_REF)
    run = await start(client, admin, "enrollment_followup")
    [task] = run["review_tasks"]
    waiting = (await client.get(f"/api/enrollments/{enrollment['id']}", headers=admin)).json()
    assert waiting["next_follow_up_on"] is None and not waiting["is_due"]  # no repeat calls
    assert waiting["events"][0]["kind"] == "call_needs_review"
    response = await client.post(
        f"/api/reviews/{task['id']}/decision",
        headers=admin,
        json={"decision": "reject", "reason": "Rep had the wrong provider"},
    )
    assert response.status_code == 200
    detail = (await client.get(f"/api/enrollments/{enrollment['id']}", headers=admin)).json()
    assert detail["status"] == "submitted"
    assert detail["next_follow_up_on"] == str(date.today() + timedelta(days=1))
    run = (await client.get(f"/api/workflow-runs/{run['id']}", headers=admin)).json()
    assert run["status"] == "completed" and run["summary"]["applied"] == {"rejected": 1}


async def test_one_active_run_per_workflow(client, admin):
    async with get_sessionmaker()() as session:
        tenant = await session.scalar(select(Tenant))
        assert tenant is not None
        await runner.create_run(
            session,
            tenant.id,
            WorkflowName.CREDENTIAL_MONITOR,
            trigger="manual",
            actor=Actor.system("test"),
        )
    response = await client.post("/api/workflows/credential_monitor/runs", headers=admin)
    assert response.status_code == 409


async def test_scheduler_sweep_and_transcript_retention(client, admin):
    payer = await create_payer(client, admin)
    provider = await create_provider(client, admin, npi="1003000001")
    assert await run_for_all_tenants(WorkflowName.ENROLLMENT_FOLLOWUP) == 0  # nothing due
    await due_enrollment(client, admin, provider["id"], payer["id"], APPROVED_REF)
    assert await run_for_all_tenants(WorkflowName.ENROLLMENT_FOLLOWUP) == 1
    runs = (await client.get("/api/workflow-runs", headers=admin)).json()
    assert runs["items"][0]["trigger"] == "schedule"

    async with get_sessionmaker()() as session:
        await session.execute(
            update(Call).values(created_at=datetime.now(UTC) - timedelta(days=400))
        )
        await session.commit()
    assert await purge_transcripts() > 0
    async with get_sessionmaker()() as session:
        assert await session.scalar(select(CallEvent.id).limit(1)) is None
