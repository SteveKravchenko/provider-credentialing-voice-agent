from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.enums import (
    CredentialKind,
    ExpiryState,
    ProviderStatus,
    Severity,
    VerificationStatus,
)
from app.services.npi import is_valid_npi

STATE = r"^[A-Z]{2}$"


class ProviderBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    degree: str | None = Field(default=None, max_length=20)
    specialty: str | None = Field(default=None, max_length=120)
    taxonomy_code: str | None = Field(default=None, pattern=r"^[0-9A-Z]{10}$")
    email: EmailStr | None = None
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9 ()-]{7,20}$")
    primary_state: str | None = Field(default=None, pattern=STATE)
    caqh_id: str | None = Field(default=None, pattern=r"^\d{5,10}$")
    notes: str | None = Field(default=None, max_length=4000)


def _npi(value: str) -> str:
    if not is_valid_npi(value):
        raise ValueError("NPI must be 10 digits with a valid check digit")
    return value


class ProviderCreate(ProviderBase):
    npi: str
    status: ProviderStatus = ProviderStatus.ONBOARDING

    _check_npi = field_validator("npi")(_npi)


class ProviderUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    degree: str | None = Field(default=None, max_length=20)
    npi: str | None = None
    specialty: str | None = Field(default=None, max_length=120)
    taxonomy_code: str | None = Field(default=None, pattern=r"^[0-9A-Z]{10}$")
    email: EmailStr | None = None
    phone: str | None = Field(default=None, pattern=r"^\+?[0-9 ()-]{7,20}$")
    primary_state: str | None = Field(default=None, pattern=STATE)
    caqh_id: str | None = Field(default=None, pattern=r"^\d{5,10}$")
    status: ProviderStatus | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("npi")
    @classmethod
    def _check_npi(cls, value: str | None) -> str | None:
        return None if value is None else _npi(value)


class CredentialBase(BaseModel):
    issuer: str | None = Field(default=None, max_length=200)
    state: str | None = Field(default=None, pattern=STATE)
    issued_on: date | None = None
    expires_on: date | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _dates(self) -> CredentialBase:
        if self.issued_on and self.expires_on and self.expires_on < self.issued_on:
            raise ValueError("expires_on must be after issued_on")
        return self


class CredentialCreate(CredentialBase):
    kind: CredentialKind
    number: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _state_required(self) -> CredentialCreate:
        if self.kind in {CredentialKind.STATE_LICENSE, CredentialKind.CDS} and not self.state:
            raise ValueError("state is required for state licences and CDS registrations")
        if (
            self.kind == CredentialKind.DEA
            and self.number
            and not (len(self.number) == 9 and self.number[:2].isalpha())
        ):
            raise ValueError("DEA numbers are two letters followed by seven digits")
        return self


class CredentialUpdate(CredentialBase):
    number: str | None = Field(default=None, max_length=64)
    verification_status: VerificationStatus | None = None


class CredentialOut(BaseModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    kind: CredentialKind
    issuer: str | None
    number_masked: str | None
    state: str | None
    issued_on: date | None
    expires_on: date | None
    days_remaining: int | None
    expiry_state: ExpiryState
    severity: Severity
    verification_status: VerificationStatus
    last_verified_at: datetime | None
    notes: str | None


class ExpiringCredentialOut(CredentialOut):
    provider_name: str
    provider_npi: str


class ProviderSummary(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    degree: str | None
    display_name: str
    npi: str
    specialty: str | None
    primary_state: str | None
    status: ProviderStatus
    credential_count: int
    worst_severity: Severity
    next_expiry: date | None
    created_at: datetime


class ProviderDetail(ProviderSummary):
    taxonomy_code: str | None
    email: str | None
    phone: str | None
    caqh_id: str | None
    notes: str | None
    credentials: list[CredentialOut]


class RevealedNumber(BaseModel):
    number: str | None
