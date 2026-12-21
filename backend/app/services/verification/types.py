from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.core.enums import VerificationOutcome, VerificationSource


@dataclass(slots=True)
class CheckResult:
    source: VerificationSource
    outcome: VerificationOutcome
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    credential_id: uuid.UUID | None = None


def normalize_name(value: str | None) -> str:
    return re.sub(r"[^A-Z]", "", (value or "").upper())
