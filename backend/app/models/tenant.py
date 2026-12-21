from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.core.enums import Role
from app.core.security import EncryptedString

DEFAULT_TENANT_SETTINGS: dict[str, Any] = {
    "auto_apply_confidence": 0.8,
    "followup_interval_days": 14,
    "transcript_retention_days": 365,
    "caller_name": "CredVoice assistant",
}


class Tenant(IdMixin, TimestampMixin, Base):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    tax_id: Mapped[str | None] = mapped_column(EncryptedString())
    callback_phone: Mapped[str | None] = mapped_column(String(32))
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=lambda: dict(DEFAULT_TENANT_SETTINGS)
    )

    users: Mapped[list[User]] = relationship(back_populates="tenant")

    def setting(self, key: str) -> Any:
        return {**DEFAULT_TENANT_SETTINGS, **(self.settings or {})}.get(key)


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default=Role.SPECIALIST)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    tenant: Mapped[Tenant] = relationship(back_populates="users")
