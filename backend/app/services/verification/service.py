"""Runs every verification source for a provider and stores the results."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    CredentialKind,
    VerificationOutcome,
    VerificationSource,
    VerificationStatus,
)
from app.models.provider import Provider
from app.models.verification import Verification
from app.services import audit
from app.services.audit import Actor
from app.services.verification import nppes, oig
from app.services.verification.state_board import get_state_board
from app.services.verification.types import CheckResult

_CREDENTIAL_STATUS = {
    VerificationOutcome.VERIFIED: VerificationStatus.VERIFIED,
    VerificationOutcome.MISMATCH: VerificationStatus.MISMATCH,
    VerificationOutcome.NOT_FOUND: VerificationStatus.FAILED,
    VerificationOutcome.ERROR: VerificationStatus.FAILED,
}


async def run_checks(session: AsyncSession, provider: Provider) -> list[CheckResult]:
    results: list[CheckResult] = []
    try:
        record = await nppes.get_nppes_client().lookup(provider.npi)
        results.append(nppes.compare(provider, record))
    except Exception as exc:  # network or registry failure must not stop the other checks
        results.append(
            CheckResult(
                VerificationSource.NPPES,
                VerificationOutcome.ERROR,
                "NPPES lookup failed; it will be retried on the next run.",
                {"error": str(exc)[:300]},
            )
        )
    results.append(await oig.check(session, provider))
    for credential in provider.credentials:
        if credential.kind == CredentialKind.STATE_LICENSE:
            board = get_state_board(credential.state)
            results.append(await board.verify(provider, credential))
    return results


async def verify_provider(
    session: AsyncSession, provider: Provider, actor: Actor
) -> list[Verification]:
    """Run all checks, persist them, and update credential verification status."""
    now = datetime.now(UTC)
    results = await run_checks(session, provider)
    stored: list[Verification] = []
    credentials = {c.id: c for c in provider.credentials}
    for result in results:
        row = Verification(
            tenant_id=provider.tenant_id,
            provider_id=provider.id,
            credential_id=result.credential_id,
            source=result.source,
            outcome=result.outcome,
            summary=result.summary,
            details=result.details,
            checked_at=now,
        )
        session.add(row)
        stored.append(row)
        credential = credentials.get(result.credential_id) if result.credential_id else None
        if credential is not None and result.outcome in _CREDENTIAL_STATUS:
            credential.verification_status = _CREDENTIAL_STATUS[result.outcome]
            credential.last_verified_at = now
    await session.flush()
    await audit.record(
        session,
        tenant_id=provider.tenant_id,
        actor=actor,
        action="provider.verified",
        entity_type="provider",
        entity_id=provider.id,
        data={r.source: r.outcome for r in results if r.credential_id is None}
        | {"state_board": [r.outcome for r in results if r.credential_id is not None]},
    )
    return stored
