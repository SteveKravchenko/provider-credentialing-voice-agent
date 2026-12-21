from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import AdminDep, EditorDep, PrincipalDep, SessionDep
from app.core.enums import ProviderStatus, Severity
from app.models.provider import Credential, Provider
from app.schemas.common import Page
from app.schemas.providers import (
    CredentialCreate,
    CredentialOut,
    CredentialUpdate,
    ExpiringCredentialOut,
    ProviderCreate,
    ProviderDetail,
    ProviderSummary,
    ProviderUpdate,
    RevealedNumber,
)
from app.services import audit
from app.services.audit import Actor
from app.services.expiry import rank
from app.services.providers import (
    credential_out,
    get_credential,
    get_provider,
    provider_detail,
    provider_summary,
)

router = APIRouter(prefix="/api", tags=["providers"])


@router.get("/providers", response_model=Page[ProviderSummary])
async def list_providers(
    principal: PrincipalDep,
    session: SessionDep,
    search: str | None = None,
    provider_status: ProviderStatus | None = Query(None, alias="status"),
    severity: Severity | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[ProviderSummary]:
    query = select(Provider).where(Provider.tenant_id == principal.tenant_id)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            or_(
                Provider.first_name.ilike(like),
                Provider.last_name.ilike(like),
                Provider.npi.like(like),
                Provider.specialty.ilike(like),
            )
        )
    if provider_status:
        query = query.where(Provider.status == provider_status)
    query = query.options(selectinload(Provider.credentials)).order_by(
        Provider.last_name, Provider.first_name
    )
    providers = [provider_summary(p) for p in await session.scalars(query)]
    if severity:
        providers = [p for p in providers if rank(p.worst_severity) >= rank(severity)]
    return Page(
        items=providers[offset : offset + limit], total=len(providers), limit=limit, offset=offset
    )


@router.post("/providers", response_model=ProviderDetail, status_code=status.HTTP_201_CREATED)
async def create_provider(
    body: ProviderCreate, principal: EditorDep, session: SessionDep
) -> ProviderDetail:
    provider = Provider(tenant_id=principal.tenant_id, **body.model_dump())
    session.add(provider)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "A provider with this NPI exists") from exc
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="provider.created",
        entity_type="provider",
        entity_id=provider.id,
        data={"npi": provider.npi, "name": provider.display_name},
    )
    await session.commit()
    return provider_detail(await get_provider(session, principal.tenant_id, provider.id))


@router.get("/providers/{provider_id}", response_model=ProviderDetail)
async def read_provider(
    provider_id: uuid.UUID, principal: PrincipalDep, session: SessionDep
) -> ProviderDetail:
    return provider_detail(await get_provider(session, principal.tenant_id, provider_id))


@router.patch("/providers/{provider_id}", response_model=ProviderDetail)
async def update_provider(
    provider_id: uuid.UUID, body: ProviderUpdate, principal: EditorDep, session: SessionDep
) -> ProviderDetail:
    provider = await get_provider(session, principal.tenant_id, provider_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(provider, key, value)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "A provider with this NPI exists") from exc
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="provider.updated",
        entity_type="provider",
        entity_id=provider.id,
        data=changes,
    )
    await session.commit()
    session.expire_all()
    return provider_detail(await get_provider(session, principal.tenant_id, provider_id))


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(provider_id: uuid.UUID, principal: AdminDep, session: SessionDep) -> None:
    provider = await get_provider(session, principal.tenant_id, provider_id)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="provider.deleted",
        entity_type="provider",
        entity_id=provider.id,
        data={"npi": provider.npi, "name": provider.display_name},
    )
    await session.delete(provider)
    await session.commit()


@router.post(
    "/providers/{provider_id}/credentials",
    response_model=CredentialOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_credential(
    provider_id: uuid.UUID, body: CredentialCreate, principal: EditorDep, session: SessionDep
) -> CredentialOut:
    provider = await get_provider(session, principal.tenant_id, provider_id)
    credential = Credential(
        tenant_id=principal.tenant_id, provider_id=provider.id, **body.model_dump()
    )
    session.add(credential)
    await session.flush()
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="credential.created",
        entity_type="credential",
        entity_id=credential.id,
        data={"provider_id": str(provider.id), "kind": body.kind, "expires_on": body.expires_on},
    )
    await session.commit()
    return credential_out(credential)


@router.patch("/credentials/{credential_id}", response_model=CredentialOut)
async def update_credential(
    credential_id: uuid.UUID, body: CredentialUpdate, principal: EditorDep, session: SessionDep
) -> CredentialOut:
    credential = await get_credential(session, principal.tenant_id, credential_id)
    changes = body.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(credential, key, value)
    if (
        credential.issued_on
        and credential.expires_on
        and credential.expires_on < credential.issued_on
    ):
        raise HTTPException(422, "expires_on must be after issued_on")
    if "number" in changes:
        changes["number"] = "updated"
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="credential.updated",
        entity_type="credential",
        entity_id=credential.id,
        data=changes,
    )
    await session.commit()
    return credential_out(credential)


@router.delete("/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(
    credential_id: uuid.UUID, principal: EditorDep, session: SessionDep
) -> None:
    credential = await get_credential(session, principal.tenant_id, credential_id)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="credential.deleted",
        entity_type="credential",
        entity_id=credential.id,
        data={"provider_id": str(credential.provider_id), "kind": credential.kind},
    )
    await session.delete(credential)
    await session.commit()


@router.post("/credentials/{credential_id}/reveal", response_model=RevealedNumber)
async def reveal_credential_number(
    credential_id: uuid.UUID, principal: EditorDep, session: SessionDep
) -> RevealedNumber:
    """Return the unmasked number; every reveal is written to the audit log."""
    credential = await get_credential(session, principal.tenant_id, credential_id)
    await audit.record(
        session,
        tenant_id=principal.tenant_id,
        actor=Actor.of(principal),
        action="credential.revealed",
        entity_type="credential",
        entity_id=credential.id,
    )
    await session.commit()
    return RevealedNumber(number=credential.number)


@router.get("/credentials/expiring", response_model=list[ExpiringCredentialOut])
async def expiring_credentials(
    principal: PrincipalDep,
    session: SessionDep,
    within_days: int = Query(90, ge=1, le=730),
    include_expired: bool = True,
) -> list[ExpiringCredentialOut]:
    horizon = date.today() + timedelta(days=within_days)
    query = (
        select(Credential, Provider)
        .join(Provider, Provider.id == Credential.provider_id)
        .where(
            Credential.tenant_id == principal.tenant_id,
            Credential.expires_on.is_not(None),
            Credential.expires_on <= horizon,
            Provider.status != ProviderStatus.INACTIVE,
        )
        .order_by(Credential.expires_on)
    )
    if not include_expired:
        query = query.where(Credential.expires_on >= date.today())
    rows = await session.execute(query)
    return [
        ExpiringCredentialOut(
            **credential_out(c).model_dump(), provider_name=p.display_name, provider_npi=p.npi
        )
        for c, p in rows
    ]
