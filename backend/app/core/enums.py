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


class PayerType(StrEnum):
    COMMERCIAL = "commercial"
    MEDICARE = "medicare"
    MEDICARE_ADVANTAGE = "medicare_advantage"
    MEDICAID = "medicaid"


class EnrollmentKind(StrEnum):
    INITIAL = "initial"
    RECREDENTIALING = "recredentialing"
    REVALIDATION = "revalidation"


class EnrollmentStatus(StrEnum):
    NOT_SUBMITTED = "not_submitted"
    SUBMITTED = "submitted"
    IN_REVIEW = "in_review"
    PENDING_INFO = "pending_info"
    APPROVED = "approved"
    DENIED = "denied"
    WITHDRAWN = "withdrawn"


# Applications the agent keeps chasing.
OPEN_ENROLLMENT_STATUSES = frozenset(
    {EnrollmentStatus.SUBMITTED, EnrollmentStatus.IN_REVIEW, EnrollmentStatus.PENDING_INFO}
)


class EventSource(StrEnum):
    USER = "user"
    CALL = "call"
    WORKFLOW = "workflow"


class CallStatus(StrEnum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    NO_ANSWER = "no_answer"


class CallPhase(StrEnum):
    DIALING = "dialing"
    IVR = "ivr"
    ON_HOLD = "on_hold"
    WITH_REP = "with_rep"
    ENDED = "ended"


class Speaker(StrEnum):
    AGENT = "agent"
    IVR = "ivr"
    HOLD = "hold"
    REP = "rep"
    SYSTEM = "system"


class CallResultStatus(StrEnum):
    """What the payer said about the application."""

    APPROVED = "approved"
    IN_REVIEW = "in_review"
    PENDING_INFO = "pending_info"
    DENIED = "denied"
    NOT_FOUND = "not_found"
    UNKNOWN = "unknown"


class WorkflowName(StrEnum):
    CREDENTIAL_MONITOR = "credential_monitor"
    ENROLLMENT_FOLLOWUP = "enrollment_followup"


class RunStatus(StrEnum):
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    WAITING_FOR_CALLS = "waiting_for_calls"
    COMPLETED = "completed"
    FAILED = "failed"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    WAITING = "waiting"
    SKIPPED = "skipped"
    FAILED = "failed"


class ReviewKind(StrEnum):
    CREDENTIAL_ALERT = "credential_alert"
    CALL_RESULT = "call_result"


class ReviewStatus(StrEnum):
    OPEN = "open"
    APPROVED = "approved"
    REJECTED = "rejected"
