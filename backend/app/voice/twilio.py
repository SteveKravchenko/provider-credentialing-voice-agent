"""Real phone calls through Twilio ConversationRelay.

Twilio places the call, turns the payer's speech into text and reads our replies
aloud. The call engine talks to it over a WebSocket: ``prompt`` messages arrive
with what was said, and we answer with ``text``, ``sendDigits`` and ``end``.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlencode
from xml.sax.saxutils import quoteattr

import httpx
import jwt
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState
from twilio.request_validator import RequestValidator

from app.core.config import get_settings
from app.voice.context import CallContext
from app.voice.events import LineEvent

RELAY_AUDIENCE = "conversation-relay"
MAX_MERGED_PROMPTS = 4
FAILED_DIAL = {"busy", "failed", "no-answer", "canceled"}


class TwilioError(RuntimeError):
    pass


def e164(phone: str | None) -> str:
    """Normalise a North American or international number for dialling."""
    if not phone:
        raise TwilioError("The payer has no phone number")
    keep_plus = phone.strip().startswith("+")
    digits = re.sub(r"\D", "", phone.split(" ext")[0].split(" x")[0])
    if keep_plus:
        return f"+{digits}"
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    raise TwilioError(f"Cannot dial {phone!r}: use the international format, e.g. +1 800 555 0101")


def relay_token(call_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    claims = {
        "sub": str(call_id),
        "aud": RELAY_AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=30),  # checked when the relay connects
    }
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm="HS256")


def verify_relay_token(token: str, call_id: uuid.UUID) -> bool:
    try:
        claims = jwt.decode(
            token,
            get_settings().secret_key.get_secret_value(),
            algorithms=["HS256"],
            audience=RELAY_AUDIENCE,
        )
    except jwt.PyJWTError:
        return False
    return bool(claims.get("sub") == str(call_id))


def public_url(path: str) -> str:
    return get_settings().public_base_url.rstrip("/") + path


def twiml(call_id: uuid.UUID) -> str:
    ws = public_url(f"/api/voice/relay/{call_id}").replace("https://", "wss://", 1)
    ws = ws.replace("http://", "ws://", 1) + f"?token={relay_token(call_id)}"
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
        f'<ConversationRelay url={quoteattr(ws)} language="en-US" '
        'interruptible="speech" dtmfDetection="false" />'
        "</Connect></Response>"
    )


async def start_outbound(call_id: uuid.UUID, to_number: str | None) -> str:
    """Ask Twilio to place the call. Returns the call SID."""
    settings = get_settings()
    assert settings.twilio_account_sid and settings.twilio_auth_token
    form: list[tuple[str, str]] = [
        ("To", e164(to_number)),
        ("From", settings.twilio_from_number or ""),
        ("Twiml", twiml(call_id)),
        ("StatusCallback", public_url(f"/api/voice/twilio/status/{call_id}")),
        ("StatusCallbackMethod", "POST"),
        ("Timeout", "60"),
        ("TimeLimit", str(settings.max_call_minutes * 60)),
    ]
    form += [("StatusCallbackEvent", e) for e in ("initiated", "ringing", "answered", "completed")]
    url = f"{settings.twilio_api_base}/2010-04-01/Accounts/{settings.twilio_account_sid}/Calls.json"
    auth = (settings.twilio_account_sid, settings.twilio_auth_token.get_secret_value())
    async with httpx.AsyncClient(timeout=20.0) as client:
        for attempt in range(3):
            try:
                response = await client.post(
                    url,
                    content=urlencode(form),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    auth=auth,
                )
            except httpx.TransportError as exc:
                if attempt == 2:
                    raise TwilioError(f"Twilio unreachable: {exc}") from exc
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            if response.status_code >= 500 and attempt < 2:
                await asyncio.sleep(0.5 * 2**attempt)
                continue
            if response.status_code >= 400:
                detail = response.json().get("message", response.text) if response.content else ""
                raise TwilioError(f"Twilio refused the call ({response.status_code}): {detail}")
            return str(response.json()["sid"])
    raise TwilioError("Twilio did not accept the call")


def valid_signature(path: str, params: dict[str, str], signature: str | None) -> bool:
    settings = get_settings()
    if not settings.validate_twilio_signature:
        return True
    if not signature or settings.twilio_auth_token is None:
        return False
    validator = RequestValidator(settings.twilio_auth_token.get_secret_value())
    return bool(validator.validate(public_url(path), params, signature))


class RelayChannel:
    """A live call: the CallChannel the engine drives, backed by ConversationRelay."""

    name = "twilio"

    def __init__(
        self,
        websocket: WebSocket,
        *,
        silence_seconds: float | None = None,
        merge_seconds: float | None = None,
    ) -> None:
        self.ws = websocket
        self.silence = silence_seconds or get_settings().relay_silence_seconds
        self.merge = get_settings().relay_merge_seconds if merge_seconds is None else merge_seconds
        self.started = time.monotonic()
        self.mode: Literal["active", "hold"] = "active"
        self.closed = False
        self.call_sid: str | None = None

    async def setup(self, wait_seconds: float = 15.0) -> dict[str, Any]:
        message: dict[str, Any] = await asyncio.wait_for(self.ws.receive_json(), wait_seconds)
        if message.get("type") != "setup":
            raise TwilioError(f"Expected a setup message, got {message.get('type')!r}")
        self.call_sid = message.get("callSid")
        return message

    async def connect(self, context: CallContext) -> None:
        self.started = time.monotonic()

    async def _receive(self, wait_seconds: float) -> dict[str, Any] | None:
        try:
            message: dict[str, Any] = await asyncio.wait_for(self.ws.receive_json(), wait_seconds)
        except TimeoutError:
            return None
        return message

    async def next_event(self) -> LineEvent:
        if self.closed:
            return LineEvent("ended", data={"reason": "the line disconnected"})
        try:
            while True:
                message = await self._receive(self.silence)
                if message is None:
                    return LineEvent("silence", "(no speech)")
                kind = message.get("type")
                if kind == "error":
                    self.closed = True
                    return LineEvent(
                        "ended", data={"reason": f"voice relay error: {message.get('description')}"}
                    )
                if kind != "prompt":
                    continue  # dtmf echoes, interrupts and info messages
                text = str(message.get("voicePrompt", "")).strip()
                # long phone-menu prompts can arrive in pieces: join what follows closely
                for _ in range(MAX_MERGED_PROMPTS):
                    if not text:
                        break
                    more = await self._receive(self.merge)
                    if more is None or more.get("type") != "prompt":
                        break
                    text = f"{text} {str(more.get('voicePrompt', '')).strip()}".strip()
                if text:
                    return LineEvent("speech", text)
        except WebSocketDisconnect, RuntimeError:
            self.closed = True
            return LineEvent("ended", data={"reason": "the other side hung up"})

    async def _send(self, message: dict[str, Any]) -> None:
        if self.closed or self.ws.application_state != WebSocketState.CONNECTED:
            return
        try:
            await self.ws.send_text(json.dumps(message))
        except WebSocketDisconnect, RuntimeError:
            self.closed = True

    async def say(self, text: str) -> None:
        await self._send({"type": "text", "token": text, "last": True})

    async def press(self, digits: str) -> None:
        await self._send({"type": "sendDigits", "digits": digits})

    async def hangup(self) -> None:
        await self._send({"type": "end", "handoffData": json.dumps({"reason": "agent finished"})})
        self.closed = True

    def now_ms(self) -> int:
        return int((time.monotonic() - self.started) * 1000)

    def set_listening_mode(self, mode: Literal["active", "hold"]) -> None:
        # ConversationRelay keeps transcribing; the mode only tunes the transcript.
        self.mode = mode
