"""Shared enumerations (stored as strings)."""

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    SPECIALIST = "specialist"
    VIEWER = "viewer"


class ProviderStatus(StrEnum):
    ONBOARDING = "onboarding"
    ACTIVE = "active"
    FLAGGED = "flagged"
    INACTIVE = "inactive"


class CredentialKind(StrEnum):
    STATE_LICENSE = "state_license"
    DEA = "dea"
    CDS = "cds"
    BOARD_CERTIFICATION = "board_certification"
    MALPRACTICE_INSURANCE = "malpractice_insurance"
    CAQH_ATTESTATION = "caqh_attestation"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    FAILED = "failed"


class ExpiryState(StrEnum):
    EXPIRED = "expired"
    EXPIRING_30 = "expiring_30"
    EXPIRING_60 = "expiring_60"
    EXPIRING_90 = "expiring_90"
    CURRENT = "current"
    NO_EXPIRY = "no_expiry"


class Severity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    NOTICE = "notice"
    OK = "ok"


class VerificationSource(StrEnum):
    NPPES = "nppes"
    OIG_LEIE = "oig_leie"
    STATE_BOARD = "state_board"


class VerificationOutcome(StrEnum):
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    EXCLUDED = "excluded"
    NOT_FOUND = "not_found"
    MANUAL_REQUIRED = "manual_required"
    ERROR = "error"
