from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.enums import CallResultStatus
from app.schemas.common import ORMModel


class NodeOut(BaseModel):
    id: str
    title: str
    description: str
    kind: str


class WorkflowOut(BaseModel):
    name: str
    title: str
    description: str
    trigger: str
    nodes: list[NodeOut]
    runs: int
    success_rate: float | None
    last_run_at: datetime | None
    last_status: str | None
    active_run_id: uuid.UUID | None


class StepOut(ORMModel):
    node: str
    seq: int
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    output: dict[str, Any]


class ReviewTaskOut(ORMModel):
    id: uuid.UUID
    run_id: uuid.UUID | None
    kind: str
    severity: str
    title: str
    detail: str
    entity_type: str
    entity_id: uuid.UUID
    payload: dict[str, Any]
    status: str
    decided_by: str | None
    decided_at: datetime | None
    reason: str | None
    created_at: datetime


class RunOut(BaseModel):
    id: uuid.UUID
    workflow: str
    title: str
    status: str
    trigger: str
    started_by: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    steps_done: int
    steps_total: int
    summary: dict[str, Any]
    error: str | None


class RunDetail(RunOut):
    steps: list[StepOut]
    review_tasks: list[ReviewTaskOut]


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(None, max_length=1000)
    status_override: CallResultStatus | None = None


class DashboardOut(BaseModel):
    providers: int
    providers_flagged: int
    credentials_expiring_30: int
    credentials_expired: int
    enrollments_open: int
    enrollments_due: int
    open_reviews: int
    calls_7d: int
    hold_minutes_7d: float
    auto_applied_7d: int
    runs_active: int
    recent_runs: list[RunOut]
