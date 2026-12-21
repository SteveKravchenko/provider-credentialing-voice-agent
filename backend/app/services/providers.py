"""Provider and credential queries plus response shaping."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import mask
from app.models.provider import Credential, Provider
from app.schemas.providers import CredentialOut, ProviderDetail, ProviderSummary
from app.services.expiry import days_until, expiry_state, severity_of, worst


async def get_provider(
    session: AsyncSession, tenant_id: uuid.UUID, provider_id: uuid.UUID
) -> Provider:
    provider = await session.scalar(
        select(Provider)
        .where(Provider.id == provider_id, Provider.tenant_id == tenant_id)
        .options(selectinload(Provider.credentials))
    )
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Provider not found")
    return provider


async def get_credential(
    session: AsyncSession, tenant_id: uuid.UUID, credential_id: uuid.UUID
) -> Credential:
    credential = await session.scalar(
        select(Credential).where(Credential.id == credential_id, Credential.tenant_id == tenant_id)
    )
    if credential is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Credential not found")
    return credential


def credential_out(c: Credential) -> CredentialOut:
    state = expiry_state(c.expires_on)
    return CredentialOut(
        id=c.id,
        provider_id=c.provider_id,
        kind=c.kind,
        issuer=c.issuer,
        number_masked=mask(c.number),
        state=c.state,
        issued_on=c.issued_on,
        expires_on=c.expires_on,
        days_remaining=days_until(c.expires_on),
        expiry_state=state,
        severity=severity_of(state),
        verification_status=c.verification_status,
        last_verified_at=c.last_verified_at,
        notes=c.notes,
    )


def provider_summary(p: Provider) -> ProviderSummary:
    creds = [credential_out(c) for c in p.credentials]
    upcoming = [c.expires_on for c in creds if c.expires_on is not None]
    return ProviderSummary(
        id=p.id,
        first_name=p.first_name,
        last_name=p.last_name,
        degree=p.degree,
        display_name=p.display_name,
        npi=p.npi,
        specialty=p.specialty,
        primary_state=p.primary_state,
        status=p.status,
        credential_count=len(creds),
        worst_severity=worst([c.severity for c in creds]),
        next_expiry=min(upcoming, default=None),
        created_at=p.created_at,
    )


def provider_detail(p: Provider) -> ProviderDetail:
    summary = provider_summary(p)
    return ProviderDetail(
        **summary.model_dump(),
        taxonomy_code=p.taxonomy_code,
        email=p.email,
        phone=p.phone,
        caqh_id=p.caqh_id,
        notes=p.notes,
        credentials=[credential_out(c) for c in p.credentials],
    )
