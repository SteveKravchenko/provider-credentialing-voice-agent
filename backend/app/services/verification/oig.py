"""OIG List of Excluded Individuals/Entities (LEIE): import and matching."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VerificationOutcome, VerificationSource
from app.models.provider import Provider
from app.models.verification import DatasetImport, OigExclusion
from app.services.verification.types import CheckResult, normalize_name

DATASET = "oig_leie"
SAMPLE = Path(__file__).resolve().parents[2] / "data" / "leie_sample.csv"


def _date(value: str | None) -> date | None:
    if not value or value.strip("0") == "":
        return None
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        return None


def parse_csv(text: str) -> list[OigExclusion]:
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        npi = (row.get("NPI") or "").strip()
        rows.append(
            OigExclusion(
                npi=None if not npi or set(npi) == {"0"} else npi,
                last_name=(row.get("LASTNAME") or "").strip(),
                first_name=(row.get("FIRSTNAME") or "").strip() or None,
                business_name=(row.get("BUSNAME") or "").strip() or None,
                specialty=(row.get("SPECIALTY") or "").strip() or None,
                state=(row.get("STATE") or "").strip()[:2] or None,
                exclusion_type=(row.get("EXCLTYPE") or "").strip() or None,
                excluded_on=_date(row.get("EXCLDATE")),
                reinstated_on=_date(row.get("REINDATE")),
            )
        )
    return rows


async def import_csv(session: AsyncSession, text: str, source: str) -> int:
    """Replace the exclusion list with the given CSV in one transaction."""
    rows = parse_csv(text)
    await session.execute(delete(OigExclusion))
    session.add_all(rows)
    session.add(DatasetImport(dataset=DATASET, rows=len(rows), source=source))
    await session.commit()
    return len(rows)


async def import_from_url(session: AsyncSession, url: str) -> int:
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
    return await import_csv(session, response.text, url)


async def import_sample(session: AsyncSession) -> int:
    return await import_csv(session, SAMPLE.read_text(), "bundled sample")


async def last_import(session: AsyncSession) -> DatasetImport | None:
    return await session.scalar(
        select(DatasetImport)
        .where(DatasetImport.dataset == DATASET)
        .order_by(DatasetImport.imported_at.desc())
        .limit(1)
    )


async def check(session: AsyncSession, provider: Provider) -> CheckResult:
    source = VerificationSource.OIG_LEIE
    imported = await last_import(session)
    if imported is None:
        return CheckResult(
            source,
            VerificationOutcome.ERROR,
            "The OIG exclusion list has not been imported yet.",
        )
    active = OigExclusion.reinstated_on.is_(None)
    by_npi = await session.scalar(
        select(OigExclusion).where(OigExclusion.npi == provider.npi, active)
    )
    list_info = {"list_imported_at": imported.imported_at.isoformat(), "rows": imported.rows}
    if by_npi is not None:
        return CheckResult(
            source,
            VerificationOutcome.EXCLUDED,
            f"Excluded by OIG ({by_npi.exclusion_type}) since {by_npi.excluded_on}.",
            {
                **list_info,
                "match": "npi",
                "exclusion_type": by_npi.exclusion_type,
                "excluded_on": str(by_npi.excluded_on),
                "issues": [{"field": "oig_exclusion", "severity": "critical"}],
            },
        )
    candidates = await session.scalars(
        select(OigExclusion).where(
            func.upper(OigExclusion.last_name) == provider.last_name.upper(),
            active,
            or_(OigExclusion.npi.is_(None), OigExclusion.npi != provider.npi),
        )
    )
    first = normalize_name(provider.first_name)
    for row in candidates:
        if normalize_name(row.first_name) == first and row.npi is None:
            return CheckResult(
                source,
                VerificationOutcome.MISMATCH,
                "Possible OIG exclusion name match without an NPI; confirm identity manually.",
                {
                    **list_info,
                    "match": "name",
                    "state": row.state,
                    "excluded_on": str(row.excluded_on),
                    "issues": [{"field": "oig_possible_match", "severity": "critical"}],
                },
            )
    return CheckResult(
        source, VerificationOutcome.VERIFIED, "Not on the OIG exclusion list.", list_info
    )
