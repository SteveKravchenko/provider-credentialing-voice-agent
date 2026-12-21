from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.core.enums import CallResultStatus as R
from app.voice.context import CallContext
from app.voice.dialogue import AgentTurn, LlmDialogue, RulesDialogue
from app.voice.engine import CallEngine
from app.voice.events import LineEvent, Say
from app.voice.extraction import ExtractedFields, LlmExtractor, RulesExtractor
from app.voice.hold import HoldDetector
from app.voice.ivr import IvrNavigator, parse_options
from app.voice.simulator import Scenario, SimulatedPayerLine, scenario_for

CTX = CallContext(
    organization="Acme Billing",
    caller_name="CredVoice assistant",
    provider_first_name="Maria",
    provider_last_name="Lopez",
    provider_degree="MD",
    npi="1003000001",
    payer_name="Lone Star Health",
    tax_id="123456789",
    application_ref="APP-1001",
    submitted_on=date(2026, 10, 1),
)


async def run(scenario: Scenario, ctx: CallContext = CTX):
    line = SimulatedPayerLine(scenario)
    engine = CallEngine(line, ctx, RulesDialogue(ctx))
    result = await engine.run()
    outcome = RulesExtractor().extract(result.rep_lines)
    return line, result, outcome


@pytest.mark.parametrize("style", ["standard", "nested", "spoken"])
async def test_reaches_rep_through_each_menu_style(style):
    line, result, outcome = await run(Scenario(menu_style=style, hold_minutes=25))
    assert result.status == "completed"
    assert result.reached_human
    assert outcome.status == R.IN_REVIEW
    assert outcome.reference_number == "REF48213"
    assert outcome.rep_name == "Dana"
    assert 25 * 60 <= result.hold_ms / 1000 < 30 * 60
    assert ("press", "1003000001#") in line.received
    # the agent stops paying for model time while on hold
    assert "hold" in line.listening_modes


async def test_disclosure_is_first_thing_said_to_a_person():
    _, result, _ = await run(Scenario())
    first_agent_speech = next(e for e in result.events if e.speaker == "agent" and e.kind != "dtmf")
    assert first_agent_speech.kind == "disclosure"
    assert "automated assistant" in first_agent_speech.text
    assert "recorded" in first_agent_speech.text


async def test_approved_outcome_with_effective_date_and_provider_id():
    _, _, outcome = await run(
        Scenario(
            outcome=R.APPROVED,
            effective_date=date(2027, 2, 1),
            payer_provider_id="P7654321",
            reference_number="884120",
        )
    )
    assert outcome.status == R.APPROVED
    assert outcome.effective_date == date(2027, 2, 1)
    assert outcome.payer_provider_id == "P7654321"
    assert outcome.reference_number == "884120"
    assert outcome.confidence >= 0.9


async def test_pending_information_lists_missing_items():
    _, _, outcome = await run(
        Scenario(outcome=R.PENDING_INFO, missing_items=["a signed W-9", "the current CV"])
    )
    assert outcome.status == R.PENDING_INFO
    assert outcome.missing_items == ["signed w-9", "current cv"]


@pytest.mark.parametrize("status", [R.DENIED, R.NOT_FOUND])
async def test_adverse_outcomes(status):
    _, _, outcome = await run(Scenario(outcome=status))
    assert outcome.status == status


async def test_agent_refuses_to_share_date_of_birth():
    line, _, outcome = await run(Scenario(asks_date_of_birth=True))
    said = " ".join(t for kind, t in line.received if kind == "say").lower()
    assert "not able to share personal information" in said
    assert outcome.status == R.IN_REVIEW


async def test_missing_reference_lowers_confidence():
    _, _, outcome = await run(Scenario(rep_forgets_reference=True))
    assert outcome.reference_number is None
    assert outcome.confidence < 0.95


async def test_no_answer():
    _, result, outcome = await run(Scenario(answers=False))
    assert result.status == "no_answer"
    assert not result.reached_human
    assert outcome.status == R.UNKNOWN


async def test_wrong_npi_is_rejected_by_the_payer_line():
    line = SimulatedPayerLine(Scenario())
    await line.connect(replace(CTX, npi="1306000005"))
    line.queue.clear()
    line.state = "npi_entry"
    await line.press("1003000001#")
    assert not line.ended
    await line.press("1003000001#")
    assert line.ended


def test_scenarios_are_deterministic_per_application():
    a = scenario_for(CTX)
    assert scenario_for(CTX) == a
    other = {scenario_for(replace(CTX, application_ref=f"APP-{i}")).outcome for i in range(40)}
    assert other == set(R) - {R.UNKNOWN}


def test_menu_parsing_prefers_enrollment_and_avoids_members():
    options = parse_options(
        "If you are a member, press 1. For provider services, press 2. Press 3 for pharmacy."
    )
    best = max(options, key=lambda o: o.score)
    assert best.key == "2"
    nav = IvrNavigator(CTX)
    assert (
        nav.respond("For claims, press 1. For credentialing and enrollment, press 3.").digits == "3"
    )  # type: ignore[union-attr]
    assert nav.respond("Please enter the provider's NPI followed by pound").digits == "1003000001#"  # type: ignore[union-attr]


def test_hold_detector():
    d = HoldDetector()
    assert d.classify(LineEvent("music")) == "hold"
    assert d.classify(LineEvent("speech", "Your call is important to us.")) == "hold"
    assert d.classify(LineEvent("speech", "For claims press 1.")) == "ivr"
    assert d.classify(LineEvent("speech", "Thanks for holding, my name is Dana.")) == "human"
    assert (
        d.classify(LineEvent("speech", "Thank you for holding. Your call is important to us. "))
        == "hold"
    )


def test_rules_extractor_handles_negation_and_spelled_numbers():
    out = RulesExtractor().extract(
        ["It has not been approved yet, it is under review.", "Your reference number is 4 4 1 2 9."]
    )
    assert out.status == R.IN_REVIEW
    assert out.reference_number == "44129"


class FakeModel:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def ainvoke(self, turns):
        self.calls.append(turns)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


async def test_llm_extractor_validates_against_transcript():
    lines = ["It is still under review.", "Your reference number is 77120."]
    model = FakeModel(ExtractedFields(status=R.IN_REVIEW, reference_number="99999", confidence=0.9))
    out = await LlmExtractor(model).extract(lines)
    assert out.reference_number == "77120"  # invented number discarded
    assert out.method == "model+rules"
    assert out.confidence >= 0.9

    disagree = await LlmExtractor(
        FakeModel(ExtractedFields(status=R.APPROVED, confidence=0.99))
    ).extract(lines)
    assert disagree.confidence <= 0.5

    failed = await LlmExtractor(FakeModel(RuntimeError("down"))).extract(lines)
    assert failed.method == "rules" and failed.confidence <= 0.7


async def test_llm_dialogue_guard_rails():
    model = FakeModel(AgentTurn(action="say", text="Hello, checking on an application."))
    dialogue = LlmDialogue(CTX, model)
    first = await dialogue.on_rep("Provider enrollment, this is Dana. Who am I speaking with?")
    assert isinstance(first, Say) and "automated assistant" in first.text  # disclosure forced
    model.result = AgentTurn(action="say", text="The provider SSN is 987-65-4321.")
    second = await dialogue.on_rep("Can I have the NPI?")
    assert isinstance(second, Say) and "1 0 0 3" in second.text  # unsafe reply replaced
    model.result = AgentTurn(action="say", text="The NPI is 1 0 0 3 0 0 0 0 0 1.")
    third = await dialogue.on_rep("Can you repeat the NPI?")
    assert isinstance(third, Say) and third.text == "The NPI is 1 0 0 3 0 0 0 0 0 1."
