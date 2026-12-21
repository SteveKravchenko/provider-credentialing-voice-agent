"""Credential expiry rules."""

from __future__ import annotations

from datetime import date

from app.core.enums import ExpiryState, Severity

_SEVERITY = {
    ExpiryState.EXPIRED: Severity.CRITICAL,
    ExpiryState.EXPIRING_30: Severity.WARNING,
    ExpiryState.EXPIRING_60: Severity.NOTICE,
    ExpiryState.EXPIRING_90: Severity.NOTICE,
    ExpiryState.CURRENT: Severity.OK,
    ExpiryState.NO_EXPIRY: Severity.OK,
}
_RANK = {Severity.CRITICAL: 3, Severity.WARNING: 2, Severity.NOTICE: 1, Severity.OK: 0}


def days_until(expires_on: date | None, today: date | None = None) -> int | None:
    if expires_on is None:
        return None
    return (expires_on - (today or date.today())).days


def expiry_state(expires_on: date | None, today: date | None = None) -> ExpiryState:
    days = days_until(expires_on, today)
    if days is None:
        return ExpiryState.NO_EXPIRY
    if days < 0:
        return ExpiryState.EXPIRED
    if days <= 30:
        return ExpiryState.EXPIRING_30
    if days <= 60:
        return ExpiryState.EXPIRING_60
    if days <= 90:
        return ExpiryState.EXPIRING_90
    return ExpiryState.CURRENT


def severity_of(state: ExpiryState) -> Severity:
    return _SEVERITY[state]


def worst(severities: list[Severity]) -> Severity:
    return max(severities, key=_RANK.__getitem__, default=Severity.OK)


def rank(severity: Severity) -> int:
    return _RANK[severity]
