"""Enrollment lifecycle: status changes, events and follow-up scheduling."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import OPEN_ENROLLMENT_STATUSES, EnrollmentStatus, EventSource
from app.models.enrollment import Enrollment, EnrollmentEvent, Payer
from app.models.tenant import Tenant
from app.services import audit
from app.services.audit import Actor

PENDING_INFO_FOLLOW_UP_DAYS = 7


async def get_enrollment(
    session: AsyncSession, tenant_id: uuid.UUID, enrollment_id: uuid.UUID, *, events: bool = False
) -> Enrollment:
    query = select(Enrollment).where(
        Enrollment.id == enrollment_id, Enrollment.tenant_id == tenant_id
    )
    if events:
        query = query.options(selectinload(Enrollment.events))
    enrollment = await session.scalar(query)
    if enrollment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Enrollment not found")
    return enrollment


async def get_payer(session: AsyncSession, tenant_id: uuid.UUID, payer_id: uuid.UUID) -> Payer:
    payer = await session.scalar(
        select(Payer).where(Payer.id == payer_id, Payer.tenant_id == tenant_id)
    )
    if payer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payer not found")
    return payer


def follow_up_interval(tenant: Tenant, payer: Payer) -> int:
    return int(payer.followup_interval_days or tenant.setting("followup_interval_days"))


def schedule_follow_up(
    enrollment: Enrollment, tenant: Tenant, today: date | None = None
) -> date | None:
    today = today or date.today()
    if enrollment.status not in OPEN_ENROLLMENT_STATUSES:
        enrollment.next_follow_up_on = None
    elif enrollment.status == EnrollmentStatus.PENDING_INFO:
        enrollment.next_follow_up_on = today + timedelta(days=PENDING_INFO_FOLLOW_UP_DAYS)
    else:
        enrollment.next_follow_up_on = today + timedelta(
            days=follow_up_interval(tenant, enrollment.payer)
        )
    return enrollment.next_follow_up_on


def add_event(
    session: AsyncSession,
    enrollment: Enrollment,
    *,
    kind: str,
    summary: str,
    source: EventSource,
    actor: Actor,
    from_status: str | None = None,
    to_status: str | None = None,
    data: dict[str, Any] | None = None,
) -> EnrollmentEvent:
    event = EnrollmentEvent(
        tenant_id=enrollment.tenant_id,
        enrollment_id=enrollment.id,
        kind=kind,
        from_status=from_status,
        to_status=to_status,
        summary=summary[:1000],
        data=json.loads(json.dumps(data or {}, default=str)),
        source=source,
        actor_label=actor.label,
        created_at=datetime.now(UTC),
    )
    session.add(event)
    return event


async def change_status(
    session: AsyncSession,
    enrollment: Enrollment,
    new_status: EnrollmentStatus,
    *,
    tenant: Tenant,
    source: EventSource,
    actor: Actor,
    summary: str | None = None,
    effective_date: date | None = None,
    reference_number: str | None = None,
    missing_items: list[str] | None = None,
    payer_provider_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> EnrollmentEvent:
    """Apply a status result (from a person, a call or a workflow) and reschedule."""
    old = enrollment.status
    enrollment.status = new_status
    if new_status == EnrollmentStatus.SUBMITTED and enrollment.submitted_on is None:
        enrollment.submitted_on = date.today()
    if effective_date is not None:
        enrollment.effective_date = effective_date
    if reference_number:
        enrollment.last_reference_number = reference_number
    if payer_provider_id:
        enrollment.payer_provider_id = payer_provider_id
    if missing_items is not None:
        enrollment.missing_items = missing_items
    elif new_status != EnrollmentStatus.PENDING_INFO:
        enrollment.missing_items = []
    if source == EventSource.CALL:
        enrollment.last_status_check_at = datetime.now(UTC)
    schedule_follow_up(enrollment, tenant)
    text = summary or (
        f"Status changed from {old.replace('_', ' ')} to {new_status.replace('_', ' ')}."
        if old != new_status
        else f"Status confirmed as {new_status.replace('_', ' ')}."
    )
    event = add_event(
        session,
        enrollment,
        kind="status_changed" if old != new_status else "status_confirmed",
        summary=text,
        source=source,
        actor=actor,
        from_status=old,
        to_status=new_status,
        data={
            **(data or {}),
            "effective_date": effective_date,
            "reference_number": reference_number,
            "missing_items": missing_items,
        },
    )
    await audit.record(
        session,
        tenant_id=enrollment.tenant_id,
        actor=actor,
        action="enrollment.status_changed" if old != new_status else "enrollment.status_confirmed",
        entity_type="enrollment",
        entity_id=enrollment.id,
        data={"from": old, "to": new_status, "source": source, "reference": reference_number},
    )
    return event


async def due_for_follow_up(
    session: AsyncSession, tenant_id: uuid.UUID, today: date | None = None, limit: int = 25
) -> list[Enrollment]:
    rows = await session.scalars(
        select(Enrollment)
        .where(
            Enrollment.tenant_id == tenant_id,
            Enrollment.status.in_([s.value for s in OPEN_ENROLLMENT_STATUSES]),
            Enrollment.next_follow_up_on.is_not(None),
            Enrollment.next_follow_up_on <= (today or date.today()),
        )
        .order_by(Enrollment.next_follow_up_on, Enrollment.submitted_on)
        .limit(limit)
    )
    return list(rows.unique())
