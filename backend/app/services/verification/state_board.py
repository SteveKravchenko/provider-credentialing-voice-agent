"""State licensing board verification.

Boards publish lookups in different ways (APIs, HTML search, paid feeds), so each
state gets its own adapter. Until a state's adapter exists the check returns
``manual_required`` with the board's lookup page, which keeps the result honest.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from app.core.config import get_settings
from app.core.enums import VerificationOutcome, VerificationSource
from app.models.provider import Credential, Provider
from app.services.verification.types import CheckResult

LOOKUP_URLS = {
    "CA": "https://search.dca.ca.gov/",
    "FL": "https://mqa-internet.doh.state.fl.us/MQASearchServices/HealthCareProviders",
    "NY": "https://www.op.nysed.gov/verification-search",
    "TX": "https://profile.tmb.state.tx.us/",
    "IL": "https://online-dfpr.micropact.com/lookup/licenselookup.aspx",
    "GA": "https://gcmb.mylicense.com/verification/",
    "CO": "https://apps2.colorado.gov/dora/licensing/lookup/licenselookup.aspx",
    "WA": "https://fortress.wa.gov/doh/providercredentialsearch/",
}


class StateBoardAdapter(Protocol):
    async def verify(self, provider: Provider, credential: Credential) -> CheckResult: ...


class ManualStateBoard:
    async def verify(self, provider: Provider, credential: Credential) -> CheckResult:
        url = LOOKUP_URLS.get(credential.state or "")
        return CheckResult(
            VerificationSource.STATE_BOARD,
            VerificationOutcome.MANUAL_REQUIRED,
            f"No automated lookup for {credential.state}; verify on the board's site.",
            {"lookup_url": url},
            credential.id,
        )


class FixtureStateBoard:
    """Answers like a board would, from the credential on file (demo and tests)."""

    async def verify(self, provider: Provider, credential: Credential) -> CheckResult:
        source = VerificationSource.STATE_BOARD
        if not credential.number:
            return CheckResult(
                source,
                VerificationOutcome.NOT_FOUND,
                "No licence number on file to look up.",
                {"issues": [{"field": "license_number", "severity": "warning"}]},
                credential.id,
            )
        if credential.expires_on and credential.expires_on < date.today():
            return CheckResult(
                source,
                VerificationOutcome.MISMATCH,
                f"{credential.state} board shows the licence expired on {credential.expires_on}.",
                {"issues": [{"field": "license_status", "severity": "critical"}]},
                credential.id,
            )
        return CheckResult(
            source,
            VerificationOutcome.VERIFIED,
            f"{credential.state} licence is active.",
            {"board_expires_on": str(credential.expires_on) if credential.expires_on else None},
            credential.id,
        )


def get_state_board(state: str | None) -> StateBoardAdapter:
    if get_settings().verification_mode == "fixtures":
        return FixtureStateBoard()
    return ManualStateBoard()
