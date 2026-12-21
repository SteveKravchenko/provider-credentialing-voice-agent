from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.common import ORMModel


class CallEventOut(ORMModel):
    seq: int
    t_ms: int
    speaker: str
    kind: str
    text: str
    data: dict[str, Any]


class CallOut(BaseModel):
    id: uuid.UUID
    enrollment_id: uuid.UUID
    workflow_run_id: uuid.UUID | None
    provider_name: str
    payer_name: str
    channel: str
    status: str
    phase: str
    to_number: str | None
    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: int
    hold_seconds: int
    end_reason: str | None
    outcome_status: str | None
    confidence: float | None
    applied: str | None
    summary: str | None
    requested_by: str
    error: str | None


class CallDetail(CallOut):
    outcome: dict[str, Any]
    events: list[CallEventOut]
