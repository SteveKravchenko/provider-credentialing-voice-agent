"""A payer's provider phone line, simulated.

It behaves like the real thing: a main menu, a provider sub-menu, NPI entry by
keypad, long holds with recorded messages, and a representative who answers from
the payer's (simulated) records. Time is virtual, so a 40-minute hold takes
milliseconds. Used for demos, offline installs and the test suite.
"""

from __future__ import annotations

import hashlib
import re
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from app.core.enums import CallResultStatus
from app.voice.context import CallContext, spell
from app.voice.events import LineEvent

REPS = ("Dana", "Marcus", "Keisha", "Luis", "Ellen", "Tom", "Priya", "Grace")


@dataclass(slots=True)
class Scenario:
    outcome: CallResultStatus = CallResultStatus.IN_REVIEW
    hold_minutes: int = 18
    rep_name: str = "Dana"
    reference_number: str = "REF-48213"
    asks_tax_id: bool = True
    asks_date_of_birth: bool = False
    rep_forgets_reference: bool = False
    menu_style: Literal["standard", "nested", "spoken"] = "standard"
    effective_date: date | None = None
    payer_provider_id: str | None = None
    missing_items: list[str] = field(default_factory=list)
    denial_reason: str = "the practice location is outside the plan's service area"
    answers: bool = True


def scenario_for(context: CallContext) -> Scenario:
    """Deterministic scenario per application, so demos are repeatable."""
    seed = context.application_ref or context.npi
    h = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    outcomes = [
        CallResultStatus.APPROVED,
        CallResultStatus.IN_REVIEW,
        CallResultStatus.PENDING_INFO,
        CallResultStatus.IN_REVIEW,
        CallResultStatus.APPROVED,
        CallResultStatus.DENIED,
        CallResultStatus.NOT_FOUND,
    ]
    outcome = outcomes[h % len(outcomes)]
    today = date.today()
    return Scenario(
        outcome=outcome,
        hold_minutes=4 + (h >> 8) % 40,
        rep_name=REPS[(h >> 16) % len(REPS)],
        reference_number=f"{(h >> 24) % 900000 + 100000}",
        asks_tax_id=bool((h >> 40) % 2) and context.tax_id is not None,
        asks_date_of_birth=(h >> 44) % 5 == 0,
        menu_style=("standard", "nested", "spoken")[(h >> 48) % 3],
        effective_date=(today.replace(day=1) + timedelta(days=32)).replace(day=1)
        if outcome == CallResultStatus.APPROVED
        else None,
        payer_provider_id=f"P{(h >> 52) % 9000000 + 1000000}"
        if outcome == CallResultStatus.APPROVED
        else None,
        missing_items=["a signed W-9", "the current malpractice face sheet"]
        if outcome == CallResultStatus.PENDING_INFO
        else [],
    )


class SimulatedPayerLine:
    """Implements ``CallChannel`` with a scripted payer phone system."""

    name = "simulated"

    def __init__(self, scenario: Scenario) -> None:
        self.s = scenario
        self.ctx: CallContext | None = None
        self.clock_ms = 0  # when the payer side has scheduled audio up to
        self.playback_ms = 0  # when the event the agent is hearing now happened
        self.queue: deque[LineEvent] = deque()
        self.state = "dialing"
        self.digits = ""
        self.npi_attempts = 0
        self.identified = False
        self.gave_status = False
        self.gave_reference = False
        self.asked_dob = False
        self.asked_tax = False
        self.ended = False
        self.listening_modes: list[str] = []
        self.received: list[tuple[str, str]] = []

    # --- CallChannel ---------------------------------------------------------------

    async def connect(self, context: CallContext) -> None:
        self.ctx = context
        self._tick(6_000)  # ringing
        if not self.s.answers:
            self._end("no answer")
            return
        self.state = "main_menu"
        self._main_menu()

    async def next_event(self) -> LineEvent:
        if not self.queue:
            if self.state in ("menu_wait", "submenu", "main_menu", "npi_entry"):
                self._tick(8_000)
                self._repeat_menu()
            else:
                self._end("line went silent")
        event = self.queue.popleft()
        self.playback_ms = max(self.playback_ms, int(event.data.get("at", self.playback_ms)))
        return event

    async def say(self, text: str) -> None:
        self.received.append(("say", text))
        self.clock_ms = max(self.clock_ms, self.playback_ms)
        self._tick(400 * max(len(text.split()), 1))
        if self.state in ("main_menu", "submenu", "menu_wait") and self.s.menu_style == "spoken":
            if "provider" in text.lower() or "enrollment" in text.lower():
                self._to_npi_entry()
            return
        if self.state in ("main_menu", "submenu") and "representative" in text.lower():
            self._start_hold()
            return
        if self.state == "rep":
            self._rep_reply(text)

    async def press(self, digits: str) -> None:
        self.received.append(("press", digits))
        self.clock_ms = max(self.clock_ms, self.playback_ms)
        self._tick(300 * len(digits))
        if self.state == "main_menu":
            if digits.startswith("2"):
                if self.s.menu_style == "nested":
                    self.state = "submenu"
                    self._emit(
                        "Provider services. For claims status, press 1. For eligibility and "
                        "benefits, press 2. For credentialing and enrollment, press 3. "
                        "To repeat these options, press 9."
                    )
                else:
                    self._to_npi_entry()
            elif digits.startswith("0"):
                self._start_hold()
            else:
                self._emit("That option is for members. Returning to the main menu.")
                self._main_menu()
        elif self.state == "submenu":
            if digits.startswith("3"):
                self._to_npi_entry()
            elif digits.startswith("0"):
                self._start_hold()
            else:
                self._emit("Sorry, that department cannot help with enrollment. Goodbye.")
                self._end("transferred to the wrong department")
        elif self.state == "npi_entry":
            entered = digits.rstrip("#")
            assert self.ctx is not None
            if entered == self.ctx.npi:
                self._emit("Thank you.")
                self._start_hold()
            else:
                self.npi_attempts += 1
                if self.npi_attempts >= 2:
                    self._emit("We were unable to verify that entry. Goodbye.")
                    self._end("NPI rejected")
                else:
                    self._emit(
                        "I'm sorry, that entry was not valid. Please enter the 10-digit NPI "
                        "followed by the pound key."
                    )

    async def hangup(self) -> None:
        self._end("agent hung up", emit=False)

    def now_ms(self) -> int:
        return self.playback_ms

    def set_listening_mode(self, mode: Literal["active", "hold"]) -> None:
        self.listening_modes.append(mode)

    # --- script ----------------------------------------------------------------------

    def _tick(self, ms: int) -> None:
        self.clock_ms += ms

    def _emit(self, text: str, kind: Literal["speech", "music"] = "speech") -> None:
        self._tick(65 * len(text))
        self.queue.append(LineEvent(kind, text, {"at": self.clock_ms}))

    def _end(self, reason: str, *, emit: bool = True) -> None:
        if self.ended:
            return
        self.ended = True
        self.state = "ended"
        if not emit:
            self.queue.clear()
        self.queue.append(LineEvent("ended", data={"reason": reason, "at": self.clock_ms}))

    def _main_menu(self) -> None:
        assert self.ctx is not None
        if self.s.menu_style == "spoken":
            self._emit(
                f"Thank you for calling {self.ctx.payer_name}. In a few words, tell me the "
                "reason for your call. You can say things like member benefits or "
                "provider services."
            )
            return
        self._emit(
            f"Thank you for calling {self.ctx.payer_name}. Para español, oprima el nueve. "
            "If you are a member, press 1. For provider services, press 2. "
            "For pharmacy questions, press 3."
        )

    def _repeat_menu(self) -> None:
        if self.state == "npi_entry":
            self._emit("Please enter the provider's 10-digit NPI followed by the pound key.")
        elif self.state == "submenu":
            self._emit(
                "For claims status, press 1. For eligibility and benefits, press 2. For "
                "credentialing and enrollment, press 3."
            )
        else:
            self._main_menu()

    def _to_npi_entry(self) -> None:
        self.state = "npi_entry"
        self._emit(
            "Provider enrollment. Please enter the provider's 10-digit NPI followed by "
            "the pound key."
        )

    def _start_hold(self) -> None:
        self.state = "hold"
        self._emit(
            "Please hold while we connect you to the next available representative. "
            "Your call is important to us."
        )
        for minute in range(self.s.hold_minutes):
            self._tick(60_000)
            self.queue.append(LineEvent("music", data={"at": self.clock_ms}))
            if minute % 5 == 4:
                self._emit(
                    "Thank you for your patience. All of our representatives are still assisting "
                    "other callers. You may also visit our provider portal."
                )
        self.state = "rep"
        assert self.ctx is not None
        self._emit(
            f"Thank you for calling {self.ctx.payer_name} provider enrollment, my name is "
            f"{self.s.rep_name}. Who am I speaking with?"
        )

    def _rep_reply(self, text: str) -> None:
        assert self.ctx is not None
        t = text.lower()
        flat = re.sub(r"[^0-9a-z]", "", t)
        if any(w in t for w in ("have a great day", "goodbye", "that's everything")) and (
            self.gave_status or "follow up another way" in t
        ):
            self._emit("You're welcome. Thank you for calling, have a great day.")
            self._end("call completed")
            return
        if "automated assistant" in t:
            self._emit("Okay. Can I have the provider's NPI?")
            return
        if "date of birth" in t or "personal information" in t:
            self._emit("Okay, I can verify with the NPI and tax ID instead.")
            self._lookup()
            return
        if self.ctx.npi in flat and not self.identified:
            if self.s.asks_tax_id and not self.asked_tax and self.ctx.tax_id:
                self.asked_tax = True
                self._emit("Thank you. And what is the group's tax ID?")
                return
            if self.s.asks_date_of_birth and not self.asked_dob:
                self.asked_dob = True
                self._emit("Can I also get the provider's date of birth?")
                return
            self._lookup()
            return
        if self.ctx.tax_id and self.ctx.tax_id in flat and not self.identified:
            if self.s.asks_date_of_birth and not self.asked_dob:
                self.asked_dob = True
                self._emit("Can I also get the provider's date of birth?")
                return
            self._lookup()
            return
        if "tax id" in t and "don't have" in t:
            self._lookup()
            return
        if "reference" in t:
            if self.s.rep_forgets_reference and not self.gave_reference:
                self.gave_reference = True
                self._emit("We don't give reference numbers for status checks, sorry.")
                return
            self.gave_reference = True
            self._emit(
                f"Sure, the reference number for this call is {spell(self.s.reference_number)}. "
                "Is there anything else I can help with?"
            )
            return
        if "effective" in t or "provider id" in t:
            self._emit(self._approved_details())
            return
        if "still needed" in t or "missing" in t:
            items = " and ".join(self.s.missing_items) or "nothing further"
            self._emit(f"We still need {items}. You can upload them on the provider portal.")
            return
        if "status" in t and self.identified:
            self._emit(self._status_statement())
            return
        if "status" in t:
            self._emit("Sure, I'll need the provider's NPI first.")
            return
        self._emit("I'm sorry, could you repeat that?")

    def _lookup(self) -> None:
        self.identified = True
        self._emit("One moment while I pull that up.")
        self._tick(45_000)
        self.queue.append(LineEvent("music", data={"at": self.clock_ms}))
        self._emit(f"Thanks for holding. {self._status_statement()}")
        self.gave_status = True

    def _status_statement(self) -> str:
        assert self.ctx is not None
        name = self.ctx.provider_last_name
        submitted = self.ctx.submitted_on or (date.today() - timedelta(days=45))
        match self.s.outcome:
            case CallResultStatus.APPROVED:
                details = self._approved_details()
                return f"I see the application for {name}. It has been approved. {details}"
            case CallResultStatus.IN_REVIEW:
                return (
                    f"I see the application for {name}, received {submitted:%B %d, %Y}. It is "
                    "still in review with our credentialing committee. Standard turnaround is "
                    "about 90 days."
                )
            case CallResultStatus.PENDING_INFO:
                items = " and ".join(self.s.missing_items)
                return (
                    f"I see the application for {name}. It is on hold pending information. "
                    f"We still need {items}."
                )
            case CallResultStatus.DENIED:
                return (
                    f"I see the application for {name}. It was denied last week because "
                    f"{self.s.denial_reason}. You can request a reconsideration in writing."
                )
            case _:
                return (
                    "I'm not finding an application under that NPI. It may not have been "
                    "received yet."
                )

    def _approved_details(self) -> str:
        if self.s.outcome != CallResultStatus.APPROVED:
            return "There's no effective date because the application isn't approved."
        eff = self.s.effective_date or date.today()
        return (
            f"The effective date is {eff:%B %d, %Y}, and the provider ID is "
            f"{spell(self.s.payer_provider_id or 'P1000000')}."
        )
