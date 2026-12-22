"""LLM call behind a small protocol, so the answering logic is testable without the API."""

from typing import Protocol

from pydantic import BaseModel

from pitwall.answer.models import LLMAnswer, Usage

# Per attempt. A normal answer takes 1-3 seconds; without a limit, a request that Gemini never
# answers would hang forever.
TIMEOUT_MS = 45_000


def is_quota_error(exc: Exception) -> bool:
    """Gemini rate limit or quota exhaustion (HTTP 429 RESOURCE_EXHAUSTED), after retries."""
    return "RESOURCE_EXHAUSTED" in str(exc) or getattr(exc, "code", None) == 429


class Generation(BaseModel):
    answer: LLMAnswer
    usage: Usage


class Generator(Protocol):
    model: str

    def generate(self, system: str, prompt: str) -> Generation: ...


class GeminiJSON:
    """Gemini call that returns a validated Pydantic object, with retries on overload."""

    def __init__(
        self,
        api_key: str,
        model: str,
        thinking_budget: int | None = None,
        max_output_tokens: int = 4096,
    ) -> None:
        from google import genai
        from google.genai import types

        self.model = model
        # Retry rate limits and "high demand" overloads, which free-tier models hit often.
        retry = types.HttpRetryOptions(
            attempts=4, initial_delay=1.0, max_delay=8.0, http_status_codes=[429, 500, 503]
        )
        options = types.HttpOptions(retry_options=retry, timeout=TIMEOUT_MS)
        self._client = genai.Client(api_key=api_key, http_options=options)
        self._thinking_budget = thinking_budget
        self._max_output_tokens = max_output_tokens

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
        if self._thinking_budget is not None:
            config.thinking_config = types.ThinkingConfig(thinking_budget=self._thinking_budget)
        response = self._client.models.generate_content(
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
        thinking_budget: int | None = None,
        max_output_tokens: int = 4096,
    ) -> None:
        self.model = model
        self._call = GeminiJSON(api_key, model, thinking_budget, max_output_tokens)

    def generate(self, system: str, prompt: str) -> Generation:
        answer, usage = self._call(system, prompt, LLMAnswer)
        return Generation(answer=answer, usage=usage)
