"""Passwords, access tokens, field encryption and login throttling."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import String
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings

_hasher = PasswordHasher()
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError, InvalidHashError:
        return False


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: str
    email: str

    @property
    def label(self) -> str:
        return self.email


def create_access_token(principal: Principal) -> tuple[str, datetime]:
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    payload = {
        "sub": str(principal.user_id),
        "tid": str(principal.tenant_id),
        "role": principal.role,
        "email": principal.email,
        "exp": expires,
        "iat": datetime.now(UTC),
        "iss": "credvoice",
    }
    token = jwt.encode(payload, settings.secret_key.get_secret_value(), JWT_ALGORITHM)
    return token, expires


def decode_access_token(token: str) -> Principal:
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.secret_key.get_secret_value(),
        algorithms=[JWT_ALGORITHM],
        issuer="credvoice",
        options={"require": ["exp", "sub", "tid"]},
    )
    return Principal(
        user_id=uuid.UUID(payload["sub"]),
        tenant_id=uuid.UUID(payload["tid"]),
        role=payload["role"],
        email=payload["email"],
    )


# --- field encryption -------------------------------------------------------


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def encrypt_value(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_value(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:  # pragma: no cover - indicates key rotation problems
        raise ValueError("Encrypted value cannot be decrypted with the current key") from exc


class EncryptedString(TypeDecorator[str]):
    """Stores a string encrypted with Fernet (AES + HMAC)."""

    impl = String(512)
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: object) -> str | None:
        return None if value is None else encrypt_value(value)

    def process_result_value(self, value: str | None, dialect: object) -> str | None:
        return None if value is None else decrypt_value(value)


def mask(value: str | None, visible: int = 4) -> str | None:
    if value is None:
        return None
    if len(value) <= visible:
        return "•" * len(value)
    return "•" * (len(value) - visible) + value[-visible:]


# --- login throttling ---------------------------------------------------------


class LoginThrottle:
    """In-process failure counter keyed by account and client address."""

    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = {}
        self._lock = Lock()

    def _window(self) -> float:
        return get_settings().login_lockout_minutes * 60

    def is_locked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._failures.get(key, []) if now - t < self._window()]
            self._failures[key] = hits
            return len(hits) >= get_settings().login_max_failures

    def fail(self, key: str) -> None:
        with self._lock:
            self._failures.setdefault(key, []).append(time.monotonic())

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._failures.clear()
            else:
                self._failures.pop(key, None)


login_throttle = LoginThrottle()
