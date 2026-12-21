"""Classifies what the agent hears: phone menu, hold, or a live person."""

from __future__ import annotations

import re
from typing import Literal

from app.voice.events import LineEvent

Heard = Literal["ivr", "hold", "human", "unknown"]

HOLD_PHRASES = (
    "your call is important",
    "please continue to hold",
    "please stay on the line",
    "all of our representatives",
    "all representatives are",
    "next available representative",
    "next available agent",
    "estimated wait time",
    "thank you for your patience",
    "thank you for holding",
    "calls are answered in the order",
    "you may also visit our provider portal",
)
IVR_PATTERNS = (
    r"\bpress\b",
    r"\benter\b.*\b(npi|tax|digit|number)\b",
    r"\bsay or enter\b",
    r"\bmain menu\b",
    r"\bto repeat (these|this)\b",
    r"\bfor .+, (say|press)\b",
    r"\breason for your call\b",
    r"\bin a few words\b",
)
HUMAN_PATTERNS = (
    r"\bmy name is\b",
    r"\bthis is [a-z]+\b(?!.*\bpress\b)",
    r"\bhow (can|may) i (help|assist)\b",
    r"\bwho am i speaking\b",
    r"\bwhat can i do for you\b",
    r"\bcan i (have|get)\b",
    r"\bcould you\b",
    r"\bone moment\b",
    r"\blet me\b",
    r"\bi (see|show|have|am not|'m not)\b",
    r"\bare you there\b",
)


STRONG_HUMAN = (
    r"\bmy name is\b",
    r"\bi (see|show|have)\b",
    r"\blet me\b",
    r"\bhow (can|may) i (help|assist)\b",
    r"\bwho am i speaking\b",
)


class HoldDetector:
    def __init__(self) -> None:
        self._recent: list[str] = []

    def classify(self, event: LineEvent) -> Heard:
        if event.kind in ("music", "silence"):
            return "hold"
        text = event.text.lower().strip()
        if not text:
            return "unknown"
        repeated = text in self._recent
        self._recent = [*self._recent[-5:], text]
        hold = any(p in text for p in HOLD_PHRASES)
        ivr = any(re.search(p, text) for p in IVR_PATTERNS)
        human = any(re.search(p, text) for p in HUMAN_PATTERNS)
        if ivr:
            return "ivr"
        if human and hold:
            return "human" if any(re.search(p, text) for p in STRONG_HUMAN) else "hold"
        if hold or repeated:
            return "hold"  # recordings repeat; people rarely do word for word
        if human or "?" in text:
            return "human"
        return "unknown"
