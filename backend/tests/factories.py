"""Helpers that create records through the public API."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import httpx

from app.services.npi import with_check_digit

_counter = iter(range(100000, 999999))


def npi() -> str:
    return with_check_digit(f"1{next(_counter):06d}00"[:9])


async def create_provider(
    client: httpx.AsyncClient, headers: dict[str, str], **overrides: Any
) -> dict[str, Any]:
    body = {
        "first_name": "Maria",
        "last_name": "Lopez",
        "degree": "MD",
        "npi": npi(),
        "specialty": "Family Medicine",
        "primary_state": "TX",
        "status": "active",
        **overrides,
    }
    response = await client.post("/api/providers", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def add_credential(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    provider_id: str,
    *,
    kind: str = "state_license",
    days: int | None = 400,
    **overrides: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": kind,
        "issuer": "Texas Medical Board",
        "number": "Q12345",
        "state": "TX",
        "issued_on": str(date.today() - timedelta(days=700)),
        "expires_on": None if days is None else str(date.today() + timedelta(days=days)),
        **overrides,
    }
    response = await client.post(
        f"/api/providers/{provider_id}/credentials", headers=headers, json=body
    )
    assert response.status_code == 201, response.text
    return response.json()


async def create_payer(
    client: httpx.AsyncClient, headers: dict[str, str], **overrides: Any
) -> dict[str, Any]:
    body = {
        "name": "Lone Star Health Plan",
        "payer_type": "commercial",
        "phone": "+1 800 555 0101",
        "typical_turnaround_days": 90,
        **overrides,
    }
    response = await client.post("/api/payers", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def create_enrollment(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    provider_id: str,
    payer_id: str,
    **overrides: Any,
) -> dict[str, Any]:
    body = {
        "provider_id": provider_id,
        "payer_id": payer_id,
        "status": "submitted",
        "application_ref": "APP-1001",
        "submitted_on": str(date.today() - timedelta(days=30)),
        **overrides,
    }
    response = await client.post("/api/enrollments", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()
