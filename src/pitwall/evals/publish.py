"""What the web app's evals page shows: every run so far, and every question of the last one.

    make eval-publish NAME="..." CHANGED="..."      (after `make eval`; no LLM calls)

- `evals/history.json`: one entry per full run of the deployed setup, committed
- `web/data/evals.json`: the history, and each question of the last run with its answer
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from pitwall.evals.completeness import needs_check
from pitwall.evals.dataset import EvalQuestion
from pitwall.evals.metrics import GROUPS, Group, compute_metrics, group_of, rule_of
from pitwall.evals.records import EvalRecord

HISTORY_PATH = Path("evals/history.json")
PAGE_PATH = Path("web/data/evals.json")

Outcome = Literal[
    "right", "refused", "missed", "other_article", "doubtful", "incomplete", "invented", "failed"
]
Count = tuple[int, int]  # how many of how many


class Scores(BaseModel):
    """Counts, not percentages: "18 of 28" says how much a percentage is worth."""

    found: Count | None = None  # an expected article in the top 5
    cited: Count | None = None  # answered, and cites an expected article
    faithful: Count | None = None  # answers that the judge finds fully supported
    complete: Count | None = None  # answers that state every fact they should
    refused: Count | None = None  # questions the rules don't answer, refused
    false_changes: int | None = None


class Run(BaseModel):
    date: str
    commit: str
    name: str
    changed: str  # what was different from the run before
    rulebook: Scores | None = None  # questions in the rulebook's words
    everyday: Scores | None = None  # in the words people use
    next_season: Scores | None = None  # about the rules of a season they name
    other_sections: Scores | None = None  # general, financial and operational


class Question(BaseModel):
    id: str
    question: str
    group: Group
    in_scope: bool
    outcome: Outcome
    expected: list[str]
    cited: list[str]
    place: int | None  # of the first expected article among the results
    answer: str | None
    judge: str | None  # why the judge doesn't find it fully supported
    left_out: list[str]  # facts it should state and doesn't


def outcome(r: EvalRecord) -> Outcome:
    if r.error or r.refused is None:
        return "failed"  # the model wasn't there: not counted
    if not r.in_scope:
        return "refused" if r.refused else "invented"
    if r.refused:
        return "missed"
    if not r.citation_correct:
        return "other_article"
    if r.judge and r.judge.verdict != "supported":
        return "doubtful"
    return "incomplete" if r.left_out else "right"


def scores(records: Sequence[EvalRecord]) -> Scores:
    ok = [r for r in records if outcome(r) != "failed"]
    inside, outside = [r for r in ok if r.in_scope], [r for r in ok if not r.in_scope]
    judged = [r for r in inside if r.judge]
    checked = [r for r in inside if needs_check(r) and r.left_out is not None]

    def count(rows: list[EvalRecord], good) -> Count | None:
        return (sum(bool(good(r)) for r in rows), len(rows)) if rows else None

    return Scores(
        found=count(inside, lambda r: r.hit_rank),
        cited=count(inside, lambda r: r.citation_correct),
        faithful=count(judged, lambda r: r.judge.verdict == "supported"),
        complete=count(checked, lambda r: not r.left_out),
        refused=count(outside, lambda r: r.refused),
        false_changes=sum(bool(r.false_changes) for r in ok),
    )


def question(r: EvalRecord) -> Question:
    result = outcome(r)
    doubt = r.judge is not None and r.judge.verdict != "supported"
    return Question(
        id=r.id,
        question=r.question,
        group=group_of(r),
        in_scope=r.in_scope,
        outcome=result,
        expected=r.expected_article_ids,
        cited=list(dict.fromkeys(rule_of(c) for c in r.citations)) or r.cited_article_ids,
        place=r.hit_rank,
        answer=None if result == "failed" else r.answer,
        judge=r.judge.explanation if doubt else None,
        left_out=r.left_out or [],
    )


def in_full(records: Sequence[EvalRecord], questions: Sequence[EvalQuestion]) -> list[EvalRecord]:
    """A record for every question, in the dataset's order. One that failed isn't saved by the
    run, but the page should say that it was left out."""
    saved = {r.id: r for r in records}
    return [
        saved.get(q.id)
        or EvalRecord(
            id=q.id,
            setup="hybrid",
            question=q.question,
            in_scope=q.in_scope,
            expected_article_ids=q.expected_article_ids,
            error="not answered",
        )
        for q in questions
    ]


def publish(
    records: Sequence[EvalRecord],
    history: list[Run],
    *,
    date: str,
    commit: str,
    name: str,
    changed: str,
    unreviewed: int = 0,
) -> tuple[list[Run], dict]:
    """The history with this run at its end (once, however often it is published), and the page."""
    by_group = {key: [r for r in records if group_of(r) == key] for key in GROUPS}
    run = Run(
        date=date,
        commit=commit,
        name=name,
        changed=changed,
        **{key: scores(rows) for key, rows in by_group.items() if rows},
    )
    runs = [r for r in history if (r.date, r.commit) != (date, commit)] + [run]
    metrics = compute_metrics("hybrid", list(records))
    page = {
        "date": date,
        "commit": commit,
        "model": next((r.model for r in records if r.model), None),
        "judge": next((r.judge_model for r in records if r.judge_model), None),
        "cost_usd": round(metrics.avg_cost_usd, 6) if metrics.avg_cost_usd else None,
        "p50_ms": round(metrics.p50_latency_ms) if metrics.p50_latency_ms else None,
        "unreviewed": unreviewed,  # questions whose expected answer no person has checked yet
        "runs": [r.model_dump() for r in runs],
        "questions": [question(r).model_dump() for r in records],
    }
    return runs, page


def write(runs: list[Run], page: dict, history_path: Path, page_path: Path) -> None:
    history_path.write_text(
        json.dumps([r.model_dump() for r in runs], indent=1, ensure_ascii=False) + "\n"
    )
    # one question a line, so that a diff shows which answers changed
    head = json.dumps({k: v for k, v in page.items() if k != "questions"}, ensure_ascii=False)
    rows = ",\n".join(json.dumps(q, ensure_ascii=False) for q in page["questions"])
    page_path.write_text(f'{head[:-1]}, "questions": [\n{rows}\n]}}\n')


def load_history(path: Path) -> list[Run]:
    return [Run.model_validate(r) for r in json.loads(path.read_text())] if path.exists() else []
