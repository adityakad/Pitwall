"""Run questions through a retrieval setup (and optionally the answerer and judge)."""

import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from pitwall.answer.context import unbacked_years
from pitwall.answer.generator import is_outside_failure
from pitwall.answer.service import Answerer
from pitwall.evals.completeness import Examiner, check_facts
from pitwall.evals.dataset import EvalQuestion
from pitwall.evals.judge import JUDGE_VERSION, Judge
from pitwall.evals.metrics import article_matches, first_hit_rank, rule_of
from pitwall.evals.records import EvalRecord, RetrievedRef
from pitwall.retrieval.base import RetrievedChunk, Retriever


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


def _answer_reusable(rec: EvalRecord, model: str, prompt: str) -> bool:
    """The same model would be sent exactly the same words. Any change to the question, the
    system prompt, the regulations text or what search finds makes the old answer stale; new
    labels (expected ids) don't, because scores are recomputed."""
    return rec.refused is not None and rec.model == model and rec.prompt_sha == prompt


def _second_look_reusable(rec: EvalRecord, answerer: Answerer, hits: list[RetrievedChunk]) -> bool:
    """The app would still make this second look, or none. With the searches it made then, it
    would read the same passages now."""
    if answerer.wording is None:
        return rec.second_look is None
    if rec.second_look is None:  # a refusal without one is from before there were any
        return not rec.refused or rec.refusal_reason in ("deleted_rule", "no_relevant_text")
    passages = answerer.look_again(rec.question, hits, rec.second_look)
    return rec.second_sha == answerer.second_fingerprint(rec.question, passages)


def _judge_stale(rec: EvalRecord, q: EvalQuestion, judge: Judge | None) -> bool:
    if judge is None or not q.in_scope or rec.refused is not False:
        return False
    return rec.judge is None or rec.judge_model != judge.model or rec.judge_version != JUDGE_VERSION


def _score(rec: EvalRecord, q: EvalQuestion) -> EvalRecord:
    """(Re)compute the label-dependent fields from what was retrieved and cited."""
    rec.expected_article_ids, rec.must_say = q.expected_article_ids, q.must_say
    rec.hit_rank = first_hit_rank([rule_of(r) for r in rec.retrieved], q.expected_article_ids)
    if rec.refused is not None:
        rec.citation_correct = not rec.refused and any(
            article_matches(rule_of(c), q.expected_article_ids) for c in rec.citations
        )
    return rec


def false_changes(rec: EvalRecord, passages: list[RetrievedChunk]) -> list[str]:
    """Later years the answer brings up that nothing it cites backs. Stricter than the app's
    own guard, which only looks at sentences worded as a change: here naming the year is
    enough, unless the answer says that nothing changes."""
    if rec.refused is not False or not rec.answer:
        return []
    cited_ids = {c.chunk_id for c in rec.citations}
    cited = [h.chunk for h in passages if h.chunk.chunk_id in cited_ids]
    return unbacked_years(rec.answer, cited)


def _run_judge(rec: EvalRecord, passages: list, judge: Judge, throttle: "Throttle") -> None:
    by_id = {h.chunk.chunk_id: h for h in passages}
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
    examiner: Examiner | None = None,
    throttle: Throttle | None = None,
    judge_throttle: Throttle | None = None,
    k: int = 6,
    progress: Callable[[str], None] = lambda _: None,
    retry_after: Sequence[float] = (),
    sleep: Callable[[float], None] = time.sleep,
) -> list[EvalRecord]:
    """Evaluate every question; reuse valid cached records from `out_path` and rewrite it.

    Questions that failed because the model or the network wasn't there are asked again after
    each pause in `retry_after` (seconds). Any other error is ours, and stays an error.

    `throttle` spaces the answer model's calls and `judge_throttle` the judge's and the
    examiner's: they are different models with separate rate limits."""
    throttle = throttle or Throttle(None)
    judge_throttle = judge_throttle or throttle
    cached = load_cached(out_path)
    model = answerer.generator.model if answerer else None
    records: list[EvalRecord] = []
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def flush() -> None:
        """Save progress without losing answers this run hasn't replaced: other questions' (a
        CI run covers a subset), and all of them when this run makes no answers."""
        rows = {**cached, **{r.id: r for r in records}}
        if answerer is None:
            rows |= {qid: r for qid, r in cached.items() if r.refused is not None}
        ordered = sorted(rows.values(), key=lambda r: r.id)
        out_path.write_text("".join(r.model_dump_json() + "\n" for r in ordered))

    def evaluate(q: EvalQuestion) -> tuple[EvalRecord, bool, bool]:
        """The question's record, whether it was reused as it was, and whether it failed for a
        reason outside the app."""
        rec = EvalRecord(
            id=q.id,
            setup=retriever.name,
            question=q.question,
            in_scope=q.in_scope,
            expected_article_ids=q.expected_article_ids,
        )
        reused = outside = False
        try:
            start = time.perf_counter()
            hits = (
                answerer.search(q.question)
                if answerer is not None
                else retriever.search(q.question, k=max(k, 5))
            )
            retrieval_ms = (time.perf_counter() - start) * 1000
            retrieved = [
                RetrievedRef(
                    chunk_id=h.chunk.chunk_id,
                    article_id=h.chunk.article_id,
                    applies_from=h.chunk.applies_from,
                    score=h.score,
                )
                for h in hits[: max(k, 5)]
            ]
            if answerer is not None:
                passages = answerer.passages(q.question, hits)
                prompt = answerer.fingerprint(q.question, passages)
                old = cached.get(q.id)
                if (
                    old is not None
                    and _answer_reusable(old, model, prompt)
                    and _second_look_reusable(old, answerer, hits)
                ):
                    rec, reused = old, True
                else:
                    throttle.wait()
                    start = time.perf_counter()
                    resp = answerer.answer(q.question, hits)
                    rec.latency_ms = retrieval_ms + (time.perf_counter() - start) * 1000
                    rec.model, rec.prompt_sha = model, prompt
                    rec.refused, rec.refusal_reason = resp.refused, resp.refusal_reason
                    rec.answer, rec.usage = resp.answer, resp.usage
                    rec.citations, rec.cited_article_ids = resp.citations, resp.cited_article_ids
                    rec.dropped_claims = resp.dropped_claims
                    rec.dropped_quotes = resp.dropped_quotes
                    if resp.second_look is not None:  # which took a call of each model
                        throttle.wait()
                        judge_throttle.wait()
                        rec.second_look = resp.second_look
                        again = answerer.look_again(q.question, hits, resp.second_look)
                        rec.second_sha = answerer.second_fingerprint(q.question, again)
                if rec.second_look is not None:  # it can quote these only
                    passages = answerer.look_again(q.question, hits, rec.second_look)
                if _judge_stale(rec, q, judge):
                    reused = False
                    _run_judge(rec, passages, judge, judge_throttle)
                rec.false_changes = false_changes(rec, passages)
            rec.retrieved = retrieved
            _score(rec, q)
        except Exception as exc:  # keep going; the record is retried on the next run
            if is_daily_quota_error(exc):
                flush()
                raise QuotaExhaustedError(quota_summary(exc), records) from exc
            rec.error = f"{type(exc).__name__}: {exc}"[:500]
            reused, outside = False, is_outside_failure(exc)
        return rec, reused, outside

    def report(note: str, rec: EvalRecord) -> None:
        status = "ERR" if rec.error else ("hit" if rec.hit_rank else "miss")
        progress(f"[{retriever.name}] {note} {rec.id} {status}")

    def look_for_gaps(examiner: Examiner) -> None:
        """What the answers leave out, once they are all there: several fit in one call."""
        for pause in (*retry_after, None):
            try:
                return check_facts(records, examiner, judge_throttle.wait)
            except Exception as exc:  # what is checked by now is kept
                if is_daily_quota_error(exc):
                    flush()
                    raise QuotaExhaustedError(quota_summary(exc), records) from exc
                if not is_outside_failure(exc):
                    raise
                if pause is None:
                    return progress(f"[{retriever.name}] some answers weren't checked: {exc}"[:300])
                progress(f"[{retriever.name}] the check for gaps failed: again in {pause:g} s")
                sleep(pause)

    again: list[int] = []  # positions of the questions worth another try
    for n, q in enumerate(questions):
        rec, reused, outside = evaluate(q)
        records.append(rec)
        if outside:
            again.append(n)
        if not reused:
            flush()
            report(f"{n + 1}/{len(questions)}", rec)
    for pause in retry_after:
        if not again:
            break
        progress(f"[{retriever.name}] {len(again)} failed outside the app: again in {pause:g} s")
        sleep(pause)
        failed, again = again, []
        for n in failed:
            if records[n].refused is not None:  # answered, only the judge failed: keep that
                cached[records[n].id] = records[n].model_copy(update={"error": None})
            records[n], _, outside = evaluate(questions[n])
            if outside:
                again.append(n)
            flush()
            report("again", records[n])
    flush()
    if examiner is not None:
        look_for_gaps(examiner)
        flush()
    return records
