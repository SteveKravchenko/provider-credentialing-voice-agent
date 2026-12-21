from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import EditorDep, PrincipalDep, SessionDep
from app.models.verification import Verification
from app.schemas.verification import ExclusionListStatus, VerificationOut
from app.services.audit import Actor
from app.services.providers import get_provider
from app.services.verification import oig
from app.services.verification.service import verify_provider

router = APIRouter(prefix="/api", tags=["verification"])


@router.post("/providers/{provider_id}/verify", response_model=list[VerificationOut])
async def verify(
    provider_id: uuid.UUID, principal: EditorDep, session: SessionDep
) -> list[Verification]:
    provider = await get_provider(session, principal.tenant_id, provider_id)
    rows = await verify_provider(session, provider, Actor.of(principal))
    await session.commit()
    return rows


@router.get("/providers/{provider_id}/verifications", response_model=list[VerificationOut])
async def history(
    provider_id: uuid.UUID,
    principal: PrincipalDep,
    session: SessionDep,
    limit: int = Query(50, ge=1, le=500),
) -> list[Verification]:
    await get_provider(session, principal.tenant_id, provider_id)
    rows = await session.scalars(
        select(Verification)
        .where(
            Verification.provider_id == provider_id, Verification.tenant_id == principal.tenant_id
        )
        .order_by(Verification.checked_at.desc(), Verification.source)
        .limit(limit)
    )
    return list(rows)


@router.get("/verification-sources/oig", response_model=ExclusionListStatus)
async def exclusion_list_status(
    principal: PrincipalDep, session: SessionDep
) -> ExclusionListStatus:
    latest = await oig.last_import(session)
    return ExclusionListStatus(
        imported=latest is not None,
        rows=latest.rows if latest else 0,
        source=latest.source if latest else None,
        imported_at=latest.imported_at if latest else None,
    )
