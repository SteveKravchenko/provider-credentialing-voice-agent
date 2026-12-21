"""What the agent says to a live representative.

``RulesDialogue`` is a deterministic slot-filling script. ``LlmDialogue`` lets the
model phrase replies but keeps the same guard rails: disclosure first, no
identifiers that aren't on file, no personal data, polite exit.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.core.enums import CallResultStatus
from app.voice.context import CallContext, spell
from app.voice.events import Action, Hangup, Say, Wait
from app.voice.extraction import RulesExtractor

PERSONAL_DATA = (
    "date of birth",
    "birth date",
    "dob",
    "social security",
    "ssn",
    "home address",
    "driver",
    "mother's maiden",
)
GOODBYES = ("have a great day", "have a good day", "goodbye", "bye now", "take care", "bye.")
WAITING = (
    "i can verify",
    "let me check",
    "checking",
    "one moment",
    "let me",
    "pull that up",
    "bear with me",
    "just a second",
    "hold on",
    "looking that up",
    "give me a moment",
    "while i",
)


class Dialogue(Protocol):
    async def on_rep(self, text: str) -> Action: ...


def disclosure(context: CallContext) -> str:
    return (
        f"Hi, this is {context.caller_name}, an automated assistant calling on behalf of "
        f"{context.organization}. This call is being recorded. I'm calling to check the status "
        f"of a provider enrollment application for {context.provider_name}."
    )


class RulesDialogue:
    def __init__(self, context: CallContext) -> None:
        self.ctx = context
        self.rep_lines: list[str] = []
        self.introduced = False
        self.asked_status = False
        self.asked_reference = False
        self.asked_missing = False
        self.asked_effective = False
        self.closing = False
        self.confusions = 0
        self.extractor = RulesExtractor()

    async def on_rep(self, text: str) -> Action:
        self.rep_lines.append(text)
        t = text.lower()
        if any(g in t for g in GOODBYES) and (self.closing or "thank you for calling" in t):
            return Hangup("representative ended the call")
        if not self.introduced:
            self.introduced = True
            return Say(disclosure(self.ctx), disclosure=True)
        if (any(p in t for p in PERSONAL_DATA) and "?" in t) or re.search(r"\b(dob|ssn)\b", t):
            return Say(
                "I'm not able to share personal information on this call. Could you locate the "
                "application with the NPI and the group's tax ID instead?"
            )
        asking = "?" in t or re.search(r"\b(can i|may i|what is|what's|i need|i'll need)\b", t)
        if "npi" in t and asking:
            return Say(f"The NPI is {spell(self.ctx.npi)}.")
        if re.search(r"\b(tax id|tin|tax identification|ein)\b", t) and asking:
            if self.ctx.tax_id:
                return Say(f"The group's tax ID is {spell(self.ctx.tax_id)}.")
            return Say("I don't have the tax ID with me. Can you find it using the NPI?")
        if re.search(r"(application|tracking|case|confirmation) (number|id|#)", t) and "?" in t:
            if self.ctx.application_ref:
                return Say(f"The application number is {spell(self.ctx.application_ref)}.")
            return Say("I don't have an application number. The NPI should bring it up.")
        if re.search(r"(provider'?s?|practitioner'?s?) (full )?name|spell", t) and "?" in t:
            return Say(f"The provider is {self.ctx.provider_name}.")
        if "anything else" in t and self._have_everything():
            self.closing = True
            return Say("No, that's everything. Thank you for your help, have a great day.")

        outcome = self.extractor.extract(self.rep_lines)
        if outcome.status == CallResultStatus.UNKNOWN:
            if any(w in t for w in WAITING):
                return Wait()
            if not self.asked_status:
                self.asked_status = True
                return Say("Could you tell me the current status of that application?")
            self.confusions += 1
            if self.confusions >= 3:
                return self._close("I'm sorry for the trouble. We'll follow up another way.")
            return Say("Sorry, could you repeat the status of the application?")
        if (
            outcome.status == CallResultStatus.PENDING_INFO
            and not outcome.missing_items
            and not self.asked_missing
        ):
            self.asked_missing = True
            return Say("What information is still needed to complete the application?")
        if (
            outcome.status == CallResultStatus.APPROVED
            and not outcome.effective_date
            and not self.asked_effective
        ):
            self.asked_effective = True
            return Say("Great. What is the effective date, and was a provider ID assigned?")
        if not outcome.reference_number:
            if not self.asked_reference:
                self.asked_reference = True
                return Say("Thank you. Could I get a reference number for this call?")
            if any(w in t for w in WAITING):
                return Wait()
        if self.closing:
            return Hangup("conversation complete")
        return self._close("That's everything I needed. Thank you for your help, have a great day.")

    def _have_everything(self) -> bool:
        outcome = self.extractor.extract(self.rep_lines)
        return outcome.status != CallResultStatus.UNKNOWN and bool(outcome.reference_number)

    def _close(self, text: str) -> Say:
        self.closing = True
        return Say(text)


class AgentTurn(BaseModel):
    action: Literal["say", "wait", "end"]
    text: str = ""


LLM_SYSTEM = """You are {caller}, an automated assistant phoning {payer}'s provider enrollment
line for {org}. Goal: learn the status of {provider}'s enrollment application, a call
reference number, and (if approved) the effective date and provider ID, or (if pending)
what is missing. Rules:
- Your first sentence must say you are an automated assistant and that the call is recorded.
- Only share these identifiers: NPI {npi}, tax ID {tin}, application number {app}.
- Never share or invent dates of birth, Social Security numbers, addresses or other data.
- Never agree to changes, submissions or payments. Keep replies short and polite.
- When you have what you need, thank them and end the call.
Reply with action "say" and the words, "wait" if they are looking something up, or "end"."""


class LlmDialogue:
    def __init__(self, context: CallContext, model: Any) -> None:
        self.ctx = context
        self.model = model
        self.fallback = RulesDialogue(context)
        self.history: list[tuple[str, str]] = [
            (
                "system",
                LLM_SYSTEM.format(
                    caller=context.caller_name,
                    payer=context.payer_name,
                    org=context.organization,
                    provider=context.provider_name,
                    npi=context.npi,
                    tin=context.tax_id or "not available",
                    app=context.application_ref or "not available",
                ),
            )
        ]
        self.introduced = False

    async def on_rep(self, text: str) -> Action:
        rule_action = await self.fallback.on_rep(text)
        self.history.append(("human", text))
        try:
            turn: AgentTurn = await self.model.ainvoke(self.history)
        except Exception:
            return rule_action
        if turn.action == "wait":
            return Wait()
        if turn.action == "end":
            return Hangup("model ended the call")
        reply = turn.text.strip()
        if not self.introduced:
            self.introduced = True
            if "automated" not in reply.lower() or "record" not in reply.lower():
                reply = f"{disclosure(self.ctx)} {reply}".strip()
            self.history.append(("ai", reply))
            return Say(reply, disclosure=True)
        if not self._safe(reply):
            return rule_action
        self.history.append(("ai", reply))
        return Say(reply)

    def _safe(self, reply: str) -> bool:
        allowed = self.ctx.identifiers
        for run in re.findall(r"\d[\d\s-]{3,}\d", reply):
            digits = re.sub(r"\D", "", run)
            if not any(digits in value for value in allowed):
                return False
        lowered = reply.lower()
        return not any(p in lowered for p in ("social security", "ssn", "date of birth", "born on"))
