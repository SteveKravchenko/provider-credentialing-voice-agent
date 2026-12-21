from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.core.enums import EnrollmentKind, EnrollmentStatus, PayerType
from app.models.provider import Provider


class Payer(IdMixin, TimestampMixin, Base):
    __tablename__ = "payers"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    payer_type: Mapped[str] = mapped_column(String(30), default=PayerType.COMMERCIAL)
    phone: Mapped[str | None] = mapped_column(String(32))
    portal_url: Mapped[str | None] = mapped_column(String(500))
    # Optional hints for the voice agent: {"menu": [{"match": ["provider"], "digits": "2"}]}
    ivr_profile: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    typical_turnaround_days: Mapped[int | None] = mapped_column(Integer)
    followup_interval_days: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)


class Enrollment(IdMixin, TimestampMixin, Base):
    __tablename__ = "enrollments"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    provider_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("providers.id", ondelete="CASCADE"), index=True
    )
    payer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payers.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30), default=EnrollmentKind.INITIAL)
    status: Mapped[str] = mapped_column(String(30), default=EnrollmentStatus.NOT_SUBMITTED)
    application_ref: Mapped[str | None] = mapped_column(String(64))
    submitted_on: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    payer_provider_id: Mapped[str | None] = mapped_column(String(64))
    missing_items: Mapped[list[str]] = mapped_column(JSON, default=list)
    last_reference_number: Mapped[str | None] = mapped_column(String(64))
    last_status_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_follow_up_on: Mapped[date | None] = mapped_column(Date, index=True)
    notes: Mapped[str | None] = mapped_column(Text)

    provider: Mapped[Provider] = relationship(lazy="joined")
    payer: Mapped[Payer] = relationship(lazy="joined")
    events: Mapped[list[EnrollmentEvent]] = relationship(
        back_populates="enrollment",
        cascade="all, delete-orphan",
        order_by="EnrollmentEvent.created_at.desc()",
    )


class EnrollmentEvent(IdMixin, Base):
    __tablename__ = "enrollment_events"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    enrollment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("enrollments.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str | None] = mapped_column(String(30))
    summary: Mapped[str] = mapped_column(String(1000))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(20))
    actor_label: Mapped[str] = mapped_column(String(320))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    enrollment: Mapped[Enrollment] = relationship(back_populates="events")
