"""Everything the voice agent may say about an application, and nothing more."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True, slots=True)
class CallContext:
    organization: str
    caller_name: str
    provider_first_name: str
    provider_last_name: str
    provider_degree: str | None
    npi: str
    payer_name: str
    tax_id: str | None = None
    application_ref: str | None = None
    submitted_on: date | None = None
    callback_phone: str | None = None
    ivr_hints: list[dict[str, object]] = field(default_factory=list)

    @property
    def provider_name(self) -> str:
        prefix = (
            "Dr. "
            if (self.provider_degree or "").upper().replace(".", "")
            in {
                "MD",
                "DO",
                "DPM",
                "DDS",
            }
            else ""
        )
        return f"{prefix}{self.provider_first_name} {self.provider_last_name}"

    @property
    def identifiers(self) -> set[str]:
        """Digit strings the agent is allowed to speak or key in."""
        values = {
            self.npi,
            self.tax_id or "",
            self.application_ref or "",
            self.callback_phone or "",
        }
        return {"".join(ch for ch in v if ch.isdigit()) for v in values if v}


def spell(value: str) -> str:
    """Read identifiers digit by digit, the way a person would on the phone."""
    return " ".join(ch for ch in value if ch.isalnum())
