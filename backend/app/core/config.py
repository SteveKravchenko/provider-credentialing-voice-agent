"""Application settings, read from environment variables prefixed with ``CREDVOICE_``."""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "dev-only-secret-change-me-0123456789abcdef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CREDVOICE_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    app_name: str = "CredVoice"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/credentialing"
    db_pool_size: int = 10

    secret_key: SecretStr = SecretStr(DEV_SECRET)
    # Fernet key (urlsafe base64, 32 bytes). Derived from secret_key outside production.
    encryption_key: SecretStr | None = None
    access_token_minutes: int = 12 * 60
    allow_signup: bool = True
    login_max_failures: int = 5
    login_lockout_minutes: int = 15

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    public_base_url: str = "http://localhost:8000"
    serve_frontend_dir: str | None = None

    # Language model: "rules" runs offline; "anthropic" uses Claude.
    llm_provider: Literal["rules", "anthropic"] = "rules"
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-opus-5-5"
    claude_dialogue_model: str = "claude-opus-5-5"
    # Phone replies must be quick, so the dialogue runs at low effort.
    claude_dialogue_effort: Literal["low", "medium", "high"] = "low"
    claude_extraction_effort: Literal["low", "medium", "high"] = "medium"

    # Voice
    voice_channel: Literal["simulated", "twilio"] = "simulated"
    twilio_account_sid: str | None = None
    twilio_auth_token: SecretStr | None = None
    twilio_from_number: str | None = None
    validate_twilio_signature: bool = True
    max_call_minutes: int = 90
    twilio_api_base: str = "https://api.twilio.com"
    relay_silence_seconds: float = 20.0
    relay_merge_seconds: float = 0.8

    # Verification sources
    # "fixtures" uses bundled registry data (demo, tests, offline installs)
    verification_mode: Literal["live", "fixtures"] = "live"
    nppes_base_url: str = "https://npiregistry.cms.hhs.gov/api/"
    oig_leie_csv_url: str = "https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv"

    # Background worker
    scheduler_enabled: bool = True
    monitor_cron_hour: int = 6
    followup_interval_minutes: int = 60

    @field_validator("anthropic_api_key", "encryption_key", "twilio_auth_token", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        # docker compose passes unset shell variables through as empty strings
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.env == "production":
            if self.secret_key.get_secret_value() == DEV_SECRET:
                raise ValueError("CREDVOICE_SECRET_KEY must be set in production")
            if len(self.secret_key.get_secret_value()) < 32:
                raise ValueError("CREDVOICE_SECRET_KEY must be at least 32 characters")
            if self.encryption_key is None:
                raise ValueError("CREDVOICE_ENCRYPTION_KEY must be set in production")
            if self.voice_channel == "twilio" and not self.validate_twilio_signature:
                raise ValueError("Twilio signature checks cannot be turned off in production")
        if self.voice_channel == "twilio":
            missing = [
                name
                for name in ("twilio_account_sid", "twilio_auth_token", "twilio_from_number")
                if not getattr(self, name)
            ]
            if missing:
                names = ", ".join(f"CREDVOICE_{m.upper()}" for m in missing)
                raise ValueError(f"The twilio voice channel needs {names}")
            if not self.public_base_url.startswith("https://") and self.env == "production":
                raise ValueError("CREDVOICE_PUBLIC_BASE_URL must be https for Twilio callbacks")
        return self

    @property
    def fernet_key(self) -> bytes:
        if self.encryption_key is not None:
            return self.encryption_key.get_secret_value().encode()
        digest = hashlib.sha256(
            b"credvoice-encryption:" + self.secret_key.get_secret_value().encode()
        ).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache
def get_settings() -> Settings:
    return Settings()
