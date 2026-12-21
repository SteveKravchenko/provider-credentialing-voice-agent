from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.enums import Role
from app.schemas.common import ORMModel


def _strong(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters")
    if password.isalpha() or password.isdigit():
        raise ValueError("Password must mix letters with digits or symbols")
    return password


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class SignupRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(max_length=256)

    _pw = field_validator("password")(_strong)


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class TenantOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    tax_id_masked: str | None
    callback_phone: str | None
    settings: dict[str, Any]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut
    organization: TenantOut


class MeResponse(BaseModel):
    user: UserOut
    organization: TenantOut


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: Role = Role.SPECIALIST
    password: str = Field(max_length=256)

    _pw = field_validator("password")(_strong)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: Role | None = None
    is_active: bool | None = None


class OrganizationSettings(BaseModel):
    auto_apply_confidence: float | None = Field(default=None, ge=0.5, le=1.0)
    followup_interval_days: int | None = Field(default=None, ge=1, le=90)
    transcript_retention_days: int | None = Field(default=None, ge=30, le=3650)
    caller_name: str | None = Field(default=None, min_length=2, max_length=80)


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    tax_id: str | None = Field(default=None, pattern=r"^\d{2}-?\d{7}$")
    callback_phone: str | None = Field(default=None, pattern=r"^\+?[0-9 ()-]{7,20}$")
    settings: OrganizationSettings | None = None


class AuditEntryOut(ORMModel):
    id: int
    actor_id: uuid.UUID | None
    actor_label: str
    action: str
    entity_type: str
    entity_id: str | None
    data: dict[str, Any]
    created_at: datetime
    hash: str


class ChainVerification(BaseModel):
    valid: bool
    entries: int
    broken_at: int | None
