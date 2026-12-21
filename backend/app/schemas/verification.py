from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.core.enums import VerificationOutcome, VerificationSource
from app.schemas.common import ORMModel


class VerificationOut(ORMModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    credential_id: uuid.UUID | None
    source: VerificationSource
    outcome: VerificationOutcome
    summary: str
    details: dict[str, Any]
    checked_at: datetime


class ExclusionListStatus(ORMModel):
    imported: bool
    rows: int
    source: str | None
    imported_at: datetime | None
