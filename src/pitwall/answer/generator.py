"""LLM call behind a small protocol, so the answering logic is testable without the API."""

from typing import Protocol

from pydantic import BaseModel

from pitwall.answer.models import LLMAnswer, Usage


class Generation(BaseModel):
    answer: LLMAnswer
    usage: Usage


class Generator(Protocol):
    model: str

    def generate(self, system: str, prompt: str) -> Generation: ...


class GeminiGenerator:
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
        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(retry_options=retry)
        )
        self._thinking_budget = thinking_budget
        self._max_output_tokens = max_output_tokens

    def generate(self, system: str, prompt: str) -> Generation:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=LLMAnswer,
            # Includes thinking tokens: too low a cap truncates the JSON mid-string.
            max_output_tokens=self._max_output_tokens,
        )
        if self._thinking_budget is not None:
            config.thinking_config = types.ThinkingConfig(thinking_budget=self._thinking_budget)
        response = self._client.models.generate_content(
            model=self.model, contents=prompt, config=config
        )
        parsed = response.parsed
        if not isinstance(parsed, LLMAnswer):
            parsed = LLMAnswer.model_validate_json(response.text or "")
        meta = response.usage_metadata
        usage = Usage(
            model=self.model,
            input_tokens=(meta.prompt_token_count or 0) if meta else 0,
            output_tokens=((meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0))
            if meta
            else 0,
        )
        return Generation(answer=parsed, usage=usage)
