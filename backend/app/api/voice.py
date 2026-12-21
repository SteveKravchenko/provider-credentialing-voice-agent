"""Twilio webhooks and the ConversationRelay WebSocket for live calls."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, Response, WebSocket, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runner import runner
from app.core.db import get_sessionmaker
from app.core.enums import CallPhase, CallStatus
from app.core.logging import log
from app.models.call import Call
from app.models.tenant import Tenant
from app.services.audit import Actor
from app.services.reviews import triage_call
from app.voice import twilio
from app.voice.service import audit_call, build_context, converse

router = APIRouter(prefix="/api/voice", tags=["voice"])
LIVE = (CallStatus.QUEUED, CallStatus.IN_PROGRESS)
VOICE = Actor.system("voice")


async def _close_out(session: AsyncSession, call: Call, tenant: Tenant) -> uuid.UUID | None:
    await triage_call(session, call, tenant, run_id=call.workflow_run_id)
    await audit_call(session, call, VOICE, "call.completed")
    await session.commit()
    return call.workflow_run_id


async def _resume(run_id: uuid.UUID | None) -> None:
    if run_id:
        try:
            await runner.resume_after_calls(run_id)
        except Exception as exc:
            log.error("workflow.resume_failed", run_id=str(run_id), error=str(exc))


@router.websocket("/relay/{call_id}")
async def relay(websocket: WebSocket, call_id: uuid.UUID, token: str = Query("")) -> None:
    if not twilio.verify_relay_token(token, call_id):
        await websocket.close(code=1008)
        return
    async with get_sessionmaker()() as session:
        call = await session.get(Call, call_id)
        if call is None or call.status not in LIVE:
            await websocket.close(code=1008)
            return
        context = build_context(call.enrollment, await session.get_one(Tenant, call.tenant_id))
        call.status = CallStatus.IN_PROGRESS
        call.phase = CallPhase.IVR
        call.started_at = datetime.now(UTC)
        await session.commit()

    await websocket.accept()
    line = twilio.RelayChannel(websocket)
    try:
        await line.setup()
    except Exception as exc:
        log.warning("relay.setup_failed", call_id=str(call_id), error=str(exc))

    # no database transaction is held while the call is in progress
    async with get_sessionmaker()() as session:
        call = await session.get_one(Call, call_id)
        tenant = await session.get_one(Tenant, call.tenant_id)
        call.external_id = call.external_id or line.call_sid
        await converse(session, call, line, context)
        run_id = await _close_out(session, call, tenant)
    if not line.closed:
        await websocket.close()
    await _resume(run_id)


@router.post("/twilio/status/{call_id}", status_code=status.HTTP_204_NO_CONTENT)
async def call_status(call_id: uuid.UUID, request: Request) -> Response:
    """Twilio call progress. Finishes calls that never reached the voice relay."""
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    if not twilio.valid_signature(
        request.url.path, params, request.headers.get("X-Twilio-Signature")
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid Twilio signature")
    twilio_status = params.get("CallStatus", "")
    run_id = None
    async with get_sessionmaker()() as session:
        call = await session.get(Call, call_id)
        if call is None:
            return Response(status_code=status.HTTP_204_NO_CONTENT)
        if params.get("CallSid") and call.external_id and params["CallSid"] != call.external_id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Call SID does not match")
        never_connected = call.status == CallStatus.QUEUED
        if never_connected and twilio_status in twilio.FAILED_DIAL | {"completed"}:
            call.status = (
                CallStatus.NO_ANSWER if twilio_status == "no-answer" else CallStatus.FAILED
            )
            call.phase = CallPhase.ENDED
            call.ended_at = datetime.now(UTC)
            call.end_reason = (
                "the voice relay never connected"
                if twilio_status == "completed"
                else f"payer line {twilio_status.replace('-', ' ')}"
            )
            call.error = params.get("ErrorMessage") or None
            tenant = await session.get_one(Tenant, call.tenant_id)
            run_id = await _close_out(session, call, tenant)
        elif twilio_status == "completed" and params.get("CallDuration"):
            call.duration_seconds = max(call.duration_seconds or 0, int(params["CallDuration"]))
            await session.commit()
    await _resume(run_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
