"""Run questions through a retrieval setup (and optionally the answerer and judge)."""

import re
import time
from collections.abc import Callable
from pathlib import Path

from pitwall.answer.service import Answerer
from pitwall.evals.dataset import EvalQuestion
from pitwall.evals.judge import JUDGE_VERSION, Judge
from pitwall.evals.metrics import article_matches, first_hit_rank
from pitwall.evals.records import EvalRecord, RetrievedRef
from pitwall.retrieval.base import Retriever


class QuotaExhaustedError(RuntimeError):
    """A daily quota is used up: further calls today will fail, so stop and keep progress."""

    def __init__(self, message: str, records: list) -> None:
        super().__init__(message)
        self.records = records


def is_daily_quota_error(exc: Exception) -> bool:
    text = str(exc)
    return "RESOURCE_EXHAUSTED" in text and "PerDay" in text


def quota_summary(exc: Exception) -> str:
    """Name the exhausted quota and model, which the long 429 body buries."""
    text = str(exc)
    quota = re.search(r"quotaId'?\"?:\s*'?\"?([\w-]+)", text)
    model = re.search(r"'model'?\"?:\s*'?\"?([\w.-]+)", text)
    parts = [f"quota {quota.group(1)}" if quota else "quota unknown"]
    if model:
        parts.append(f"model {model.group(1)}")
    return "daily quota exhausted: " + ", ".join(parts)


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


def _answer_reusable(rec: EvalRecord, q: EvalQuestion, generate: bool, model: str | None) -> bool:
    """Same question (and same answer model, if generating): retrieval and answer still hold.
    Label changes (expected ids) don't invalidate anything: scores are recomputed."""
    if rec.question != q.question:
        return False
    return not generate or (rec.refused is not None and rec.model == model)


def _judge_stale(rec: EvalRecord, q: EvalQuestion, judge: Judge | None) -> bool:
    if judge is None or not q.in_scope or rec.refused is not False:
        return False
    return rec.judge is None or rec.judge_model != judge.model or rec.judge_version != JUDGE_VERSION


def _score(rec: EvalRecord, q: EvalQuestion) -> EvalRecord:
    """(Re)compute the label-dependent fields from what was retrieved and cited."""
    rec.expected_article_ids = q.expected_article_ids
    rec.hit_rank = first_hit_rank([r.article_id for r in rec.retrieved], q.expected_article_ids)
    if rec.refused is not None:
        rec.citation_correct = not rec.refused and any(
            article_matches(a, q.expected_article_ids) for a in rec.cited_article_ids
        )
    return rec


def _run_judge(rec: EvalRecord, hits: list, judge: Judge, throttle: "Throttle") -> None:
    by_id = {h.chunk.chunk_id: h for h in hits}
    cited = [by_id[c] for c in dict.fromkeys(c.chunk_id for c in rec.citations)]
    throttle.wait()
    rec.judge, _ = judge.judge(rec.question, rec.answer or "", cited)
    rec.judge_model, rec.judge_version = judge.model, JUDGE_VERSION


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
        reuse = rec is not None and _answer_reusable(rec, q, answerer is not None, model)
        if reuse and not _judge_stale(rec, q, judge):
            records.append(_score(rec, q))
            continue
        if not reuse:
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
            if reuse:  # only the judge is stale: keep the answer, re-judge it
                if {c.chunk_id for c in rec.citations} <= {h.chunk.chunk_id for h in hits}:
                    _run_judge(rec, hits, judge, throttle)
                    records.append(_score(rec, q))
                    flush()
                    progress(f"[{retriever.name}] {n}/{len(questions)} {q.id} re-judged")
                    continue
                rec = EvalRecord(  # retrieval changed since: start this question over
                    id=q.id,
                    setup=retriever.name,
                    question=q.question,
                    in_scope=q.in_scope,
                    expected_article_ids=q.expected_article_ids,
                )
            rec.retrieved = [
                RetrievedRef(
                    chunk_id=h.chunk.chunk_id, article_id=h.chunk.article_id, score=h.score
                )
                for h in hits
            ]
            if answerer is not None:
                throttle.wait()
                start = time.perf_counter()
                resp = answerer.answer(q.question, hits)
                rec.latency_ms = retrieval_ms + (time.perf_counter() - start) * 1000
                rec.model = model
                rec.refused, rec.refusal_reason = resp.refused, resp.refusal_reason
                rec.answer, rec.usage = resp.answer, resp.usage
                rec.citations, rec.cited_article_ids = resp.citations, resp.cited_article_ids
                if judge is not None and q.in_scope and not resp.refused:
                    _run_judge(rec, hits, judge, throttle)
            _score(rec, q)
        except Exception as exc:  # keep going; the record is retried on the next run
            if is_daily_quota_error(exc):
                flush()
                raise QuotaExhaustedError(quota_summary(exc), records) from exc
            rec.error = f"{type(exc).__name__}: {exc}"[:500]
        records.append(rec)
        flush()
        status = "ERR" if rec.error else ("hit" if rec.hit_rank else "miss")
        progress(f"[{retriever.name}] {n}/{len(questions)} {q.id} {status}")
    flush()
    return records
