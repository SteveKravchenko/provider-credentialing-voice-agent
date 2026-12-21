"""Turns what the payer representative said into a structured, scored result."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.core.enums import CallResultStatus

MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december"
DATE = (
    rf"((?:{MONTHS}) \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}"
    r"|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})"
)

STATUS_PATTERNS: list[tuple[CallResultStatus, str]] = [
    (
        CallResultStatus.NOT_FOUND,
        r"not (finding|seeing|able to (find|locate))|no (record|application) (on file|under|for)"
        r"|unable to locate|can(no|')t (find|locate)|hasn't been received|has not been received",
    ),
    (CallResultStatus.DENIED, r"\b(was|has been|is) (denied|declined|rejected)\b"),
    (
        CallResultStatus.PENDING_INFO,
        r"pending (additional )?information|on hold pending|we still need|still (missing|need)"
        r"|incomplete|is missing|are missing",
    ),
    (
        CallResultStatus.APPROVED,
        r"(?<!not )(?<!not yet )\b(was|has been|is|been) (approved|completed|finalized)\b"
        r"|\bapproved (on|effective|as of)\b|now (participating|in network)",
    ),
    (
        CallResultStatus.IN_REVIEW,
        r"in review|under review|being (reviewed|processed)|in process|still processing"
        r"|credentialing committee|not (yet )?(been )?approved",
    ),
]


class CallOutcome(BaseModel):
    status: CallResultStatus = CallResultStatus.UNKNOWN
    reference_number: str | None = None
    effective_date: date | None = None
    payer_provider_id: str | None = None
    missing_items: list[str] = Field(default_factory=list)
    rep_name: str | None = None
    summary: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    method: str = "rules"
    notes: list[str] = Field(default_factory=list)


def parse_date(value: str) -> date | None:
    cleaned = re.sub(r"(\d)(st|nd|rd|th)", r"\1", value.strip().replace(",", ""))
    for fmt in ("%B %d %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(
                cleaned.title() if fmt.startswith("%B") else cleaned, fmt
            ).date()
        except ValueError:
            continue
    return None


def _squash_spelled(value: str) -> str:
    return re.sub(r"(?<=[A-Za-z0-9]) (?=[A-Za-z0-9])", "", value.strip())


def classify_status(text: str) -> tuple[CallResultStatus, list[CallResultStatus]]:
    lowered = text.lower()
    found = [status for status, pattern in STATUS_PATTERNS if re.search(pattern, lowered)]
    return (found[0] if found else CallResultStatus.UNKNOWN), found


def summarize(o: CallOutcome) -> str:
    parts = [f"Payer reports: {o.status.replace('_', ' ')}."]
    if o.effective_date:
        parts.append(f"Effective {o.effective_date:%B %d, %Y}.")
    if o.payer_provider_id:
        parts.append(f"Provider ID {o.payer_provider_id}.")
    if o.missing_items:
        parts.append("Missing: " + "; ".join(o.missing_items) + ".")
    if o.reference_number:
        parts.append(f"Call reference {o.reference_number}.")
    return " ".join(parts)


class RulesExtractor:
    """Deterministic extraction used offline and as a cross-check for the model."""

    def extract(self, rep_lines: list[str]) -> CallOutcome:
        text = " ".join(rep_lines)
        lowered = text.lower()
        status, found = classify_status(text)
        outcome = CallOutcome(status=status)

        ref = re.search(
            r"reference (?:number|#)?\s*(?:for (?:this|today's) call\s*)?(?:is|will be|:)\s*"
            r"([A-Za-z0-9][A-Za-z0-9 -]{3,24}?)(?:[.,]|$| and)",
            text,
            re.IGNORECASE,
        )
        if ref:
            outcome.reference_number = _squash_spelled(ref.group(1)).upper()
        eff = re.search(rf"effective (?:date )?(?:is |as of |on |of )?{DATE}", lowered)
        if eff:
            outcome.effective_date = parse_date(eff.group(1))
        pid = re.search(
            r"provider (?:id|number|identifier) (?:is |will be )?"
            r"([A-Za-z0-9][A-Za-z0-9 -]{3,20}?)(?:[.,]|$)",
            text,
            re.IGNORECASE,
        )
        if pid and status == CallResultStatus.APPROVED:
            outcome.payer_provider_id = _squash_spelled(pid.group(1)).upper()
        missing = re.search(
            r"(?:we still need|still need|missing|we need|need(?:s)? the)\s+"
            r"(?:a |an |the )?([^.?!]+)",
            lowered,
        )
        if missing and status == CallResultStatus.PENDING_INFO:
            items = re.split(r",\s*(?:and\s+)?|\s+and\s+", missing.group(1))
            outcome.missing_items = [
                re.sub(r"^(a|an|the) ", "", i.strip()) for i in items if len(i.strip()) > 2
            ][:6]
        rep = re.search(r"\b(?:my name is|this is) ([A-Z][a-z]+)", text)
        if rep:
            outcome.rep_name = rep.group(1)

        outcome.confidence = self._confidence(outcome, found)
        if len(set(found)) > 1:
            outcome.notes.append("Representative used wording for several statuses.")
        outcome.summary = summarize(outcome)
        return outcome

    @staticmethod
    def _confidence(o: CallOutcome, found: list[CallResultStatus]) -> float:
        if o.status == CallResultStatus.UNKNOWN:
            return 0.2
        score = 0.95
        if len(set(found)) > 1:
            score -= 0.25
        if not o.reference_number:
            score -= 0.15
        if o.status == CallResultStatus.APPROVED and not o.effective_date:
            score -= 0.1
        if o.status == CallResultStatus.PENDING_INFO and not o.missing_items:
            score -= 0.2
        return round(max(score, 0.1), 2)


class ExtractedFields(BaseModel):
    """Schema Claude fills in from the transcript."""

    status: CallResultStatus
    reference_number: str | None = None
    effective_date: date | None = None
    payer_provider_id: str | None = None
    missing_items: list[str] = Field(default_factory=list)
    rep_name: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class StructuredModel(Protocol):
    async def ainvoke(self, messages: Any) -> Any: ...


EXTRACTION_PROMPT = """You read transcripts of calls between an automated assistant and a
health plan's provider enrollment representative. Report only what the representative
actually said. Never guess identifiers or dates. If the status is unclear, use "unknown".
Statuses: approved, in_review, pending_info, denied, not_found, unknown.
Confidence is your probability (0 to 1) that the status is right."""


class LlmExtractor:
    """Model-based extraction, validated against the transcript and the rules result."""

    def __init__(self, model: StructuredModel) -> None:
        self.model = model
        self.rules = RulesExtractor()

    async def extract(self, rep_lines: list[str]) -> CallOutcome:
        rules = self.rules.extract(rep_lines)
        transcript = "\n".join(f"Representative: {line}" for line in rep_lines)
        try:
            fields: ExtractedFields = await self.model.ainvoke(
                [("system", EXTRACTION_PROMPT), ("human", transcript)]
            )
            llm = CallOutcome(**fields.model_dump())
        except Exception as exc:  # fall back to rules, but say so
            rules.notes.append(f"Model extraction failed ({type(exc).__name__}); used rules.")
            rules.confidence = min(rules.confidence, 0.7)
            return rules
        flat = re.sub(r"[^A-Z0-9]", "", transcript.upper())
        if (
            llm.reference_number
            and re.sub(r"[^A-Z0-9]", "", llm.reference_number.upper()) not in flat
        ):
            llm.notes.append("Discarded a reference number that is not in the transcript.")
            llm.reference_number = rules.reference_number
        if (
            llm.effective_date
            and llm.effective_date != rules.effective_date
            and rules.effective_date
        ):
            llm.notes.append("Effective date disagreed with the transcript; kept the transcript's.")
            llm.effective_date = rules.effective_date
        llm.method = "model+rules"
        if llm.status != rules.status:
            llm.notes.append(f"Rules read the status as {rules.status}; needs review.")
            llm.confidence = min(llm.confidence, 0.5)
        else:
            llm.confidence = max(llm.confidence, rules.confidence)
        llm.summary = summarize(llm)
        return llm
