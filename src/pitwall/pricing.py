"""Estimated USD cost of an LLM call from its token counts.

Prices are Gemini API paid-tier list prices per 1M tokens; output tokens include thinking
tokens, which Gemini bills as output. On the free tier the actual charge is $0: the estimate
shows what the same traffic would cost on a paid key. Override or add models with
MODEL_PRICES='{"model-name": [input_per_1m, output_per_1m]}'.
"""

from collections.abc import Mapping

from pydantic import BaseModel

# Checked 2026-12-19; confirm at https://ai.google.dev/gemini-api/docs/pricing.
# gemini-3.1-flash-lite: Google's launch post. gemini-3.5-flash-lite: third-party price
# listings (most agree on these figures, one lists lower), as the official page could not be
# read when this was written.
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
}


class Cost(BaseModel):
    input: float
    output: float
    total: float


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    prices: Mapping[str, tuple[float, float]] | None = None,
) -> Cost | None:
    """None when the model has no known price (better no number than a wrong one)."""
    table = {**DEFAULT_PRICES, **(prices or {})}
    if model not in table:
        return None
    input_per_m, output_per_m = table[model]
    cost_in = input_tokens * input_per_m / 1_000_000
    cost_out = output_tokens * output_per_m / 1_000_000
    return Cost(input=cost_in, output=cost_out, total=cost_in + cost_out)
