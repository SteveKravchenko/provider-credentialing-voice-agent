"""Places status calls for enrollments and stores what happened."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app import llm
from app.core.config import get_settings
from app.core.enums import CallPhase, CallStatus, Speaker
from app.models.call import Call, CallEvent
from app.models.enrollment import Enrollment
from app.models.tenant import Tenant
from app.services import audit
from app.services.audit import Actor
from app.voice import twilio
from app.voice.context import CallContext
from app.voice.dialogue import AgentTurn, Dialogue, LlmDialogue, RulesDialogue
from app.voice.engine import CallEngine, EngineResult
from app.voice.events import CallChannel
from app.voice.extraction import CallOutcome, ExtractedFields, LlmExtractor, RulesExtractor
from app.voice.simulator import Scenario, SimulatedPayerLine, scenario_for


def build_context(enrollment: Enrollment, tenant: Tenant) -> CallContext:
    provider = enrollment.provider
    payer = enrollment.payer
    return CallContext(
        organization=tenant.name,
        caller_name=str(tenant.setting("caller_name")),
        provider_first_name=provider.first_name,
        provider_last_name=provider.last_name,
        provider_degree=provider.degree,
        npi=provider.npi,
        payer_name=payer.name,
        tax_id=tenant.tax_id,
        application_ref=enrollment.application_ref,
        submitted_on=enrollment.submitted_on,
        callback_phone=tenant.callback_phone,
        ivr_hints=list((payer.ivr_profile or {}).get("menu", [])),
    )


def make_dialogue(context: CallContext) -> Dialogue:
    model = llm.structured(AgentTurn, "dialogue")
    return RulesDialogue(context) if model is None else LlmDialogue(context, model)


async def extract(rep_lines: list[str]) -> CallOutcome:
    model = llm.structured(ExtractedFields, "extraction")
    if model is None:
        return RulesExtractor().extract(rep_lines)
    return await LlmExtractor(model).extract(rep_lines)


def store_result(
    session: AsyncSession, call: Call, result: EngineResult, outcome: CallOutcome
) -> None:
    started = call.started_at or datetime.now(UTC)
    call.status = result.status
    call.phase = CallPhase.ENDED
    call.ended_at = started + timedelta(milliseconds=result.duration_ms)
    call.duration_seconds = result.duration_ms // 1000
    call.hold_seconds = result.hold_ms // 1000
    call.end_reason = result.end_reason[:200]
    for seq, event in enumerate(result.events):
        session.add(
            CallEvent(
                tenant_id=call.tenant_id,
                call_id=call.id,
                seq=seq,
                t_ms=event.t_ms,
                speaker=event.speaker,
                kind=event.kind,
                text=event.text,
                data=event.data,
            )
        )
    if result.reached_human:
        call.outcome = outcome.model_dump(mode="json")
        call.outcome_status = outcome.status
        call.confidence = outcome.confidence


async def converse(
    session: AsyncSession, call: Call, line: CallChannel, context: CallContext
) -> None:
    """Drive the call on ``line`` and store the transcript and outcome on ``call``."""
    try:
        engine = CallEngine(
            line, context, make_dialogue(context), max_minutes=get_settings().max_call_minutes
        )
        result = await engine.run()
        outcome = await extract(result.rep_lines)
        store_result(session, call, result, outcome)
    except Exception as exc:
        call.status = CallStatus.FAILED
        call.phase = CallPhase.ENDED
        call.error = f"{type(exc).__name__}: {exc}"[:2000]
        call.ended_at = datetime.now(UTC)


async def audit_call(session: AsyncSession, call: Call, actor: Actor, action: str) -> None:
    await audit.record(
        session,
        tenant_id=call.tenant_id,
        actor=actor,
        action=action,
        entity_type="call",
        entity_id=call.id,
        data={
            "enrollment_id": str(call.enrollment_id),
            "status": call.status,
            "result": call.outcome_status,
            "confidence": call.confidence,
            "hold_seconds": call.hold_seconds,
            "error": call.error,
        },
    )


async def run_call(
    session: AsyncSession,
    enrollment: Enrollment,
    tenant: Tenant,
    actor: Actor,
    *,
    channel: CallChannel | None = None,
    scenario: Scenario | None = None,
    workflow_run_id: Any = None,
) -> Call:
    """Run a complete call (simulated channel, or any channel that runs inline)."""
    context = build_context(enrollment, tenant)
    line = channel or SimulatedPayerLine(scenario or scenario_for(context))
    call = Call(
        tenant_id=tenant.id,
        enrollment_id=enrollment.id,
        workflow_run_id=workflow_run_id,
        channel=line.name,
        status=CallStatus.IN_PROGRESS,
        to_number=enrollment.payer.phone,
        started_at=datetime.now(UTC),
        requested_by=actor.label,
    )
    session.add(call)
    await session.flush()
    await converse(session, call, line, context)
    await audit_call(session, call, actor, "call.completed")
    await session.flush()
    return call


async def dial(
    session: AsyncSession,
    enrollment: Enrollment,
    tenant: Tenant,
    actor: Actor,
    *,
    workflow_run_id: Any = None,
) -> Call:
    """Start a status call on the configured channel.

    The simulated line finishes inline. On Twilio the call is returned queued;
    the voice relay finishes it and resumes any workflow waiting on it.
    """
    if get_settings().voice_channel != "twilio":
        return await run_call(session, enrollment, tenant, actor, workflow_run_id=workflow_run_id)
    call = Call(
        tenant_id=tenant.id,
        enrollment_id=enrollment.id,
        workflow_run_id=workflow_run_id,
        channel="twilio",
        status=CallStatus.QUEUED,
        phase=CallPhase.DIALING,
        to_number=enrollment.payer.phone,
        requested_by=actor.label,
    )
    session.add(call)
    await session.flush()
    try:
        call.external_id = await twilio.start_outbound(call.id, enrollment.payer.phone)
        action = "call.dialed"
    except Exception as exc:
        call.status = CallStatus.FAILED
        call.phase = CallPhase.ENDED
        call.error = str(exc)[:2000]
        call.end_reason = "could not place the call"
        call.ended_at = datetime.now(UTC)
        action = "call.completed"
    await audit_call(session, call, actor, action)
    await session.flush()
    return call


def transcript_text(call: Call) -> str:
    names = {Speaker.AGENT: "Agent", Speaker.REP: "Representative", Speaker.IVR: "Phone menu"}
    return "\n".join(
        f"{names.get(e.speaker, e.speaker)}: {e.text}"  # type: ignore[call-overload]
        for e in call.events
        if e.kind in ("speech", "disclosure", "dtmf")
    )
