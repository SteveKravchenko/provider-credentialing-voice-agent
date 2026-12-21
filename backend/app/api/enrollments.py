from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import AdminDep, EditorDep, PrincipalDep, SessionDep
from app.core.enums import OPEN_ENROLLMENT_STATUSES, EnrollmentStatus, EventSource
from app.models.enrollment import Enrollment, Payer
from app.models.tenant import Tenant
from app.schemas.common import Page
from app.schemas.enrollments import (
    EnrollmentCreate,
    EnrollmentDetail,
    EnrollmentEventOut,
    EnrollmentOut,
    EnrollmentUpdate,
    NoteCreate,
    PayerCreate,
    PayerOut,
    PayerUpdate,
)
from app.services import audit
from app.services.audit import Actor
from app.services.enrollments import (
    add_event,
    change_status,
    get_enrollment,
    get_payer,
    schedule_follow_up,
)
from app.services.providers import get_provider

router = APIRouter(prefix="/api", tags=["enrollments"])


def enrollment_out(e: Enrollment) -> EnrollmentOut:
    today = date.today()
    return EnrollmentOut(
        id=e.id,
        provider_id=e.provider_id,
        provider_name=e.provider.display_name,
        provider_npi=e.provider.npi,
        payer_id=e.payer_id,
        payer_name=e.payer.name,
        kind=e.kind,
        status=e.status,
        application_ref=e.application_ref,
        submitted_on=e.submitted_on,
        effective_date=e.effective_date,
        payer_provider_id=e.payer_provider_id,
        missing_items=list(e.missing_items or []),
        last_reference_number=e.last_reference_number,
        last_status_check_at=e.last_status_check_at,
        next_follow_up_on=e.next_follow_up_on,
        days_in_process=(today - e.submitted_on).days if e.submitted_on else None,
        is_due=bool(e.next_follow_up_on and e.next_follow_up_on <= today),
        notes=e.notes,
        created_at=e.created_at,
    )


# --- payers -------------------------------------------------------------------


@router.get("/payers", response_model=list[PayerOut])
async def list_payers(principal: PrincipalDep, session: SessionDep) -> list[Payer]:
    rows = await session.scalars(
        select(Payer).where(Payer.tenant_id == principal.tenant_id).order_by(Payer.name)
    )
    return list(rows)


@router.post("/payers", response_model=PayerOut, status_code=status.HTTP_201_CREATED)
async def create_payer(body: PayerCreate, principal: EditorDep, session: SessionDep) -> Payer:
    payer = Payer(tenant_id=principal.tenant_id, **body.model_dump())
    session.add(payer)
    await session.flush()
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="payer.created",
        entity_type="payer",
        entity_id=payer.id,
        data={"name": payer.name},
    )
    await session.commit()
    return payer


@router.patch("/payers/{payer_id}", response_model=PayerOut)
async def update_payer(
    payer_id: uuid.UUID, body: PayerUpdate, principal: EditorDep, session: SessionDep
) -> Payer:
    payer = await get_payer(session, principal.tenant_id, payer_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(payer, key, value)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="payer.updated",
        entity_type="payer",
        entity_id=payer.id,
        data=changes,
    )
    await session.commit()
    return payer


@router.delete("/payers/{payer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_payer(payer_id: uuid.UUID, principal: AdminDep, session: SessionDep) -> None:
    payer = await get_payer(session, principal.tenant_id, payer_id)
    in_use = await session.scalar(
        select(func.count()).select_from(Enrollment).where(Enrollment.payer_id == payer.id)
    )
    if in_use:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payer has enrollments")
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="payer.deleted",
        entity_type="payer",
        entity_id=payer.id,
        data={"name": payer.name},
    )
    await session.delete(payer)
    await session.commit()


# --- enrollments -----------------------------------------------------------------


@router.get("/enrollments", response_model=Page[EnrollmentOut])
async def list_enrollments(
    principal: PrincipalDep,
    session: SessionDep,
    enrollment_status: EnrollmentStatus | None = Query(None, alias="status"),
    provider_id: uuid.UUID | None = None,
    payer_id: uuid.UUID | None = None,
    open_only: bool = False,
    due: bool = False,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[EnrollmentOut]:
    query = select(Enrollment).where(Enrollment.tenant_id == principal.tenant_id)
    if enrollment_status:
        query = query.where(Enrollment.status == enrollment_status)
    if provider_id:
        query = query.where(Enrollment.provider_id == provider_id)
    if payer_id:
        query = query.where(Enrollment.payer_id == payer_id)
    if open_only or due:
        query = query.where(Enrollment.status.in_([s.value for s in OPEN_ENROLLMENT_STATUSES]))
    if due:
        query = query.where(Enrollment.next_follow_up_on <= date.today())
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(
        query.order_by(Enrollment.next_follow_up_on.asc().nulls_last(), Enrollment.created_at)
        .limit(limit)
        .offset(offset)
    )
    return Page(
        items=[enrollment_out(e) for e in rows.unique()], total=total, limit=limit, offset=offset
    )


@router.post("/enrollments", response_model=EnrollmentOut, status_code=status.HTTP_201_CREATED)
async def create_enrollment(
    body: EnrollmentCreate, principal: EditorDep, session: SessionDep
) -> EnrollmentOut:
    provider = await get_provider(session, principal.tenant_id, body.provider_id)
    payer = await get_payer(session, principal.tenant_id, body.payer_id)
    tenant = await session.get_one(Tenant, principal.tenant_id)
    enrollment = Enrollment(
        tenant_id=principal.tenant_id,
        provider=provider,
        payer=payer,
        **body.model_dump(exclude={"provider_id", "payer_id"}),
    )
    if enrollment.status == EnrollmentStatus.SUBMITTED and enrollment.submitted_on is None:
        enrollment.submitted_on = date.today()
    session.add(enrollment)
    await session.flush()
    schedule_follow_up(enrollment, tenant)
    actor = Actor.of(principal)
    add_event(
        session,
        enrollment,
        kind="created",
        summary=f"Enrollment with {payer.name} created ({body.status.replace('_', ' ')}).",
        source=EventSource.USER,
        actor=actor,
        to_status=body.status,
    )
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=actor,
        action="enrollment.created",
        entity_type="enrollment",
        entity_id=enrollment.id,
        data={"provider_id": str(provider.id), "payer": payer.name, "status": body.status},
    )
    await session.commit()
    return enrollment_out(enrollment)


@router.get("/enrollments/{enrollment_id}", response_model=EnrollmentDetail)
async def read_enrollment(
    enrollment_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
) -> EnrollmentDetail:
    enrollment = await get_enrollment(session, principal.tenant_id, enrollment_id, events=True)
    return EnrollmentDetail(
        **enrollment_out(enrollment).model_dump(),
        events=[EnrollmentEventOut.model_validate(ev) for ev in enrollment.events],
    )


@router.patch("/enrollments/{enrollment_id}", response_model=EnrollmentOut)
async def update_enrollment(
    enrollment_id: uuid.UUID, body: EnrollmentUpdate, principal: EditorDep, session: SessionDep
) -> EnrollmentOut:
    enrollment = await get_enrollment(session, principal.tenant_id, enrollment_id)
    tenant = await session.get_one(Tenant, principal.tenant_id)
    actor = Actor.of(principal)
    changes = body.model_dump(exclude_unset=True, exclude={"status"})
    for key, value in changes.items():
        setattr(enrollment, key, value)
    if body.status is not None and body.status != enrollment.status:
        await change_status(
            session,
            enrollment,
            body.status,
            tenant=tenant,
            source=EventSource.USER,
            actor=actor,
            effective_date=body.effective_date,
        )
    elif changes:
        await audit.record(
            session,
            tenant_id=principal.tenant_id,
            actor=actor,
            action="enrollment.updated",
            entity_type="enrollment",
            entity_id=enrollment.id,
            data=changes,
        )
    if body.next_follow_up_on is not None:
        enrollment.next_follow_up_on = body.next_follow_up_on
    await session.commit()
    return enrollment_out(enrollment)


@router.post(
    "/enrollments/{enrollment_id}/notes",
    response_model=EnrollmentEventOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_note(
    enrollment_id: uuid.UUID, body: NoteCreate, principal: EditorDep, session: SessionDep
) -> EnrollmentEventOut:
    enrollment = await get_enrollment(session, principal.tenant_id, enrollment_id)
    event = add_event(
        session,
        enrollment,
        kind="note",
        summary=body.text,
        source=EventSource.USER,
        actor=Actor.of(principal),
    )
    await session.commit()
    return EnrollmentEventOut.model_validate(event)


@router.delete("/enrollments/{enrollment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_enrollment(
    enrollment_id: uuid.UUID, principal: AdminDep, session: SessionDep
) -> None:
    enrollment = await get_enrollment(session, principal.tenant_id, enrollment_id)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="enrollment.deleted",
        entity_type="enrollment",
        entity_id=enrollment.id,
    )
    await session.delete(enrollment)
    await session.commit()
