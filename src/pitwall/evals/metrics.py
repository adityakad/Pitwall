"""Metric definitions. Kept small and pure so they are easy to test and to explain."""

import re
from statistics import median
from typing import Literal

from pydantic import BaseModel

from pitwall.answer.models import Citation
from pitwall.evals.completeness import needs_check
from pitwall.evals.records import EvalRecord, RetrievedRef
from pitwall.ingest.models import Chunk
from pitwall.pricing import estimate_cost


def article_matches(article_id: str, expected: list[str]) -> bool:
    """'B1.7.4' matches an expected 'B1.7.4', or a parent like 'B1.7' (any clause under it).

    An expected 'B8.2.7@2027' is the 2027 rule of that number alone: the FIA gives a number to
    another rule from one season to the next. Without a season, any version will do."""
    number, _, season = article_id.partition("@")
    return any(
        (number == wanted or number.startswith(wanted + ".")) and year in ("", season)
        for wanted, _, year in (e.partition("@") for e in expected)
    )


def rule_of(ref: RetrievedRef | Citation | Chunk) -> str:
    """The article a result or a citation stands for, with the season its text came in if that isn't
    the first there is. A text that has ended is given its season too: 'B2.5.2@2026'."""
    season = re.search(r"@\d{4}", ref.chunk_id)
    if season:
        return ref.article_id + season[0]
    return f"{ref.article_id}@{ref.applies_from}" if ref.applies_from else ref.article_id


def first_hit_rank(retrieved: list[str], expected: list[str], k: int = 5) -> int | None:
    for rank, article_id in enumerate(retrieved[:k], start=1):
        if article_matches(article_id, expected):
            return rank
    return None


class SetupMetrics(BaseModel):
    setup: str
    n_in_scope: int
    n_out_of_scope: int
    hit_at_5: float | None
    mrr_at_5: float | None
    citation_accuracy: float | None = None
    answer_rate: float | None = None
    faithfulness: float | None = None
    n_judged: int = 0
    completeness: float | None = None
    n_unchecked: int = 0  # answers with facts to state whose check didn't happen
    refusal_accuracy: float | None = None
    false_changes: int | None = None
    p50_latency_ms: float | None = None
    avg_input_tokens: float | None = None
    avg_output_tokens: float | None = None
    avg_cost_usd: float | None = None  # answer call only, at paid-tier prices
    n_errors: int = 0


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _cost(record: EvalRecord) -> float:
    """Answer-call cost; 0 for a refusal made before any LLM call. Recomputed from tokens so
    records saved before costs were logged are priced the same way."""
    if record.usage is None:
        return 0.0
    u = record.usage
    cost = estimate_cost(u.model, u.input_tokens, u.output_tokens)
    return cost.total if cost else 0.0


Group = Literal["rulebook", "everyday", "next_season", "other_sections"]
GROUPS: dict[Group, str] = {
    "rulebook": "rulebook's words",
    "everyday": "everyday words",
    "next_season": "naming a season",
    "other_sections": "general, financial and operational",
}


def group_of(record: EvalRecord) -> Group:
    """Questions worded the way the rulebook writes, the way people ask them ('e' ids), that name
    a season ('n' ids: 2027, or the one before), or about the sections that came in after the
    sporting and technical ones ('r' ids, and the first 'o' ones, which had to be refused before
    that)."""
    if record.id[0] == "o" and record.in_scope:
        return "other_sections"
    groups = {"e": "everyday", "n": "next_season", "r": "other_sections"}
    return groups.get(record.id[0], "rulebook")


def compute_metrics(setup: str, records: list[EvalRecord]) -> SetupMetrics:
    ok = [r for r in records if r.error is None]
    ins = [r for r in ok if r.in_scope]
    outs = [r for r in ok if not r.in_scope]
    generated = [r for r in ok if r.refused is not None]
    gen_in = [r for r in ins if r.refused is not None]
    gen_out = [r for r in outs if r.refused is not None]
    judged = [r for r in gen_in if r.judge is not None]
    to_check = [r for r in gen_in if needs_check(r)]
    checked = [r for r in to_check if r.left_out is not None]
    with_usage = [r for r in generated if r.usage is not None]
    return SetupMetrics(
        setup=setup,
        n_in_scope=len(ins),
        n_out_of_scope=len(outs),
        hit_at_5=_mean([float(r.hit_rank is not None) for r in ins]),
        mrr_at_5=_mean([1.0 / r.hit_rank if r.hit_rank else 0.0 for r in ins]),
        citation_accuracy=_mean([float(r.citation_correct) for r in gen_in]),
        answer_rate=_mean([float(not r.refused) for r in gen_in]),
        faithfulness=_mean([float(r.judge.verdict == "supported") for r in judged]),
        n_judged=len(judged),
        completeness=_mean([float(not r.left_out) for r in checked]),
        n_unchecked=len(to_check) - len(checked),
        refusal_accuracy=_mean([float(bool(r.refused)) for r in gen_out]),
        false_changes=sum(bool(r.false_changes) for r in generated) if generated else None,
        p50_latency_ms=median([r.latency_ms for r in generated]) if generated else None,
        avg_input_tokens=_mean([r.usage.input_tokens for r in with_usage]),
        avg_output_tokens=_mean([r.usage.output_tokens for r in with_usage]),
        avg_cost_usd=_mean([_cost(r) for r in generated]) if with_usage else None,
        n_errors=len(records) - len(ok),
    )
