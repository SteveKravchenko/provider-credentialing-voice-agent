"""Claude access through the official Anthropic SDK.

``rules`` mode runs without any model (demo, tests, offline installs). ``anthropic``
mode uses Claude with structured outputs, so every answer is validated against a
Pydantic schema before the rest of the system sees it.
"""

from __future__ import annotations

from typing import Any, Literal

import anthropic
from pydantic import BaseModel

from app.core.config import get_settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"
Turn = tuple[Literal["system", "human", "ai"], str]


class ClaudeRefusalError(RuntimeError):
    """Claude (and its fallback) declined the request."""


_client: anthropic.AsyncAnthropic | None = None


def client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        key = get_settings().anthropic_api_key
        # With no key configured the SDK resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
        _client = anthropic.AsyncAnthropic(
            api_key=key.get_secret_value() if key else None, timeout=30.0, max_retries=2
        )
    return _client


class ClaudeStructured:
    """Async callable that returns an instance of ``schema`` for a conversation."""

    def __init__(
        self, schema: type[BaseModel], *, model: str, effort: str, max_tokens: int = 4000
    ) -> None:
        self.schema = schema
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens

    async def ainvoke(self, turns: list[Turn]) -> Any:
        system = "\n\n".join(text for role, text in turns if role == "system")
        messages: list[dict[str, str]] = [
            {"role": "user" if role == "human" else "assistant", "content": text}
            for role, text in turns
            if role != "system"
        ]
        response = await client().beta.messages.parse(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=messages,  # type: ignore[arg-type]
            output_format=self.schema,
            output_config={"effort": self.effort},  # type: ignore[arg-type]
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise ClaudeRefusalError(str(getattr(response, "stop_details", "")))
        if response.parsed_output is None:
            raise ValueError(f"Claude returned no structured output ({response.stop_reason})")
        return response.parsed_output


def structured(schema: type[BaseModel], purpose: Literal["dialogue", "extraction"]) -> Any | None:
    settings = get_settings()
    if settings.llm_provider != "anthropic":
        return None
    if purpose == "dialogue":
        return ClaudeStructured(
            schema,
            model=settings.claude_dialogue_model,
            effort=settings.claude_dialogue_effort,
            max_tokens=2000,
        )
    return ClaudeStructured(
        schema, model=settings.claude_model, effort=settings.claude_extraction_effort
    )
