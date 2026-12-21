"""Human-in-the-loop decisions: what needs a person, and what a decision changes."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    CallResultStatus,
    EnrollmentStatus,
    EventSource,
    ProviderStatus,
    ReviewKind,
    ReviewStatus,
)
from app.models.call import Call
from app.models.enrollment import Enrollment
from app.models.provider import Provider
from app.models.tenant import Tenant
from app.models.workflow import ReviewTask
from app.services import audit
from app.services.audit import Actor
from app.services.enrollments import add_event, change_status

ADVERSE = {CallResultStatus.DENIED, CallResultStatus.PENDING_INFO, CallResultStatus.NOT_FOUND}
RESULT_TO_STATUS = {
    CallResultStatus.APPROVED: EnrollmentStatus.APPROVED,
    CallResultStatus.IN_REVIEW: EnrollmentStatus.IN_REVIEW,
    CallResultStatus.PENDING_INFO: EnrollmentStatus.PENDING_INFO,
    CallResultStatus.DENIED: EnrollmentStatus.DENIED,
    CallResultStatus.NOT_FOUND: EnrollmentStatus.NOT_SUBMITTED,
}
Triage = Literal["auto_applied", "review", "retry"]


async def open_tasks_for_run(session: AsyncSession, run_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(ReviewTask)
            .where(ReviewTask.run_id == run_id, ReviewTask.status == ReviewStatus.OPEN)
        )
        or 0
    )


async def _apply_call_result(
    session: AsyncSession,
    call: Call,
    tenant: Tenant,
    actor: Actor,
    status_override: CallResultStatus | None = None,
) -> None:
    outcome: dict[str, Any] = call.outcome or {}
    result = status_override or CallResultStatus(outcome.get("status", "unknown"))
    enrollment = call.enrollment
    target = RESULT_TO_STATUS.get(result)
    if target is None:
        return
    effective = outcome.get("effective_date")
    await change_status(
        session,
        enrollment,
        target,
        tenant=tenant,
        source=EventSource.CALL,
        actor=actor,
        summary=outcome.get("summary") or f"Payer reported {result.replace('_', ' ')}.",
        effective_date=date.fromisoformat(effective) if effective else None,
        reference_number=outcome.get("reference_number"),
        missing_items=outcome.get("missing_items")
        if result == CallResultStatus.PENDING_INFO
        else None,
        payer_provider_id=outcome.get("payer_provider_id"),
        data={"call_id": str(call.id), "confidence": call.confidence},
    )


async def triage_call(
    session: AsyncSession, call: Call, tenant: Tenant, *, run_id: uuid.UUID | None = None
) -> Triage:
    """Apply a confident, non-adverse result now; send everything else to a person."""
    enrollment = call.enrollment
    if call.outcome_status is None:
        enrollment.next_follow_up_on = date.today() + timedelta(days=1)
        add_event(
            session,
            enrollment,
            kind="call_failed",
            summary="Status call did not reach a representative "
            f"({call.end_reason or call.error}). Retrying tomorrow.",
            source=EventSource.CALL,
            actor=Actor.system("voice"),
            data={"call_id": str(call.id)},
        )
        call.applied = "retry"
        return "retry"
    threshold = float(tenant.setting("auto_apply_confidence"))
    result = CallResultStatus(call.outcome_status or "unknown")
    if (
        result not in ADVERSE
        and result != CallResultStatus.UNKNOWN
        and (call.confidence or 0) >= threshold
    ):
        await _apply_call_result(session, call, tenant, Actor.system("voice"))
        call.applied = "auto"
        return "auto_applied"

    reasons = []
    if result in ADVERSE:
        reasons.append(f"the payer reported {result.replace('_', ' ')}")
    if (call.confidence or 0) < threshold:
        reasons.append(f"confidence {call.confidence or 0:.0%} is below {threshold:.0%}")
    provider = enrollment.provider
    session.add(
        ReviewTask(
            tenant_id=tenant.id,
            run_id=run_id,
            kind=ReviewKind.CALL_RESULT,
            severity="critical"
            if result in {CallResultStatus.DENIED, CallResultStatus.NOT_FOUND}
            else "warning",
            title=(
                f"{enrollment.payer.name}: {result.replace('_', ' ')} for {provider.display_name}"
            ),
            detail=(call.outcome or {}).get("summary", "")
            + " Needs review because "
            + " and ".join(reasons)
            + ".",
            entity_type="call",
            entity_id=call.id,
            payload={
                "enrollment_id": str(enrollment.id),
                "proposed_status": RESULT_TO_STATUS.get(result),
                "outcome": call.outcome,
            },
        )
    )
    # no further calls while a person looks at this one; the decision reschedules
    enrollment.next_follow_up_on = None
    enrollment.last_status_check_at = datetime.now(UTC)
    add_event(
        session,
        enrollment,
        kind="call_needs_review",
        summary=f"Status call result ({result.replace('_', ' ')}) is waiting for a reviewer.",
        source=EventSource.CALL,
        actor=Actor.system("voice"),
        data={"call_id": str(call.id), "confidence": call.confidence},
    )
    call.applied = "pending_review"
    return "review"


async def decide(
    session: AsyncSession,
    task: ReviewTask,
    *,
    approve: bool,
    reason: str | None,
    actor: Actor,
    status_override: CallResultStatus | None = None,
) -> None:
    """Record a decision and apply its effect immediately."""
    tenant = await session.get_one(Tenant, task.tenant_id)
    task.status = ReviewStatus.APPROVED if approve else ReviewStatus.REJECTED
    task.decided_by = actor.label
    task.decided_at = datetime.now(UTC)
    task.reason = reason

    if task.kind == ReviewKind.CREDENTIAL_ALERT and approve:
        provider = await session.get_one(Provider, task.entity_id)
        provider.status = ProviderStatus.FLAGGED
        await audit.record(
            session,
            tenant_id=tenant.id,
            actor=actor,
            action="provider.flagged",
            entity_type="provider",
            entity_id=provider.id,
            data={"review_task_id": str(task.id), "finding": task.title},
        )
    elif task.kind == ReviewKind.CALL_RESULT:
        call = await session.get_one(Call, task.entity_id)
        if approve:
            await _apply_call_result(session, call, tenant, actor, status_override)
            call.applied = "approved"
        else:
            call.applied = "rejected"
            enrollment = await session.get_one(Enrollment, call.enrollment_id)
            enrollment.next_follow_up_on = date.today() + timedelta(days=1)
            add_event(
                session,
                enrollment,
                kind="call_result_rejected",
                summary=f"Reviewer rejected the call result: {reason}. Calling again tomorrow.",
                source=EventSource.USER,
                actor=actor,
                data={"call_id": str(call.id)},
            )

    await audit.record(
        session,
        tenant_id=tenant.id,
        actor=actor,
        action="review.approved" if approve else "review.rejected",
        entity_type="review_task",
        entity_id=task.id,
        data={"kind": task.kind, "reason": reason, "override": status_override},
    )
