"""NPPES NPI Registry client (https://npiregistry.cms.hhs.gov/api-page)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.enums import VerificationOutcome, VerificationSource
from app.models.provider import Provider
from app.services.verification.types import CheckResult, normalize_name

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "nppes_fixtures.json"


@dataclass(slots=True)
class Taxonomy:
    code: str
    description: str
    primary: bool
    state: str | None
    license: str | None


@dataclass(slots=True)
class NppesRecord:
    npi: str
    first_name: str
    last_name: str
    credential: str | None
    status: str
    taxonomies: list[Taxonomy] = field(default_factory=list)

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> NppesRecord:
        basic = raw.get("basic", {})
        return cls(
            npi=str(raw.get("number", "")),
            first_name=basic.get("first_name", ""),
            last_name=basic.get("last_name", ""),
            credential=basic.get("credential"),
            status=basic.get("status", "A"),
            taxonomies=[
                Taxonomy(
                    code=t.get("code", ""),
                    description=t.get("desc", ""),
                    primary=bool(t.get("primary")),
                    state=t.get("state"),
                    license=t.get("license"),
                )
                for t in raw.get("taxonomies", [])
            ],
        )


class NppesClient(Protocol):
    async def lookup(self, npi: str) -> NppesRecord | None: ...


class LiveNppesClient:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url
        self._transport = transport

    async def lookup(self, npi: str) -> NppesRecord | None:
        async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
            last_error: Exception | None = None
            for _ in range(3):
                try:
                    response = await client.get(
                        self._base_url, params={"version": "2.1", "number": npi}
                    )
                    response.raise_for_status()
                    break
                except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                    last_error = exc
            else:
                raise RuntimeError(f"NPPES unavailable: {last_error}") from last_error
        payload = response.json()
        if payload.get("Errors"):
            return None
        results = payload.get("results") or []
        return NppesRecord.parse(results[0]) if results else None


class FixtureNppesClient:
    """Bundled registry records (demo data, tests, offline installs)."""

    def __init__(self, records: dict[str, dict[str, Any]]) -> None:
        self.records = records

    async def lookup(self, npi: str) -> NppesRecord | None:
        raw = self.records.get(npi)
        return NppesRecord.parse(raw) if raw else None


@lru_cache
def _fixture_records() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(FIXTURES.read_text())["results"]
    return data


def get_nppes_client() -> NppesClient:
    settings = get_settings()
    if settings.verification_mode == "fixtures":
        return FixtureNppesClient(_fixture_records())
    return LiveNppesClient(settings.nppes_base_url)


def compare(provider: Provider, record: NppesRecord | None) -> CheckResult:
    source = VerificationSource.NPPES
    if record is None:
        return CheckResult(
            source,
            VerificationOutcome.NOT_FOUND,
            f"NPI {provider.npi} was not found in NPPES (it may be deactivated).",
            {"issues": [{"field": "npi", "severity": "critical"}]},
        )
    issues: list[dict[str, Any]] = []
    if record.status != "A":
        issues.append({"field": "status", "severity": "critical", "found": record.status})
    if normalize_name(record.last_name) != normalize_name(provider.last_name):
        issues.append(
            {
                "field": "last_name",
                "severity": "critical",
                "expected": provider.last_name,
                "found": record.last_name.title(),
            }
        )
    if normalize_name(record.first_name)[:3] != normalize_name(provider.first_name)[:3]:
        issues.append(
            {
                "field": "first_name",
                "severity": "warning",
                "expected": provider.first_name,
                "found": record.first_name.title(),
            }
        )
    codes = {t.code for t in record.taxonomies}
    if provider.taxonomy_code and provider.taxonomy_code not in codes:
        issues.append(
            {
                "field": "taxonomy",
                "severity": "warning",
                "expected": provider.taxonomy_code,
                "found": sorted(codes),
            }
        )
    details: dict[str, Any] = {
        "issues": issues,
        "registry": {
            "name": f"{record.first_name.title()} {record.last_name.title()}",
            "credential": record.credential,
            "status": record.status,
            "taxonomies": [
                {"code": t.code, "description": t.description, "state": t.state}
                for t in record.taxonomies
            ],
        },
    }
    if issues:
        fields = ", ".join(i["field"].replace("_", " ") for i in issues)
        return CheckResult(
            source, VerificationOutcome.MISMATCH, f"NPPES record differs: {fields}.", details
        )
    return CheckResult(
        source, VerificationOutcome.VERIFIED, "NPI is active and matches NPPES.", details
    )
