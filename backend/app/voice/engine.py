"""Drives one phone call over any channel and records everything that happened."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.enums import CallPhase, CallStatus, Speaker
from app.voice.context import CallContext
from app.voice.dialogue import Dialogue
from app.voice.events import CallChannel, Hangup, Press, Say, Wait
from app.voice.hold import HoldDetector
from app.voice.ivr import IvrNavigator

MAX_EVENTS = 2000


@dataclass(slots=True)
class TranscriptEvent:
    t_ms: int
    speaker: Speaker
    kind: str  # speech | dtmf | music | phase | disclosure | note
    text: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class EngineResult:
    status: CallStatus
    events: list[TranscriptEvent]
    duration_ms: int
    hold_ms: int
    reached_human: bool
    end_reason: str

    @property
    def rep_lines(self) -> list[str]:
        return [e.text for e in self.events if e.speaker == Speaker.REP and e.kind == "speech"]


class CallEngine:
    def __init__(
        self,
        channel: CallChannel,
        context: CallContext,
        dialogue: Dialogue,
        *,
        max_minutes: int = 90,
    ) -> None:
        self.channel = channel
        self.context = context
        self.dialogue = dialogue
        self.navigator = IvrNavigator(context)
        self.detector = HoldDetector()
        self.max_ms = max_minutes * 60_000
        self.events: list[TranscriptEvent] = []
        self.phase = CallPhase.DIALING
        self.hold_started: int | None = None
        self.hold_ms = 0
        self.reached_human = False

    def _log(self, speaker: Speaker, kind: str, text: str, **data: Any) -> None:
        self.events.append(TranscriptEvent(self.channel.now_ms(), speaker, kind, text, data))

    def _enter(self, phase: CallPhase) -> None:
        if phase == self.phase:
            return
        now = self.channel.now_ms()
        if self.phase == CallPhase.ON_HOLD and self.hold_started is not None:
            self.hold_ms += now - self.hold_started
            self.hold_started = None
        if phase == CallPhase.ON_HOLD:
            self.hold_started = now
            self.channel.set_listening_mode("hold")
        else:
            self.channel.set_listening_mode("active")
        self._log(Speaker.SYSTEM, "phase", phase.value)
        self.phase = phase

    async def run(self) -> EngineResult:
        end_reason = "line closed"
        await self.channel.connect(self.context)
        self._enter(CallPhase.IVR)
        for _ in range(MAX_EVENTS):
            if self.channel.now_ms() > self.max_ms:
                end_reason = "maximum call length reached"
                await self.channel.hangup()
                break
            event = await self.channel.next_event()
            if event.kind == "ended":
                end_reason = str(event.data.get("reason", "the other side hung up"))
                break
            heard = self.detector.classify(event)
            in_conversation = self.phase == CallPhase.WITH_REP

            if heard == "hold" and not (
                in_conversation and event.kind == "speech" and "?" in event.text
            ):
                self._enter(CallPhase.ON_HOLD)
                self._log(
                    Speaker.HOLD,
                    "music" if event.kind != "speech" else "speech",
                    event.text or "(hold music)",
                )
                continue
            if heard == "ivr" and not in_conversation:
                self._enter(CallPhase.IVR)
                self._log(Speaker.IVR, "speech", event.text)
                action = self.navigator.respond(event.text)
            elif (
                heard == "human"
                or in_conversation
                or (heard == "unknown" and self.phase == CallPhase.ON_HOLD and self.reached_human)
            ):
                if not self.reached_human:
                    self.reached_human = True
                self._enter(CallPhase.WITH_REP)
                self._log(Speaker.REP, "speech", event.text)
                action = await self.dialogue.on_rep(event.text)
            elif self.phase == CallPhase.ON_HOLD:
                self._log(Speaker.HOLD, "speech", event.text)
                continue
            else:
                self._log(Speaker.IVR, "speech", event.text)
                action = self.navigator.respond(event.text)

            if isinstance(action, Say):
                self._log(
                    Speaker.AGENT, "disclosure" if action.disclosure else "speech", action.text
                )
                await self.channel.say(action.text)
            elif isinstance(action, Press):
                shown = action.digits if action.label not in ("NPI", "tax ID") else action.label
                self._log(
                    Speaker.AGENT,
                    "dtmf",
                    f"Pressed {shown}",
                    digits=action.digits,
                    label=action.label,
                )
                await self.channel.press(action.digits)
            elif isinstance(action, Hangup):
                end_reason = action.reason
                self._log(Speaker.SYSTEM, "note", f"Agent ended the call: {action.reason}")
                await self.channel.hangup()
                break
            elif isinstance(action, Wait):
                continue
        else:
            end_reason = "event limit reached"
            await self.channel.hangup()

        self._enter(CallPhase.ENDED)
        duration = self.channel.now_ms()
        if not self.reached_human:
            status = CallStatus.NO_ANSWER if "no answer" in end_reason else CallStatus.FAILED
        else:
            status = CallStatus.COMPLETED
        return EngineResult(
            status=status,
            events=self.events,
            duration_ms=duration,
            hold_ms=self.hold_ms,
            reached_human=self.reached_human,
            end_reason=end_reason,
        )
