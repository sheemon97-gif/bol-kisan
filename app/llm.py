"""Thin wrapper over the Anthropic SDK."""

from __future__ import annotations

from functools import lru_cache
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from app.config import KeyNotSet, env

SONNET = env("BOLKISAN_SONNET_MODEL", "claude-sonnet-5-5")
HAIKU = env("BOLKISAN_HAIKU_MODEL", "claude-haiku-5-5")

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """Refusal, missing output or API failure. Callers escalate."""


def client() -> anthropic.Anthropic:
    key = env("ANTHROPIC_API_KEY")
    if key is None:
        raise KeyNotSet("ANTHROPIC_API_KEY")
    return _client(key)


@lru_cache
def _client(key: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=key, max_retries=3, timeout=60.0)


def parse(model: str, system: str, content, schema: type[T], max_tokens: int = 8000) -> T:
    """One structured-output call validated against a Pydantic model."""
    try:
        resp = client().messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=schema,
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise LLMError(f"api error: {e}") from e
    if resp.stop_reason == "refusal":
        raise LLMError("refusal")
    if resp.parsed_output is None:
        raise LLMError(f"no parsed output (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def create_with_fallback(**kwargs):
    """Sonnet call with the server-side refusal fallback enabled."""
    try:
        return client().beta.messages.create(
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            **kwargs,
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise LLMError(f"api error: {e}") from e
