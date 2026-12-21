"""Phone menu navigation: picks the option that leads to provider enrollment."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.voice.context import CallContext
from app.voice.events import Action, Press, Say, Wait

WORD_KEYS = {
    "star": "*",
    "pound": "#",
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
KEY = r"(\d|star|pound|zero|one|two|three|four|five|six|seven|eight|nine)"
OPTION_PATTERNS = (
    re.compile(
        rf"(?:for|to|if you are|if you're|if you would like to) ([^.;]+?),? (?:please )?press {KEY}"
    ),
    re.compile(rf"press {KEY} (?:for|to) ([^.;,]+)"),
)
GOOD = {
    "credentialing": 6,
    "enrollment": 6,
    "enrolment": 6,
    "application status": 6,
    "network": 3,
    "contracting": 3,
    "participation": 3,
    "provider": 4,
    "representative": 1,
    "agent": 1,
    "all other": 1,
    "other": 1,
}
BAD = {
    "member": -6,
    "pharmacy": -5,
    "claim": -3,
    "eligibility": -3,
    "benefit": -3,
    "prior auth": -4,
    "authorization": -4,
    "repeat": -8,
    "spanish": -8,
    "español": -8,
    "hear": -2,
    "fax": -4,
    "dental": -3,
    "vision": -3,
}


@dataclass(slots=True)
class MenuOption:
    key: str
    label: str
    score: int


def parse_options(prompt: str) -> list[MenuOption]:
    text = prompt.lower()
    options: dict[str, MenuOption] = {}
    for pattern in OPTION_PATTERNS:
        for match in pattern.finditer(text):
            first, second = match.group(1), match.group(2)
            key, label = (second, first) if pattern is OPTION_PATTERNS[0] else (first, second)
            key = WORD_KEYS.get(key, key)
            label = label.strip()
            score = sum(v for k, v in GOOD.items() if k in label) + sum(
                v for k, v in BAD.items() if k in label
            )
            options.setdefault(key, MenuOption(key, label, score))
    return list(options.values())


class IvrNavigator:
    def __init__(self, context: CallContext) -> None:
        self.context = context
        self._prompts: dict[str, int] = {}

    def respond(self, prompt: str) -> Action:
        text = prompt.lower()
        seen = self._prompts.get(text, 0)
        self._prompts[text] = seen + 1

        identifier = self._identifier_request(text)
        if identifier is not None:
            return identifier

        for hint in self.context.ivr_hints:
            raw = hint.get("match", [])
            matches = [str(m).lower() for m in (raw if isinstance(raw, list) else [raw])]
            if any(m in text for m in matches):
                return Press(str(hint["digits"]), f"profile hint: {matches[0]}")

        options = parse_options(text)
        if options:
            best = max(options, key=lambda o: o.score)
            if seen >= 2 or best.score <= 0:
                fallback = next((o for o in options if o.key == "0"), None)
                if fallback:
                    return Press("0", fallback.label)
                if seen >= 2:
                    return Say("Representative.")
            if best.score > 0:
                return Press(best.key, best.label)
        if "say" in text and ("describe" in text or "reason for your call" in text):
            return Say("Provider enrollment status.")
        if seen >= 2:
            return Press("0", "operator")
        return Wait()

    def _identifier_request(self, text: str) -> Action | None:
        asks = re.search(r"\b(enter|say|key in|provide)\b", text)
        if not asks:
            return None
        if "npi" in text or "national provider" in text:
            return Press(self.context.npi + "#", "NPI")
        if ("tax" in text or "tin" in text.split()) and self.context.tax_id:
            return Press(self.context.tax_id + "#", "tax ID")
        if "zip" in text or "date of birth" in text or "member id" in text:
            return Press("0", "operator (unsupported identifier)")
        return None
