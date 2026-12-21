from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import EditorDep, PrincipalDep, SessionDep
from app.core.enums import CallStatus
from app.models.call import Call
from app.models.tenant import Tenant
from app.schemas.calls import CallDetail, CallEventOut, CallOut
from app.schemas.common import Page
from app.services.audit import Actor
from app.services.enrollments import get_enrollment
from app.services.reviews import triage_call
from app.voice.service import dial

router = APIRouter(prefix="/api", tags=["calls"])


def call_out(c: Call) -> CallOut:
    return CallOut(
        id=c.id,
        enrollment_id=c.enrollment_id,
        workflow_run_id=c.workflow_run_id,
        provider_name=c.enrollment.provider.display_name,
        payer_name=c.enrollment.payer.name,
        channel=c.channel,
        status=c.status,
        phase=c.phase,
        to_number=c.to_number,
        started_at=c.started_at,
        ended_at=c.ended_at,
        duration_seconds=c.duration_seconds,
        hold_seconds=c.hold_seconds,
        end_reason=c.end_reason,
        outcome_status=c.outcome_status,
        confidence=c.confidence,
        applied=c.applied,
        summary=(c.outcome or {}).get("summary"),
        requested_by=c.requested_by,
        error=c.error,
    )


async def load_call(session: SessionDep, tenant_id: uuid.UUID, call_id: uuid.UUID) -> Call:
    call = await session.scalar(
        select(Call)
        .where(Call.id == call_id, Call.tenant_id == tenant_id)
        .options(selectinload(Call.events))
    )
    if call is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Call not found")
    return call


def call_detail(c: Call) -> CallDetail:
    return CallDetail(
        **call_out(c).model_dump(),
        outcome=c.outcome or {},
        events=[CallEventOut.model_validate(e) for e in c.events],
    )


@router.get("/calls", response_model=Page[CallOut])
async def list_calls(
    principal: PrincipalDep,
    session: SessionDep,
    enrollment_id: uuid.UUID | None = None,
    call_status: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[CallOut]:
    query = select(Call).where(Call.tenant_id == principal.tenant_id)
    if enrollment_id:
        query = query.where(Call.enrollment_id == enrollment_id)
    if call_status:
        query = query.where(Call.status == call_status)
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(query.order_by(Call.created_at.desc()).limit(limit).offset(offset))
    return Page(items=[call_out(c) for c in rows.unique()], total=total, limit=limit, offset=offset)


@router.get("/calls/{call_id}", response_model=CallDetail)
async def read_call(call_id: uuid.UUID, principal: PrincipalDep, session: SessionDep) -> CallDetail:
    return call_detail(await load_call(session, principal.tenant_id, call_id))


@router.post(
    "/enrollments/{enrollment_id}/calls",
    response_model=CallDetail,
    status_code=status.HTTP_201_CREATED,
)
async def place_call(
    enrollment_id: uuid.UUID, principal: EditorDep, session: SessionDep
) -> CallDetail:
    """Call the payer now; a confident result is applied, anything else goes to review."""
    enrollment = await get_enrollment(session, principal.tenant_id, enrollment_id)
    tenant = await session.get_one(Tenant, principal.tenant_id)
    call = await dial(session, enrollment, tenant, Actor.of(principal))
    if call.status not in (CallStatus.QUEUED, CallStatus.IN_PROGRESS):
        await triage_call(session, call, tenant)
    await session.commit()
    return call_detail(await load_call(session, principal.tenant_id, call.id))
