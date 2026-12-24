"""How often the judge agrees with a person.

    python -m pitwall.evals sample        which answers to mark, without the judge's verdicts
    python -m pitwall.evals agreement     compares evals/marks.jsonl with the judge

A person reads an answer beside the rules it cites and marks two things: is all of it backed, and
does it leave out something that matters? They don't see what the judge said. The answers are
those the judge doubted and as many again, or more, that it passed: among answers taken at random
nearly all would be right, and agreeing would prove little.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel

from pitwall.evals.records import EvalRecord

MARKS_PATH = Path("evals/marks.jsonl")
SAMPLE = 30


class Mark(BaseModel):
    id: str
    answer_sha: str  # a mark is about these very words
    backed: bool
    complete: bool
    note: str = ""


class Agreement(BaseModel):
    """What the two said about the same answers. "Good" is backed, or complete."""

    both_good: int = 0
    both_bad: int = 0
    judge_too_strict: int = 0  # the person finds it good
    judge_missed: int = 0  # the person finds it bad

    @property
    def total(self) -> int:
        return self.both_good + self.both_bad + self.judge_too_strict + self.judge_missed

    @property
    def kappa(self) -> float | None:
        """Cohen's kappa: agreement beyond what the two would reach by chance. None when one of
        them said the same about every answer, and there is nothing to tell apart."""
        n = self.total
        judge_good = self.both_good + self.judge_missed
        person_good = self.both_good + self.judge_too_strict
        if not n or judge_good in (0, n) or person_good in (0, n):
            return None
        agreed = (self.both_good + self.both_bad) / n
        chance = (judge_good * person_good + (n - judge_good) * (n - person_good)) / n**2
        return round((agreed - chance) / (1 - chance), 2)


def answer_sha(record: EvalRecord) -> str:
    return sha256(f"{record.question}\n{record.answer}".encode()).hexdigest()[:16]


def judged(record: EvalRecord) -> bool:
    return bool(record.in_scope and record.refused is False and record.judge)


def doubted(record: EvalRecord) -> bool:
    return record.judge.verdict != "supported" or bool(record.left_out)


def sample(records: Iterable[EvalRecord], size: int = SAMPLE) -> list[EvalRecord]:
    """All answers the judge doubted (at most half) and others it passed, in an order that gives
    nothing away."""

    def shuffled(rows: Iterable[EvalRecord]) -> list[EvalRecord]:
        return sorted(rows, key=lambda r: sha256(f"sample {r.id}".encode()).hexdigest())

    rows = [r for r in records if judged(r)]
    chosen = shuffled(r for r in rows if doubted(r))[: size // 2]
    chosen += shuffled(r for r in rows if not doubted(r))[: size - len(chosen)]
    return shuffled(chosen)


def compare(
    marks: Sequence[Mark], records: Mapping[str, EvalRecord]
) -> tuple[Agreement, Agreement, list[tuple[Mark, EvalRecord]]]:
    """Agreement on "backed" and on "complete", and the answers they see differently. Marks on
    an answer that has since been written anew don't count."""
    backed, complete, differ = Agreement(), Agreement(), []

    def count(tally: Agreement, judge: bool, person: bool) -> bool:
        name = {
            (True, True): "both_good",
            (False, False): "both_bad",
            (False, True): "judge_too_strict",
            (True, False): "judge_missed",
        }[judge, person]
        setattr(tally, name, getattr(tally, name) + 1)
        return judge == person

    for mark in marks:
        record = records.get(mark.id)
        if record is None or not judged(record) or answer_sha(record) != mark.answer_sha:
            continue
        same = count(backed, record.judge.verdict == "supported", mark.backed)
        if record.left_out is not None:
            same &= count(complete, not record.left_out, mark.complete)
        if not same:
            differ.append((mark, record))
    return backed, complete, differ


def load(path: Path) -> dict[str, EvalRecord]:
    return {r.id: r for r in map(EvalRecord.model_validate_json, path.read_text().splitlines())}


def print_sample(records_path: Path) -> None:
    for r in sample(load(records_path).values()):
        row = {
            "id": r.id,
            "answer_sha": answer_sha(r),
            "question": r.question,
            "answer": r.answer,
            "cited": [c.model_dump(include={"entry_id", "quote"}) for c in r.citations],
        }
        print(json.dumps(row, ensure_ascii=False))


def main(records_path: Path, marks_path: Path = MARKS_PATH) -> None:
    marks = [Mark.model_validate_json(line) for line in marks_path.read_text().splitlines()]
    backed, complete, differ = compare(marks, load(records_path))
    for name, tally in (("fully backed", backed), ("nothing left out", complete)):
        print(
            f"{name:17} agree on {tally.both_good + tally.both_bad} of {tally.total}, "
            f"kappa {tally.kappa}: judge too strict {tally.judge_too_strict}, "
            f"missed {tally.judge_missed}"
        )
    for mark, record in differ:
        print(f"  {mark.id} {record.question}\n      judge: {record.judge.explanation}")
        print(f"      left out: {record.left_out}   person: {mark.note or '(no note)'}")
