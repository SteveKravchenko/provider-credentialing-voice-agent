from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.core.enums import ProviderStatus, VerificationStatus
from app.core.security import EncryptedString


class Provider(IdMixin, TimestampMixin, Base):
    __tablename__ = "providers"
    __table_args__ = (UniqueConstraint("tenant_id", "npi", name="uq_providers_tenant_npi"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    degree: Mapped[str | None] = mapped_column(String(20))
    npi: Mapped[str] = mapped_column(String(10))
    specialty: Mapped[str | None] = mapped_column(String(120))
    taxonomy_code: Mapped[str | None] = mapped_column(String(10))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(32))
    primary_state: Mapped[str | None] = mapped_column(String(2))
    caqh_id: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=ProviderStatus.ONBOARDING)
    notes: Mapped[str | None] = mapped_column(Text)

    credentials: Mapped[list[Credential]] = relationship(
        back_populates="provider", cascade="all, delete-orphan", order_by="Credential.expires_on"
    )

    @property
    def display_name(self) -> str:
        name = f"{self.first_name} {self.last_name}"
        return f"{name}, {self.degree}" if self.degree else name


class Credential(IdMixin, TimestampMixin, Base):
    __tablename__ = "credentials"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(40))
    issuer: Mapped[str | None] = mapped_column(String(200))
    number: Mapped[str | None] = mapped_column(EncryptedString())
    state: Mapped[str | None] = mapped_column(String(2))
    issued_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date, index=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), default=VerificationStatus.UNVERIFIED
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)

    provider: Mapped[Provider] = relationship(back_populates="credentials")
