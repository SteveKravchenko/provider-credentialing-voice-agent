"""Hash-chained audit log.

Each entry stores ``sha256(prev_hash + canonical(entry))``. A per-tenant advisory
lock serialises writers so the chain never forks.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import Principal
from app.models.audit import AuditEntry

GENESIS = "0" * 64


@dataclass(frozen=True, slots=True)
class Actor:
    id: uuid.UUID | None
    label: str

    @classmethod
    def of(cls, principal: Principal) -> Actor:
        return cls(id=principal.user_id, label=principal.email)

    @classmethod
    def system(cls, name: str) -> Actor:
        return cls(id=None, label=f"agent:{name}")


def _digest(prev_hash: str, entry: dict[str, Any]) -> str:
    canonical = json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev_hash + canonical).encode()).hexdigest()


def _payload(e: AuditEntry) -> dict[str, Any]:
    return {
        "tenant_id": str(e.tenant_id),
        "actor_id": str(e.actor_id) if e.actor_id else None,
        "actor_label": e.actor_label,
        "action": e.action,
        "entity_type": e.entity_type,
        "entity_id": e.entity_id,
        "data": e.data,
        "created_at": e.created_at.astimezone(UTC).isoformat(),
    }


async def record(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: object | None = None,
    data: dict[str, Any] | None = None,
) -> AuditEntry:
    """Append an audit entry inside the caller's transaction."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"audit:{tenant_id}"},
    )
    prev = await session.scalar(
        select(AuditEntry.hash)
        .where(AuditEntry.tenant_id == tenant_id)
        .order_by(AuditEntry.id.desc())
        .limit(1)
    )
    entry = AuditEntry(
        tenant_id=tenant_id,
        actor_id=actor.id,
        actor_label=actor.label,
        action=action,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        data=json.loads(json.dumps(data or {}, default=str)),
        created_at=datetime.now(UTC),
        prev_hash=prev or GENESIS,
    )
    entry.hash = _digest(entry.prev_hash, _payload(entry))
    session.add(entry)
    await session.flush()
    return entry


@dataclass(slots=True)
class ChainReport:
    valid: bool
    entries: int
    broken_at: int | None = None


async def verify_chain(session: AsyncSession, tenant_id: uuid.UUID) -> ChainReport:
    prev = GENESIS
    count = 0
    rows = await session.stream_scalars(
        select(AuditEntry).where(AuditEntry.tenant_id == tenant_id).order_by(AuditEntry.id)
    )
    async for entry in rows:
        count += 1
        if entry.prev_hash != prev or entry.hash != _digest(prev, _payload(entry)):
            return ChainReport(valid=False, entries=count, broken_at=entry.id)
        prev = entry.hash
    return ChainReport(valid=True, entries=count)


async def count_entries(session: AsyncSession, tenant_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count()).select_from(AuditEntry).where(AuditEntry.tenant_id == tenant_id)
        )
        or 0
    )
