from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect, WebSocketState
from twilio.request_validator import RequestValidator

from app.api.voice import relay
from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.models.call import Call
from app.models.tenant import Tenant
from app.voice import twilio
from app.voice.service import build_context
from app.voice.simulator import SimulatedPayerLine, scenario_for
from tests.factories import create_enrollment, create_payer, create_provider

BASE = "https://credvoice.example.com"
TWILIO_CALLS = "https://api.twilio.com/2010-04-01/Accounts/AC123/Calls.json"
TOKEN = "twilio-auth-token"


@pytest.fixture
def live(monkeypatch):
    settings = get_settings()
    for key, value in {
        "voice_channel": "twilio",
        "twilio_account_sid": "AC123",
        "twilio_auth_token": SecretStr(TOKEN),
        "twilio_from_number": "+15125550100",
        "public_base_url": BASE,
        "relay_silence_seconds": 0.5,
        "relay_merge_seconds": 0.005,
    }.items():
        monkeypatch.setattr(settings, key, value)
    return settings


class FakeRelaySocket:
    """Plays Twilio's side of ConversationRelay using the payer simulator."""

    application_state = WebSocketState.CONNECTED

    def __init__(self, line: SimulatedPayerLine) -> None:
        self.line = line
        self.setup_sent = False
        self.accepted = False
        self.close_code: int | None = None
        self.sent: list[dict[str, Any]] = []

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000) -> None:
        self.close_code = code

    async def receive_json(self) -> dict[str, Any]:
        if not self.setup_sent:
            self.setup_sent = True
            return {"type": "setup", "callSid": "CA0001", "from": "+15125550100"}
        for _ in range(50):  # give the agent a moment to answer before the line moves on
            if self.line.queue:
                break
            await asyncio.sleep(0.002)
        await asyncio.sleep(0.02)  # separate utterances arrive apart
        event = await self.line.next_event()
        if event.kind == "ended":
            raise WebSocketDisconnect(1000)
        if event.kind == "speech":
            return {"type": "prompt", "voicePrompt": event.text, "lang": "en-US", "last": True}
        return {"type": "info", "name": "music"}  # nothing is transcribed during hold music

    async def send_text(self, data: str) -> None:
        message = json.loads(data)
        self.sent.append(message)
        if message["type"] == "text":
            await self.line.say(message["token"])
        elif message["type"] == "sendDigits":
            await self.line.press(message["digits"])
        elif message["type"] == "end":
            await self.line.hangup()


def signature(path: str, params: dict[str, str]) -> str:
    return RequestValidator(TOKEN).compute_signature(BASE + path, params)


async def setup_due(client, admin, ref="APP-1001"):
    await client.patch("/api/organization", headers=admin, json={"tax_id": "12-3456789"})
    payer = await create_payer(client, admin, phone="(800) 555-0101")
    provider = await create_provider(client, admin, npi="1003000001")
    enrollment = await create_enrollment(
        client, admin, provider["id"], payer["id"], application_ref=ref
    )
    await client.patch(
        f"/api/enrollments/{enrollment['id']}",
        headers=admin,
        json={"next_follow_up_on": str(date.today())},
    )
    return enrollment


async def play_call(call_id) -> FakeRelaySocket:
    async with get_sessionmaker()() as session:
        call = await session.get_one(Call, call_id)
        context = build_context(call.enrollment, await session.get_one(Tenant, call.tenant_id))
    line = SimulatedPayerLine(scenario_for(context))
    await line.connect(context)
    socket = FakeRelaySocket(line)
    await relay(socket, call_id, twilio.relay_token(call_id))  # type: ignore[arg-type]
    return socket


def test_phone_numbers_and_twiml(live):
    assert twilio.e164("(800) 555-0101") == "+18005550101"
    assert twilio.e164("+44 20 7946 0958") == "+442079460958"
    assert twilio.e164("1-800-555-0101 ext 4") == "+18005550101"
    with pytest.raises(twilio.TwilioError):
        twilio.e164("555-0101")
    import uuid

    call_id = uuid.uuid4()
    xml = twilio.twiml(call_id)
    assert f'url="wss://credvoice.example.com/api/voice/relay/{call_id}?token=' in xml
    token = xml.split("token=")[1].split('"')[0]
    assert twilio.verify_relay_token(token, call_id)
    assert not twilio.verify_relay_token(token, uuid.uuid4())


def test_twilio_settings_are_required():
    with pytest.raises(ValueError, match="CREDVOICE_TWILIO_ACCOUNT_SID"):
        Settings(voice_channel="twilio")


async def test_live_followup_waits_for_call_then_resumes(client, admin, live):
    enrollment = await setup_due(client, admin)
    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(TWILIO_CALLS).mock(
            return_value=httpx.Response(201, json={"sid": "CA0001"})
        )
        response = await client.post("/api/workflows/enrollment_followup/runs", headers=admin)
    run_id = response.json()["id"]
    sent = parse_qs(route.calls.last.request.content.decode())
    assert sent["To"] == ["+18005550101"] and sent["From"] == ["+15125550100"]
    assert sent["StatusCallback"][0].startswith(f"{BASE}/api/voice/twilio/status/")
    assert "<ConversationRelay" in sent["Twiml"][0]

    run = (await client.get(f"/api/workflow-runs/{run_id}", headers=admin)).json()
    assert run["status"] == "waiting_for_calls"
    assert {s["node"]: s["status"] for s in run["steps"]}["place_calls"] == "waiting"
    [call] = (await client.get("/api/calls", headers=admin)).json()["items"]
    assert call["status"] == "queued" and call["channel"] == "twilio"

    socket = await play_call(call["id"])
    assert socket.accepted
    kinds = {m["type"] for m in socket.sent}
    assert {"text", "sendDigits", "end"} <= kinds

    detail = (await client.get(f"/api/calls/{call['id']}", headers=admin)).json()
    assert detail["status"] == "completed", detail
    assert detail["outcome_status"] == "approved"
    assert any(e["kind"] == "disclosure" for e in detail["events"])
    run = (await client.get(f"/api/workflow-runs/{run_id}", headers=admin)).json()
    assert run["status"] in {"completed", "awaiting_approval"}, run
    assert {s["node"]: s["status"] for s in run["steps"]}["place_calls"] == "done"
    if run["status"] == "completed":
        updated = (await client.get(f"/api/enrollments/{enrollment['id']}", headers=admin)).json()
        assert updated["status"] == "approved"


async def test_unanswered_call_retries_tomorrow(client, admin, live):
    enrollment = await setup_due(client, admin)
    with respx.mock as mock:
        mock.post(TWILIO_CALLS).mock(return_value=httpx.Response(201, json={"sid": "CA0002"}))
        run_id = (
            await client.post("/api/workflows/enrollment_followup/runs", headers=admin)
        ).json()["id"]
    [call] = (await client.get("/api/calls", headers=admin)).json()["items"]
    path = f"/api/voice/twilio/status/{call['id']}"
    params = {"CallSid": "CA0002", "CallStatus": "no-answer", "AccountSid": "AC123"}

    forged = await client.post(path, data=params, headers={"X-Twilio-Signature": "bad"})
    assert forged.status_code == 403
    response = await client.post(
        path, data=params, headers={"X-Twilio-Signature": signature(path, params)}
    )
    assert response.status_code == 204

    detail = (await client.get(f"/api/calls/{call['id']}", headers=admin)).json()
    assert detail["status"] == "no_answer" and detail["applied"] == "retry"
    updated = (await client.get(f"/api/enrollments/{enrollment['id']}", headers=admin)).json()
    assert updated["next_follow_up_on"] == str(date.today() + timedelta(days=1))
    run = (await client.get(f"/api/workflow-runs/{run_id}", headers=admin)).json()
    assert run["status"] == "completed" and run["summary"]["reached_rep"] == 0


async def test_refused_dial_and_bad_relay_token(client, admin, live):
    enrollment = await setup_due(client, admin)
    with respx.mock as mock:
        mock.post(TWILIO_CALLS).mock(
            return_value=httpx.Response(400, json={"message": "The number is unverified"})
        )
        response = await client.post(f"/api/enrollments/{enrollment['id']}/calls", headers=admin)
    call = response.json()
    assert call["status"] == "failed" and "unverified" in call["error"]
    assert call["applied"] == "retry"

    socket = FakeRelaySocket(None)  # type: ignore[arg-type]
    await relay(socket, call["id"], "not-a-token")  # type: ignore[arg-type]
    assert socket.close_code == 1008 and not socket.accepted
