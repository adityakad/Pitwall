"""Metric definitions. Kept small and pure so they are easy to test and to explain."""

from statistics import median

from pydantic import BaseModel

from pitwall.evals.records import EvalRecord


def article_matches(article_id: str, expected: list[str]) -> bool:
    """'B1.7.4' matches an expected 'B1.7.4', or a parent like 'B1.7' (any clause under it)."""
    return any(article_id == e or article_id.startswith(e + ".") for e in expected)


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
    refusal_accuracy: float | None = None
    p50_latency_ms: float | None = None
    avg_input_tokens: float | None = None
    avg_output_tokens: float | None = None
    n_errors: int = 0


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def compute_metrics(setup: str, records: list[EvalRecord]) -> SetupMetrics:
    ok = [r for r in records if r.error is None]
    ins = [r for r in ok if r.in_scope]
    outs = [r for r in ok if not r.in_scope]
    generated = [r for r in ok if r.refused is not None]
    gen_in = [r for r in ins if r.refused is not None]
    gen_out = [r for r in outs if r.refused is not None]
    judged = [r for r in gen_in if r.judge is not None]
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
        refusal_accuracy=_mean([float(bool(r.refused)) for r in gen_out]),
        p50_latency_ms=median([r.latency_ms for r in generated]) if generated else None,
        avg_input_tokens=_mean([r.usage.input_tokens for r in with_usage]),
        avg_output_tokens=_mean([r.usage.output_tokens for r in with_usage]),
        n_errors=len(records) - len(ok),
    )
