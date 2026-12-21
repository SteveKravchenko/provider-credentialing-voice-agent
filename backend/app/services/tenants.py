from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import mask
from app.models.tenant import DEFAULT_TENANT_SETTINGS, Tenant
from app.schemas.auth import TenantOut


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or "org"


async def unique_slug(session: AsyncSession, name: str) -> str:
    base = slugify(name)
    slug = base
    while await session.scalar(select(Tenant.id).where(Tenant.slug == slug)):
        slug = f"{base}-{uuid.uuid4().hex[:6]}"
    return slug


def tenant_out(tenant: Tenant) -> TenantOut:
    return TenantOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        tax_id_masked=mask(tenant.tax_id),
        callback_phone=tenant.callback_phone,
        settings={**DEFAULT_TENANT_SETTINGS, **(tenant.settings or {})},
    )
