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
    def __init__(self, api_key: str, model: str, thinking_budget: int | None = None) -> None:
        from google import genai

        self.model = model
        self._client = genai.Client(api_key=api_key)
        self._thinking_budget = thinking_budget

    def generate(self, system: str, prompt: str) -> Generation:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=LLMAnswer,
            max_output_tokens=1024,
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
