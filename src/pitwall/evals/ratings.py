"""From a visitor's "that's not right" to an eval question.

`python -m pitwall.evals ratings` reads the answers that visitors marked as wrong from Langfuse and
drafts a question for each in evals/candidates.jsonl. A draft is not a test yet: a visitor can be
wrong too, so a person checks the rule, corrects the expected articles and the reference answer, and
moves the line to evals/questions.jsonl.
"""

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from pitwall.answer.verify import normalise
from pitwall.evals.dataset import EvalQuestion
from pitwall.feedback import SCORE

CANDIDATES_PATH = Path("evals/candidates.jsonl")


class Wrong(BaseModel):
    """An answer that at least one visitor marked as wrong."""

    question: str
    answer: str
    refused: bool
    cited: list[str]
    reasons: list[str] = []
    notes: list[str] = []
    times: int = 0
    last: datetime
    trace_ids: list[str] = []


def wrong_answers(client: Any) -> list[Wrong]:
    """`client`: a `langfuse.Langfuse`. The ones most often marked wrong come first."""
    found: dict[str, Wrong] = {}
    cursor = None
    while True:
        page = client.api.scores.get_many(
            name=SCORE,
            data_type="BOOLEAN",
            value="false",
            fields="details,subject",
            limit=100,
            cursor=cursor,
        )
        for score in page.data:
            _add(found, score)
        if not (cursor := page.meta.cursor):
            break
    return sorted(found.values(), key=lambda w: (-w.times, -w.last.timestamp()))


def _add(found: dict[str, Wrong], score: Any) -> None:
    about = score.metadata or {}
    if not about.get("question"):  # not one of ours: a score set by hand in Langfuse
        return
    known = {k: about[k] for k in ("question", "answer", "refused", "cited") if k in about}
    wrong = found.setdefault(
        normalise(about["question"]),
        Wrong(**({"answer": "", "refused": False, "cited": []} | known), last=score.timestamp),
    )
    wrong.times += 1
    if score.timestamp > wrong.last:  # show what it says now
        wrong.answer, wrong.last = about.get("answer", ""), score.timestamp
    for value, values in (
        (about.get("reason"), wrong.reasons),
        (score.comment, wrong.notes),
        (score.subject and score.subject.id, wrong.trace_ids),
    ):
        if value and value not in values:
            values.append(value)


def drafts(wrong: Iterable[Wrong], questions: Iterable[EvalQuestion]) -> list[dict]:
    """Drafts for the questions that aren't tested yet. The expected articles are the ones it
    cited: a start, and often what has to be corrected."""
    known = {normalise(q.question) for q in questions}
    new = [w for w in wrong if normalise(w.question) not in known]
    return [
        {
            "id": f"v{n:03}",
            "question": w.question,
            "in_scope": not w.refused or "should_answer" in w.reasons,
            "expected_article_ids": [eid.split(":", 1)[-1] for eid in w.cited],
            "reference_answer": "",
            "must_say": [],
            "reviewed": False,
            "visitors": {"said_wrong": w.times, "why": w.reasons, "notes": w.notes},
            "pitwall_said": w.answer,
            "traces": w.trace_ids,
        }
        for n, w in enumerate(new, start=1)
    ]


def write(path: Path, lines: Iterable[dict]) -> None:
    path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))
