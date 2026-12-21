from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import EnrollmentKind, EnrollmentStatus, EventSource, PayerType
from app.schemas.common import ORMModel

PHONE = r"^\+?[0-9 ()-]{7,20}$"


class IvrMenuHint(BaseModel):
    match: list[str] = Field(min_length=1)
    digits: str = Field(pattern=r"^[0-9*#w]{1,10}$")


class IvrProfile(BaseModel):
    menu: list[IvrMenuHint] = Field(default_factory=list)


class PayerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    payer_type: PayerType = PayerType.COMMERCIAL
    phone: str | None = Field(default=None, pattern=PHONE)
    portal_url: str | None = Field(default=None, max_length=500)
    ivr_profile: IvrProfile = Field(default_factory=IvrProfile)
    typical_turnaround_days: int | None = Field(default=None, ge=1, le=365)
    followup_interval_days: int | None = Field(default=None, ge=1, le=90)
    notes: str | None = Field(default=None, max_length=4000)


class PayerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    payer_type: PayerType | None = None
    phone: str | None = Field(default=None, pattern=PHONE)
    portal_url: str | None = Field(default=None, max_length=500)
    ivr_profile: IvrProfile | None = None
    typical_turnaround_days: int | None = Field(default=None, ge=1, le=365)
    followup_interval_days: int | None = Field(default=None, ge=1, le=90)
    notes: str | None = Field(default=None, max_length=4000)


class PayerOut(ORMModel):
    id: uuid.UUID
    name: str
    payer_type: PayerType
    phone: str | None
    portal_url: str | None
    ivr_profile: dict[str, Any]
    typical_turnaround_days: int | None
    followup_interval_days: int | None
    notes: str | None


class EnrollmentCreate(BaseModel):
    provider_id: uuid.UUID
    payer_id: uuid.UUID
    kind: EnrollmentKind = EnrollmentKind.INITIAL
    status: EnrollmentStatus = EnrollmentStatus.NOT_SUBMITTED
    application_ref: str | None = Field(default=None, max_length=64)
    submitted_on: date | None = None
    notes: str | None = Field(default=None, max_length=4000)


class EnrollmentUpdate(BaseModel):
    status: EnrollmentStatus | None = None
    application_ref: str | None = Field(default=None, max_length=64)
    submitted_on: date | None = None
    effective_date: date | None = None
    payer_provider_id: str | None = Field(default=None, max_length=64)
    next_follow_up_on: date | None = None
    notes: str | None = Field(default=None, max_length=4000)


class NoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class EnrollmentEventOut(ORMModel):
    id: uuid.UUID
    kind: str
    from_status: str | None
    to_status: str | None
    summary: str
    data: dict[str, Any]
    source: EventSource
    actor_label: str
    created_at: datetime


class EnrollmentOut(BaseModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    provider_name: str
    provider_npi: str
    payer_id: uuid.UUID
    payer_name: str
    kind: EnrollmentKind
    status: EnrollmentStatus
    application_ref: str | None
    submitted_on: date | None
    effective_date: date | None
    payer_provider_id: str | None
    missing_items: list[str]
    last_reference_number: str | None
    last_status_check_at: datetime | None
    next_follow_up_on: date | None
    days_in_process: int | None
    is_due: bool
    notes: str | None
    created_at: datetime


class EnrollmentDetail(EnrollmentOut):
    events: list[EnrollmentEventOut]
