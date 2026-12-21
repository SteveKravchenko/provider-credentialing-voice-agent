from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from app.api.deps import AdminDep, PrincipalDep, SessionDep
from app.core.security import hash_password
from app.models.audit import AuditEntry
from app.models.tenant import Tenant, User
from app.schemas.auth import (
    AuditEntryOut,
    ChainVerification,
    OrganizationUpdate,
    TenantOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.schemas.common import Page
from app.services import audit
from app.services.audit import Actor
from app.services.tenants import tenant_out

router = APIRouter(prefix="/api", tags=["organization"])


@router.get("/organization", response_model=TenantOut)
async def get_organization(principal: PrincipalDep, session: SessionDep) -> TenantOut:
    return tenant_out(await session.get_one(Tenant, principal.tenant_id))


@router.patch("/organization", response_model=TenantOut)
async def update_organization(
    body: OrganizationUpdate, principal: AdminDep, session: SessionDep
) -> TenantOut:
    tenant = await session.get_one(Tenant, principal.tenant_id)
    changes = body.model_dump(exclude_unset=True, exclude={"settings", "tax_id"})
    for key, value in changes.items():
        setattr(tenant, key, value)
    if body.tax_id is not None:
        tenant.tax_id = body.tax_id.replace("-", "")
        changes["tax_id"] = "updated"
    if body.settings is not None:
        updates = body.settings.model_dump(exclude_none=True)
        tenant.settings = {**(tenant.settings or {}), **updates}
        changes["settings"] = updates
    await audit.record(
        session,
        tenant_id=tenant.id,
        actor=Actor.of(principal),
        action="organization.updated",
        entity_type="tenant",
        entity_id=tenant.id,
        data=changes,
    )
    await session.commit()
    return tenant_out(tenant)


@router.get("/users", response_model=list[UserOut])
async def list_users(principal: PrincipalDep, session: SessionDep) -> list[User]:
    rows = await session.scalars(
        select(User).where(User.tenant_id == principal.tenant_id).order_by(User.full_name)
    )
    return list(rows)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, principal: AdminDep, session: SessionDep) -> User:
    email = body.email.lower()
    if await session.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email exists")
    user = User(
        tenant_id=principal.tenant_id,
        email=email,
        full_name=body.full_name,
        role=body.role,
        password_hash=hash_password(body.password),
    )
    session.add(user)
    await session.flush()
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        data={"email": email, "role": body.role},
    )
    await session.commit()
    await session.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID, body: UserUpdate, principal: AdminDep, session: SessionDep
) -> User:
    user = await session.get(User, user_id)
    if user is None or user.tenant_id != principal.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    changes = body.model_dump(exclude_unset=True)
    if user.id == principal.user_id and (
        changes.get("is_active") is False or changes.get("role", "admin") != "admin"
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot demote or disable yourself")
    for key, value in changes.items():
        setattr(user, key, value)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="user.updated",
        entity_type="user",
        entity_id=user.id,
        data=changes,
    )
    await session.commit()
    await session.refresh(user)
    return user


@router.get("/audit", response_model=Page[AuditEntryOut])
async def list_audit(
    principal: AdminDep,
    session: SessionDep,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Page[AuditEntryOut]:
    query = select(AuditEntry).where(AuditEntry.tenant_id == principal.tenant_id)
    if entity_type:
        query = query.where(AuditEntry.entity_type == entity_type)
    if entity_id:
        query = query.where(AuditEntry.entity_id == entity_id)
    if action:
        query = query.where(AuditEntry.action.startswith(action))
    total = await session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await session.scalars(query.order_by(AuditEntry.id.desc()).limit(limit).offset(offset))
    return Page(
        items=[AuditEntryOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/audit/verify", response_model=ChainVerification)
async def verify_audit(principal: AdminDep, session: SessionDep) -> ChainVerification:
    report = await audit.verify_chain(session, principal.tenant_id)
    return ChainVerification(valid=report.valid, entries=report.entries, broken_at=report.broken_at)
