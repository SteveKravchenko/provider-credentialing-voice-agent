"""enrollment_followup: select_due → place_calls ⟂ → triage → review_gate ⟂ → update_records."""

from __future__ import annotations

import itertools
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from app.agents.tracking import NodeResult, tracked
from app.core.db import get_sessionmaker
from app.core.enums import CallStatus, ReviewStatus
from app.models.call import Call
from app.models.enrollment import Enrollment
from app.models.tenant import Tenant
from app.models.workflow import ReviewTask
from app.services.audit import Actor
from app.services.enrollments import due_for_follow_up
from app.services.reviews import triage_call
from app.voice.service import dial

ACTOR = Actor.system("enrollment_followup")
MAX_CALLS_PER_RUN = 25
LIVE = (CallStatus.QUEUED, CallStatus.IN_PROGRESS)


class FollowupState(TypedDict, total=False):
    tenant_id: str
    run_id: str
    enrollment_ids: list[str]
    call_ids: list[str]
    review_task_ids: list[str]
    triage: dict[str, int]
    summary: dict[str, Any]


async def select_due(state: dict[str, Any]) -> NodeResult:
    async with get_sessionmaker()() as session:
        due = await due_for_follow_up(
            session, uuid.UUID(state["tenant_id"]), limit=MAX_CALLS_PER_RUN
        )
    ids = [str(e.id) for e in due]
    return {"enrollment_ids": ids}, {"due": len(ids)}


async def place_calls(state: dict[str, Any]) -> NodeResult:
    run_id = uuid.UUID(state["run_id"])
    async with get_sessionmaker()() as session:
        tenant = await session.get_one(Tenant, uuid.UUID(state["tenant_id"]))
        for eid in state.get("enrollment_ids", []):
            existing = await session.scalar(
                select(Call.id).where(
                    Call.workflow_run_id == run_id, Call.enrollment_id == uuid.UUID(eid)
                )
            )
            if existing:
                continue  # resumed run: never dial twice
            enrollment = await session.get(Enrollment, uuid.UUID(eid))
            if enrollment is None:
                continue
            await dial(session, enrollment, tenant, ACTOR, workflow_run_id=run_id)
            await session.commit()
        calls = list(await session.scalars(select(Call).where(Call.workflow_run_id == run_id)))
    pending = [str(c.id) for c in calls if c.status in LIVE]
    if pending:
        interrupt({"waiting_for_calls": pending})
    statuses: dict[str, int] = {}
    for c in calls:
        statuses[c.status] = statuses.get(c.status, 0) + 1
    hold = sum(c.hold_seconds for c in calls)
    return {"call_ids": [str(c.id) for c in calls]}, {
        "calls": len(calls),
        "statuses": statuses,
        "hold_minutes": round(hold / 60, 1),
    }


async def triage(state: dict[str, Any]) -> NodeResult:
    run_id = uuid.UUID(state["run_id"])
    counts: dict[str, int] = {"auto_applied": 0, "review": 0, "retry": 0}
    async with get_sessionmaker()() as session:
        tenant = await session.get_one(Tenant, uuid.UUID(state["tenant_id"]))
        calls = await session.scalars(
            select(Call).where(Call.workflow_run_id == run_id, Call.applied.is_(None))
        )
        for call in calls.unique():
            counts[await triage_call(session, call, tenant, run_id=run_id)] += 1
        await session.commit()
    return {"triage": counts}, counts


async def review_gate(state: dict[str, Any]) -> NodeResult:
    run_id = uuid.UUID(state["run_id"])
    async with get_sessionmaker()() as session:
        tasks = list(await session.scalars(select(ReviewTask).where(ReviewTask.run_id == run_id)))
    ids = [str(t.id) for t in tasks]
    if not ids:
        return {"review_task_ids": []}, {"skipped": True, "reason": "nothing needs review"}
    if any(t.status == ReviewStatus.OPEN for t in tasks):
        interrupt({"review_task_ids": ids})
    return {"review_task_ids": ids}, {"review_tasks": len(ids)}


async def update_records(state: dict[str, Any]) -> NodeResult:
    run_id = uuid.UUID(state["run_id"])
    async with get_sessionmaker()() as session:
        calls = list(
            (await session.scalars(select(Call).where(Call.workflow_run_id == run_id))).unique()
        )
    applied: dict[str, int] = {}
    for c in calls:
        key = c.applied or "none"
        applied[key] = applied.get(key, 0) + 1
    results: dict[str, int] = {}
    for c in calls:
        if c.outcome_status:
            results[c.outcome_status] = results.get(c.outcome_status, 0) + 1
    summary = {
        "due": len(state.get("enrollment_ids", [])),
        "calls": len(calls),
        "reached_rep": sum(1 for c in calls if c.outcome_status),
        "hold_minutes": round(sum(c.hold_seconds for c in calls) / 60, 1),
        "results": results,
        "applied": applied,
    }
    return {"summary": summary}, summary


def build() -> StateGraph:  # type: ignore[type-arg]
    graph = StateGraph(FollowupState)
    nodes = [
        ("select_due", select_due),
        ("place_calls", place_calls),
        ("triage", triage),
        ("review_gate", review_gate),
        ("update_records", update_records),
    ]
    for name, fn in nodes:
        graph.add_node(name, tracked(name, fn))  # type: ignore[call-overload]
    graph.add_edge(START, "select_due")
    for (a, _), (b, _) in itertools.pairwise(nodes):
        graph.add_edge(a, b)
    graph.add_edge("update_records", END)
    return graph
