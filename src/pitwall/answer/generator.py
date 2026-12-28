"""LLM call behind a small protocol, so the answering logic is testable without the API."""

import logging
import time
from collections.abc import Callable
from threading import Lock
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel

from pitwall.answer.models import LLMAnswer, Usage

if TYPE_CHECKING:
    from google import genai

logger = logging.getLogger("pitwall")

# Per attempt. A normal answer takes 3-10 seconds; without a limit, a request that Gemini never
# answers would hang forever.
TIMEOUT_MS = 30_000


def is_quota_error(exc: Exception) -> bool:
    """Gemini rate limit or quota exhaustion (HTTP 429 RESOURCE_EXHAUSTED), after retries."""
    return "RESOURCE_EXHAUSTED" in str(exc) or getattr(exc, "code", None) == 429


def is_overload(exc: Exception) -> bool:
    """The model can't answer right now: "high demand", an internal error or no reply in time."""
    return getattr(exc, "code", None) in (500, 503, 504) or "Timeout" in type(exc).__name__


def is_outside_failure(exc: Exception) -> bool:
    """Nothing wrong with the question or this code: the model or the network wasn't there, so
    the same request may well succeed later."""
    network = any(c.__name__ == "TransportError" for c in type(exc).__mro__)  # httpx's, or httpx2's
    return network or is_quota_error(exc) or is_overload(exc)


class Generation(BaseModel):
    answer: LLMAnswer
    usage: Usage


class Generator(Protocol):
    model: str
    thinking: str  # how long it thinks first: another level can give another answer

    def generate(self, system: str, prompt: str) -> Generation: ...


class GeminiJSON:
    """Gemini call that returns a validated Pydantic object, with retries on overload."""

    def __init__(
        self,
        api_key: str,
        model: str,
        thinking: str = "",
        max_output_tokens: int = 4096,
        attempts: int = 4,
    ) -> None:
        self.model = model
        self._api_key, self._attempts = api_key, attempts
        self._thinking = thinking
        self._max_output_tokens = max_output_tokens
        self._client: genai.Client | None = None
        self._one_at_a_time = Lock()

    def _connect(self) -> "genai.Client":
        """Made for the first call: importing it takes time that a visitor would wait for when a
        sleeping host starts the app. One for all: a second one would close its connections as
        soon as Python drops it, also in the middle of a call."""
        with self._one_at_a_time:
            if self._client is None:
                self._client = self._make_client()
        return self._client

    def _make_client(self) -> "genai.Client":
        from google import genai
        from google.genai import types

        # Retry rate limits and "high demand" overloads, which free-tier models hit often.
        retry = types.HttpRetryOptions(
            attempts=self._attempts,
            initial_delay=1.0,
            max_delay=8.0,
            http_status_codes=[429, 500, 503, 504],
        )
        options = types.HttpOptions(retry_options=retry, timeout=TIMEOUT_MS)
        return genai.Client(api_key=self._api_key, http_options=options)

    def __call__[M: BaseModel](self, system: str, prompt: str, schema: type[M]) -> tuple[M, Usage]:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=schema,
            # Includes thinking tokens: too low a cap truncates the JSON mid-string.
            max_output_tokens=self._max_output_tokens,
        )
        if self._thinking:
            level = types.ThinkingLevel(self._thinking.upper())
            config.thinking_config = types.ThinkingConfig(thinking_level=level)
        response = self._connect().models.generate_content(
            model=self.model, contents=prompt, config=config
        )
        parsed = response.parsed
        if not isinstance(parsed, schema):
            parsed = schema.model_validate_json(response.text or "")
        meta = response.usage_metadata
        usage = Usage(
            model=self.model,
            input_tokens=(meta.prompt_token_count or 0) if meta else 0,
            output_tokens=((meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0))
            if meta
            else 0,
        )
        return parsed, usage


class GeminiGenerator:
    def __init__(
        self,
        api_key: str,
        model: str,
        thinking: str = "",
        max_output_tokens: int = 4096,
        attempts: int = 4,
    ) -> None:
        self.model, self.thinking = model, thinking
        self._call = GeminiJSON(api_key, model, thinking, max_output_tokens, attempts)

    def generate(self, system: str, prompt: str) -> Generation:
        answer, usage = self._call(system, prompt, LLMAnswer)
        return Generation(answer=answer, usage=usage)


class FallbackGenerator:
    """Answers with the first model, or with the second while the first is out of quota or
    overloaded. Free quotas are per model, so the second still has its own. The answer's `usage`
    names the model that wrote it."""

    QUOTA_REST = 600.0  # seconds before trying the first model again
    OVERLOAD_REST = 60.0

    def __init__(
        self, first: Generator, second: Generator, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.model, self.thinking = first.model, first.thinking
        self._first, self._second, self._clock = first, second, clock
        self._first_rests_until = float("-inf")

    def generate(self, system: str, prompt: str) -> Generation:
        if self._clock() >= self._first_rests_until:
            try:
                return self._first.generate(system, prompt)
            except Exception as exc:
                if is_quota_error(exc):
                    rest = self.QUOTA_REST
                elif is_overload(exc):
                    rest = self.OVERLOAD_REST
                else:
                    raise
                self._first_rests_until = self._clock() + rest
                logger.warning(
                    "%s unavailable (%s), using %s",
                    self._first.model,
                    "quota" if rest == self.QUOTA_REST else "overload",
                    self._second.model,
                )
        return self._second.generate(system, prompt)
