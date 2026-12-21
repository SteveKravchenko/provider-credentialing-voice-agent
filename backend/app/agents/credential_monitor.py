"""credential_monitor: load → verify_sources → evaluate → approval_gate ⟂ → apply."""

from __future__ import annotations

import itertools
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.tracking import NodeResult, tracked
from app.core.db import get_sessionmaker
from app.core.enums import (
    ProviderStatus,
    ReviewKind,
    ReviewStatus,
    Severity,
    VerificationOutcome,
)
from app.models.provider import Provider
from app.models.verification import Verification
from app.models.workflow import ReviewTask
from app.services.audit import Actor
from app.services.expiry import days_until, expiry_state, rank, severity_of
from app.services.verification.service import verify_provider

ACTOR = Actor.system("credential_monitor")
KIND_LABEL = {
    "state_license": "state licence",
    "dea": "DEA registration",
    "cds": "CDS registration",
    "board_certification": "board certification",
    "malpractice_insurance": "malpractice insurance",
    "caqh_attestation": "CAQH attestation",
}


class MonitorState(TypedDict, total=False):
    tenant_id: str
    run_id: str
    provider_ids: list[str]
    findings: list[dict[str, Any]]
    review_task_ids: list[str]
    summary: dict[str, Any]


async def load(state: dict[str, Any]) -> NodeResult:
    async with get_sessionmaker()() as session:
        ids = await session.scalars(
            select(Provider.id).where(
                Provider.tenant_id == uuid.UUID(state["tenant_id"]),
                Provider.status != ProviderStatus.INACTIVE,
            )
        )
        provider_ids = [str(i) for i in ids]
    return {"provider_ids": provider_ids}, {"providers": len(provider_ids)}


async def verify_sources(state: dict[str, Any]) -> NodeResult:
    counts: dict[str, int] = {}
    async with get_sessionmaker()() as session:
        for pid in state.get("provider_ids", []):
            provider = await session.scalar(
                select(Provider)
                .where(Provider.id == uuid.UUID(pid))
                .options(selectinload(Provider.credentials))
            )
            if provider is None:
                continue
            for row in await verify_provider(session, provider, ACTOR):
                counts[row.outcome] = counts.get(row.outcome, 0) + 1
            await session.commit()
    return {}, {"checks": sum(counts.values()), "outcomes": counts}


def _verification_findings(provider: Provider, rows: list[Verification]) -> list[dict[str, Any]]:
    findings = []
    for row in rows:
        if row.outcome in (VerificationOutcome.VERIFIED, VerificationOutcome.MANUAL_REQUIRED):
            continue
        issues = row.details.get("issues", [])
        critical = row.outcome in (
            VerificationOutcome.EXCLUDED,
            VerificationOutcome.NOT_FOUND,
        ) or any(i.get("severity") == "critical" for i in issues)
        severity = Severity.CRITICAL if critical else Severity.WARNING
        if row.outcome == VerificationOutcome.ERROR:
            severity = Severity.NOTICE
        findings.append(
            {
                "provider_id": str(provider.id),
                "provider_name": provider.display_name,
                "severity": severity,
                "kind": f"verification:{row.source}",
                "title": f"{provider.display_name}: {row.summary}",
                "detail": row.summary,
            }
        )
    return findings


async def evaluate(state: dict[str, Any]) -> NodeResult:
    findings: list[dict[str, Any]] = []
    async with get_sessionmaker()() as session:
        for pid in state.get("provider_ids", []):
            provider = await session.scalar(
                select(Provider)
                .where(Provider.id == uuid.UUID(pid))
                .options(selectinload(Provider.credentials))
            )
            if provider is None:
                continue
            for credential in provider.credentials:
                sev = severity_of(expiry_state(credential.expires_on))
                if sev == Severity.OK:
                    continue
                days = days_until(credential.expires_on) or 0
                label = KIND_LABEL.get(credential.kind, credential.kind)
                where = f" ({credential.state})" if credential.state else ""
                when = f"expired {-days} days ago" if days < 0 else f"expires in {days} days"
                findings.append(
                    {
                        "provider_id": pid,
                        "provider_name": provider.display_name,
                        "severity": sev,
                        "kind": f"expiry:{credential.kind}",
                        "title": f"{provider.display_name}: {label}{where} {when}",
                        "detail": (
                            f"{label.capitalize()}{where} {when} (on {credential.expires_on})."
                        ),
                    }
                )
            latest = await session.scalar(
                select(Verification.checked_at)
                .where(Verification.provider_id == provider.id)
                .order_by(Verification.checked_at.desc())
                .limit(1)
            )
            if latest is not None:
                rows = list(
                    await session.scalars(
                        select(Verification).where(
                            Verification.provider_id == provider.id,
                            Verification.checked_at == latest,
                        )
                    )
                )
                findings.extend(_verification_findings(provider, rows))
    findings.sort(key=lambda f: -rank(Severity(f["severity"])))
    by_severity: dict[str, int] = {}
    for f in findings:
        by_severity[f["severity"]] = by_severity.get(f["severity"], 0) + 1
    return {"findings": findings}, {"findings": len(findings), "by_severity": by_severity}


async def approval_gate(state: dict[str, Any]) -> NodeResult:
    tenant_id = uuid.UUID(state["tenant_id"])
    run_id = uuid.UUID(state["run_id"])
    critical = [f for f in state.get("findings", []) if f["severity"] == Severity.CRITICAL]
    async with get_sessionmaker()() as session:
        task_ids = [
            str(t)
            for t in await session.scalars(select(ReviewTask.id).where(ReviewTask.run_id == run_id))
        ]
        if not task_ids:
            for finding in critical:
                duplicate = await session.scalar(
                    select(ReviewTask.id).where(
                        ReviewTask.tenant_id == tenant_id,
                        ReviewTask.status == ReviewStatus.OPEN,
                        ReviewTask.entity_id == uuid.UUID(finding["provider_id"]),
                        ReviewTask.title == finding["title"],
                    )
                )
                if duplicate:
                    continue
                task = ReviewTask(
                    tenant_id=tenant_id,
                    run_id=run_id,
                    kind=ReviewKind.CREDENTIAL_ALERT,
                    severity=finding["severity"],
                    title=finding["title"],
                    detail=finding["detail"]
                    + " Approving flags the provider so billing can pause claims.",
                    entity_type="provider",
                    entity_id=uuid.UUID(finding["provider_id"]),
                    payload=finding,
                )
                session.add(task)
                await session.flush()
                task_ids.append(str(task.id))
            await session.commit()
    if not task_ids:
        return {"review_task_ids": []}, {"skipped": True, "reason": "no critical findings"}
    decision = interrupt({"review_task_ids": task_ids})
    return {"review_task_ids": task_ids}, {"review_tasks": len(task_ids), "resumed": decision}


async def apply(state: dict[str, Any]) -> NodeResult:
    ids = [uuid.UUID(t) for t in state.get("review_task_ids", [])]
    async with get_sessionmaker()() as session:
        tasks = (
            list(await session.scalars(select(ReviewTask).where(ReviewTask.id.in_(ids))))
            if ids
            else []
        )
    flagged = [t.title for t in tasks if t.status == ReviewStatus.APPROVED]
    dismissed = [t.title for t in tasks if t.status == ReviewStatus.REJECTED]
    findings = state.get("findings", [])
    summary = {
        "providers": len(state.get("provider_ids", [])),
        "findings": len(findings),
        "critical": sum(1 for f in findings if f["severity"] == Severity.CRITICAL),
        "warning": sum(1 for f in findings if f["severity"] == Severity.WARNING),
        "notice": sum(1 for f in findings if f["severity"] == Severity.NOTICE),
        "flagged": len(flagged),
        "dismissed": len(dismissed),
    }
    return {"summary": summary}, summary


def build() -> StateGraph:  # type: ignore[type-arg]
    graph = StateGraph(MonitorState)
    nodes = [
        ("load", load),
        ("verify_sources", verify_sources),
        ("evaluate", evaluate),
        ("approval_gate", approval_gate),
        ("apply", apply),
    ]
    for name, fn in nodes:
        graph.add_node(name, tracked(name, fn))  # type: ignore[call-overload]
    graph.add_edge(START, "load")
    for (a, _), (b, _) in itertools.pairwise(nodes):
        graph.add_edge(a, b)
    graph.add_edge("apply", END)
    return graph
