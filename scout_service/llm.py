"""
OpenAI strict structured outputs, with bounded retries and token accounting.

The same pattern as `backend/agents/llm_client.py`, written separately so this
service has no backend imports. The response model is the output contract: the
API guarantees the reply parses into it, so callers never hand-parse JSON.
"""
from __future__ import annotations

import asyncio
import logging
import random
from dataclasses import dataclass
from typing import TypeVar

from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)
from pydantic import BaseModel

from config import LLM_MAX_RETRIES, LLM_TIMEOUT_SECONDS, OPENAI_API_KEY

log = logging.getLogger("scout.llm")

T = TypeVar("T", bound=BaseModel)

_RETRYABLE = (APITimeoutError, APIConnectionError, RateLimitError, InternalServerError)


class LLMError(Exception):
    """Every attempt failed, or the model refused or truncated."""


@dataclass
class Usage:
    """Tokens spent on one request, returned to the caller for its own budget."""
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def as_dict(self) -> dict[str, int]:
        return {"prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens}


_client: AsyncOpenAI | None = None


def get_client() -> AsyncOpenAI:
    """The one client. Tests replace this function to stay offline."""
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=OPENAI_API_KEY)
    return _client


async def structured(
    *,
    model: str,
    response_model: type[T],
    messages: list[dict],
    max_tokens: int,
    usage: Usage,
    caller: str,
    temperature: float = 0.2,
) -> T:
    last: Exception | None = None
    for attempt in range(LLM_MAX_RETRIES + 1):
        try:
            completion = await get_client().chat.completions.parse(
                model=model,
                messages=messages,
                response_format=response_model,
                temperature=temperature,
                max_completion_tokens=max_tokens,
                timeout=LLM_TIMEOUT_SECONDS,
            )
        except _RETRYABLE as exc:
            last = exc
            if attempt < LLM_MAX_RETRIES:
                delay = random.uniform(0, min(0.5 * 2 ** attempt, 8.0))
                log.warning("⟳ %s retry %d after %s — sleeping %.1fs",
                            caller, attempt + 1, type(exc).__name__, delay)
                await asyncio.sleep(delay)
            continue
        except Exception as exc:  # truncation, content filter, bad request
            raise LLMError(f"{caller}: {exc}") from exc

        if completion.usage:
            usage.prompt_tokens += completion.usage.prompt_tokens
            usage.completion_tokens += completion.usage.completion_tokens

        message = completion.choices[0].message
        if message.refusal:
            raise LLMError(f"{caller}: model refused: {message.refusal}")
        if message.parsed is None:
            raise LLMError(f"{caller}: model returned no parsed content")
        return message.parsed

    raise LLMError(f"{caller}: gave up after {LLM_MAX_RETRIES + 1} attempts: {last}")
