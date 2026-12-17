"""Run questions through a retrieval setup (and optionally the answerer and judge)."""

import time
from collections.abc import Callable
from pathlib import Path

from pitwall.answer.service import Answerer
from pitwall.evals.dataset import EvalQuestion
from pitwall.evals.judge import Judge
from pitwall.evals.metrics import article_matches, first_hit_rank
from pitwall.evals.records import EvalRecord, RetrievedRef
from pitwall.retrieval.base import Retriever


class Throttle:
    """Space LLM calls to stay under a requests-per-minute limit (free tiers are tight)."""

    def __init__(self, rpm: float | None, clock=time.monotonic, sleep=time.sleep) -> None:
        self.interval = 60.0 / rpm if rpm else 0.0
        self._clock, self._sleep = clock, sleep
        self._last: float | None = None

    def wait(self) -> None:
        if self._last is not None and self.interval:
            remaining = self.interval - (self._clock() - self._last)
            if remaining > 0:
                self._sleep(remaining)
        self._last = self._clock()


def load_cached(path: Path) -> dict[str, EvalRecord]:
    """Completed records by question id; errored ones are dropped so they re-run."""
    if not path.exists():
        return {}
    records = [EvalRecord.model_validate_json(line) for line in path.open() if line.strip()]
    return {r.id: r for r in records if r.error is None}


def _cache_valid(
    rec: EvalRecord, q: EvalQuestion, generate: bool, judge: Judge | None, model: str | None
) -> bool:
    if rec.question != q.question or rec.expected_article_ids != q.expected_article_ids:
        return False
    if generate and (rec.refused is None or rec.model != model):
        return False
    needs_judge = generate and judge is not None and q.in_scope and rec.refused is False
    return not (needs_judge and (rec.judge is None or rec.judge_model != judge.model))


def run_setup(
    retriever: Retriever,
    questions: list[EvalQuestion],
    out_path: Path,
    answerer: Answerer | None = None,
    judge: Judge | None = None,
    throttle: Throttle | None = None,
    k: int = 6,
    progress: Callable[[str], None] = lambda _: None,
) -> list[EvalRecord]:
    """Evaluate every question; reuse valid cached records from `out_path` and rewrite it."""
    throttle = throttle or Throttle(None)
    cached = load_cached(out_path)
    model = answerer.generator.model if answerer else None
    records: list[EvalRecord] = []
    out_path.parent.mkdir(parents=True, exist_ok=True)

    current = {q.id for q in questions}
    others = [r for qid, r in cached.items() if qid not in current]  # e.g. kept during a CI run

    def flush() -> None:
        rows = sorted([*others, *records], key=lambda r: r.id)
        out_path.write_text("".join(r.model_dump_json() + "\n" for r in rows))

    for n, q in enumerate(questions, start=1):
        rec = cached.get(q.id)
        if rec and _cache_valid(rec, q, answerer is not None, judge, model):
            records.append(rec)
            continue
        rec = EvalRecord(
            id=q.id,
            setup=retriever.name,
            question=q.question,
            in_scope=q.in_scope,
            expected_article_ids=q.expected_article_ids,
        )
        try:
            start = time.perf_counter()
            hits = retriever.search(q.question, k=max(k, 5))
            retrieval_ms = (time.perf_counter() - start) * 1000
            rec.retrieved = [
                RetrievedRef(
                    chunk_id=h.chunk.chunk_id, article_id=h.chunk.article_id, score=h.score
                )
                for h in hits
            ]
            rec.hit_rank = first_hit_rank(
                [h.chunk.article_id for h in hits], q.expected_article_ids
            )
            if answerer is not None:
                throttle.wait()
                start = time.perf_counter()
                resp = answerer.answer(q.question, hits)
                rec.latency_ms = retrieval_ms + (time.perf_counter() - start) * 1000
                rec.model = model
                rec.refused, rec.refusal_reason = resp.refused, resp.refusal_reason
                rec.answer, rec.usage = resp.answer, resp.usage
                rec.citations, rec.cited_article_ids = resp.citations, resp.cited_article_ids
                rec.citation_correct = not resp.refused and any(
                    article_matches(a, q.expected_article_ids) for a in resp.cited_article_ids
                )
                if judge is not None and q.in_scope and not resp.refused:
                    texts = {h.chunk.chunk_id: h.chunk.text for h in hits}
                    passages = list(dict.fromkeys(texts[c.chunk_id] for c in resp.citations))
                    throttle.wait()
                    rec.judge, _ = judge.judge(q.question, resp.answer, passages)
                    rec.judge_model = judge.model
        except Exception as exc:  # keep going; the record is retried on the next run
            rec.error = f"{type(exc).__name__}: {exc}"[:500]
        records.append(rec)
        flush()
        status = "ERR" if rec.error else ("hit" if rec.hit_rank else "miss")
        progress(f"[{retriever.name}] {n}/{len(questions)} {q.id} {status}")
    flush()
    return records
