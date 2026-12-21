"""Events exchanged between a phone line (channel) and the call engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.voice.context import CallContext

LineKind = Literal["speech", "music", "silence", "ended"]


@dataclass(slots=True)
class LineEvent:
    kind: LineKind
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Say:
    text: str
    disclosure: bool = False


@dataclass(slots=True)
class Press:
    digits: str
    label: str = ""


@dataclass(slots=True)
class Hangup:
    reason: str


@dataclass(slots=True)
class Wait:
    pass


Action = Say | Press | Hangup | Wait


class CallChannel(Protocol):
    """A phone line. Implementations: the payer simulator and Twilio media streams."""

    name: str

    async def connect(self, context: CallContext) -> None: ...

    async def next_event(self) -> LineEvent: ...

    async def say(self, text: str) -> None: ...

    async def press(self, digits: str) -> None: ...

    async def hangup(self) -> None: ...

    def now_ms(self) -> int: ...

    def set_listening_mode(self, mode: Literal["active", "hold"]) -> None:
        """While on hold, channels may stop paying for model time."""
        ...
