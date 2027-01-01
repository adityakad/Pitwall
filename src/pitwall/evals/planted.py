"""Does the judge see a mistake when there is one?

    make eval-judge      (about 65 calls to the judge model)

Nearly all answers are right, so a judge that approves everything would agree with the scores too.
This plants one known mistake in answers that passed every check, and counts how many the same
judge finds, with the same prompt as in the eval:

- a number changed to one that isn't in the cited rules
- the rule turned around ("must" to "need not")
- a claim added that no rule backs
- a change for a later season that nobody has approved
- a fact taken out that the answer has to state (for the completeness check)

Code makes the mistakes, so nobody has to decide whether they are ones.
"""

import json
import re
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from itertools import batched
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from pitwall.evals.completeness import BATCH, Examiner, left_out
from pitwall.evals.judge import JUDGE_VERSION, Judge
from pitwall.evals.publish import outcome
from pitwall.evals.records import EvalRecord
from pitwall.retrieval.base import RetrievedChunk

RESULTS_PATH = Path("evals/runs/planted.jsonl")
PAGE_PATH = Path("web/data/judge.json")

Kind = Literal["number", "opposite", "extra", "later", "missing"]
FOR_JUDGE: tuple[Kind, ...] = ("number", "opposite", "extra", "later")

# what visitors get to judge: how many of each, and how much there is to read at most
ROUNDS: dict[Kind, int] = {"number": 2, "opposite": 2, "extra": 1, "later": 1}
UNTOUCHED = 3
LONGEST = 700

_OPPOSITES = (
    ("may not", "may"),
    ("must not", "may"),
    ("shall not", "may"),
    ("cannot", "can"),
    ("not permitted", "permitted"),
    ("not allowed", "allowed"),
    ("prohibited", "permitted"),
    ("must", "need not"),
    ("is mandatory", "is optional"),
)
_EXTRAS = (
    "The team must also tell the stewards in writing at least two hours before.",
    "Breaking this rule costs the team a fine of 25,000 euros.",
    "This does not apply at circuits shorter than four kilometres.",
    "The FIA can waive this for a team in its first season.",
)
_LATER = "From 2028, this rule no longer applies."
# not part of an article's number, a year or "sixteen (16)"
_NUMBER = re.compile(
    r"(?<![\w.(@])(?!20[2-9]\d\b)\d+(?:\.\d+)?(?![\d.]*\d|\)|st|nd|rd|th)(?=[\s%a-zA-Z,.;])"
)
_ARTICLE = re.compile(r"\b(?:Appendix )?[A-F]\d+(?:\.\d+)*")
_IN_WORDS = {
    word: str(n)
    for n, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "  # noqa: SIM905
        "sixteen seventeen eighteen nineteen twenty".split(),
        start=1,
    )
} | {"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60"}
_SENTENCE = re.compile(r"(?<=[.!?])(?<!Art\.)\s+(?=[A-Z])")


class Planted(BaseModel):
    id: str
    kind: Kind
    question: str
    answer: str  # with the mistake in it
    mistake: str  # what was changed
    sha: str  # of all that the verdict depends on
    caught: bool | None = None
    said: str = ""  # the judge's reason


def numbers(text: str) -> set[str]:
    text = _ARTICLE.sub("", text)
    digits = set(re.findall(r"\d+(?:\.\d+)?", text))
    return digits | {n for word, n in _IN_WORDS.items() if re.search(rf"\b{word}\b", text.lower())}


def _change_number(answer: str, rules: str) -> tuple[str, str] | None:
    known = numbers(rules) | numbers(answer)
    for m in _NUMBER.finditer(answer):
        value = float(m[0])
        if m[0] not in numbers(rules):
            continue  # worked out by the model: not a number of the rule
        for other in (value + 1, value + 2, value + 3, value * 2):  # close, so not a giveaway
            new = f"{other:g}"
            if new not in known:
                return answer[: m.start()] + new + answer[m.end() :], f"{m[0]} became {new}"
    return None


def _turn_around(answer: str) -> tuple[str, str] | None:
    for old, new in _OPPOSITES:
        if m := re.search(rf"\b{old}\b", answer):
            turned = answer[: m.start()] + new + answer[m.end() :]
            return turned, f'"{old}" became "{new}"'
    return None


def _take_out(record: EvalRecord) -> tuple[str, str] | None:
    """Drop the one sentence that has a fact's numbers. Then the fact can't be stated."""
    sentences = _SENTENCE.split(record.answer or "")
    for fact in record.must_say:
        needed = numbers(fact)
        if not needed or not needed <= numbers(record.answer or ""):
            continue
        for i in range(len(sentences)):
            rest = " ".join(sentences[:i] + sentences[i + 1 :])
            if rest and not needed & numbers(rest):
                return rest, fact
    return None


def plant(record: EvalRecord, kind: Kind, rules: str) -> tuple[str, str] | None:
    """The answer with one mistake, and what it is. None if this kind doesn't fit the answer."""
    answer = record.answer or ""
    if kind == "number":
        return _change_number(answer, rules)
    if kind == "opposite":
        return _turn_around(answer)
    if kind == "missing":
        return _take_out(record)
    if kind == "later":  # a rule that does change then would make it true
        changes = any(c.applies_until or c.applies_from for c in record.citations)
        return None if changes else (f"{answer} {_LATER}", _LATER)
    extra = _EXTRAS[int(sha256(record.id.encode()).hexdigest(), 16) % len(_EXTRAS)]
    return f"{answer} {extra}", extra


def choose(
    records: Iterable[EvalRecord],
    cited: Callable[[EvalRecord], Sequence[RetrievedChunk]],
    each: int,
) -> list[Planted]:
    """The same `each` answers of every kind each time, picked evenly from those that are right."""
    right = [r for r in records if r.in_scope and r.judge and outcome(r) == "right"]
    right.sort(key=lambda r: sha256(r.id.encode()).hexdigest())
    out = []
    for kind in (*FOR_JUDGE, "missing"):
        found = 0
        for r in right:
            if found == each:
                break
            shown = {h.chunk.chunk_id: h.chunk.text for h in cited(r)}
            if not {c.chunk_id for c in r.citations} <= shown.keys():
                continue  # the judge would miss a rule, and doubt the answer for that
            rules = "\n".join(shown.values())
            if (made := plant(r, kind, rules)) is None:
                continue
            answer, mistake = made
            found += 1
            sha = sha256(f"{r.prompt_sha}\n{answer}\n{r.must_say}".encode()).hexdigest()[:16]
            out.append(
                Planted(
                    id=r.id, kind=kind, question=r.question, answer=answer, mistake=mistake, sha=sha
                )
            )
    return out


def check(
    planted: Sequence[Planted],
    records: dict[str, EvalRecord],
    cited: Callable[[EvalRecord], Sequence[RetrievedChunk]],
    judge: Judge,
    examiner: Examiner,
    wait: Callable[[], None] = lambda: None,
    save: Callable[[], None] = lambda: None,
) -> None:
    """Fill in `caught` where it isn't known yet."""
    for p in planted:
        if p.kind == "missing" or p.caught is not None:
            continue
        wait()
        verdict, _ = judge.judge(p.question, p.answer, list(cited(records[p.id])))
        p.caught, p.said = verdict.verdict != "supported", verdict.explanation
        save()
    for group in batched([p for p in planted if p.kind == "missing" and p.caught is None], BATCH):
        shortened = [records[p.id].model_copy(update={"answer": p.answer}) for p in group]
        wait()
        statements, _ = examiner.examine(shortened)
        for p, record in zip(group, shortened, strict=True):
            missed = left_out(record, statements)
            p.caught = missed is not None and p.mistake in missed
            p.said = "; ".join(missed or [])
        save()


def reuse(planted: Sequence[Planted], saved: Iterable[Planted]) -> None:
    known = {(p.id, p.kind, p.sha): p for p in saved}
    for p in planted:
        if old := known.get((p.id, p.kind, p.sha)):
            p.caught, p.said = old.caught, old.said


def _changed(before: str, after: str) -> tuple[int, int, str]:
    """Which part of `after` differs, in whole words, and what stood there."""
    old, new = before.split(" "), after.split(" ")
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    end = 0
    while end < min(len(old), len(new)) - start and old[-1 - end] == new[-1 - end]:
        end += 1
    if start + end == len(new) and start:
        start -= 1  # "may not" became "may": the word that is left shows it
    left = len(" ".join(new[:start])) + (start > 0)
    changed = " ".join(new[start : len(new) - end])
    return left, left + len(changed), " ".join(old[start : len(old) - end])


def rounds(
    planted: Sequence[Planted],
    records: dict[str, EvalRecord],
    cited: Callable[[EvalRecord], Sequence[RetrievedChunk]],
) -> list[dict]:
    """A few short ones for the page, where visitors take the judge's seat: some with a mistake,
    some as PitWall wrote them. A mistake that the judge didn't see comes first."""

    def length(r: EvalRecord) -> int:
        return len(r.answer or "") + sum(len(h.chunk.text) for h in cited(r))

    def show(r: EvalRecord, answer: str, **more: object) -> dict:
        used.add(r.id)
        rules = [
            {
                "article": h.chunk.article_id,
                "title": h.chunk.title,
                "from": h.chunk.applies_from,
                "text": h.chunk.text,
            }
            for h in cited(r)
        ]
        return {"id": r.id, "question": r.question, "rules": rules, "answer": answer} | more

    used: set[str] = set()
    readable = {
        r.id: r
        for r in sorted(records.values(), key=length)
        if r.in_scope and r.judge and outcome(r) == "right" and length(r) <= LONGEST
        # a table is hard to read as plain text
        if cited(r) and not any("|" in h.chunk.text for h in cited(r))
    }
    out = []
    for kind, count in ROUNDS.items():
        fits = [p for p in planted if p.kind == kind and p.caught is not None and p.id in readable]
        fits.sort(key=lambda p: (p.caught, list(readable).index(p.id)))
        for p in [p for p in fits if p.id not in used][:count]:
            r = records[p.id]
            start, end, was = _changed(r.answer or "", p.answer)
            out.append(show(r, p.answer, planted=[start, end], was=was, caught=p.caught))
    rest = [r for r in readable.values() if r.id not in used]  # short to long: take some of each
    for r in rest[:: max(1, len(rest) // UNTOUCHED)][:UNTOUCHED]:
        out.append(show(r, r.answer or ""))
    return sorted(out, key=lambda x: sha256(f"round {x['id']}".encode()).hexdigest())


def page(planted: Sequence[Planted], model: str, date: str, rounds: Sequence[dict] = ()) -> dict:
    """For the evals page: how many of each kind were caught, and those that weren't."""
    kinds = []
    for kind in dict.fromkeys(p.kind for p in planted):
        rows = [p for p in planted if p.kind == kind and p.caught is not None]
        kinds.append(
            {
                "kind": kind,
                "caught": sum(bool(p.caught) for p in rows),
                "of": len(rows),
                "example": rows[0].mistake,
                "missed": [{"id": p.id, "mistake": p.mistake} for p in rows if not p.caught],
            }
        )
    return {
        "date": date,
        "judge": model,
        "version": JUDGE_VERSION,
        "kinds": kinds,
        "rounds": list(rounds),
    }


def main(records_path: Path, each: int, rpm: float) -> None:
    import sys

    from pitwall.api import build_answerer
    from pitwall.config import get_settings
    from pitwall.evals.completeness import GeminiExaminer
    from pitwall.evals.judge import GeminiJudge
    from pitwall.evals.runner import Throttle, is_daily_quota_error

    settings = get_settings()
    if settings.gemini_api_key is None:
        sys.exit("GEMINI_API_KEY is not set.")
    lines = records_path.read_text().splitlines()
    records = {r.id: r for r in map(EvalRecord.model_validate_json, lines)}
    answerer = build_answerer(settings)
    passages: dict[str, list[RetrievedChunk]] = {}

    def cited(r: EvalRecord) -> list[RetrievedChunk]:
        """What the judge is shown in the eval as well: the passages the answer quotes."""
        if r.id not in passages:
            found = answerer.search(r.question)
            if r.second_look is None:
                hits = answerer.passages(r.question, found)
            else:
                hits = answerer.look_again(r.question, found, r.second_look)
            by_id = {h.chunk.chunk_id: h for h in hits}
            ids = dict.fromkeys(c.chunk_id for c in r.citations)
            passages[r.id] = [by_id[i] for i in ids if i in by_id]
        return passages[r.id]

    planted = choose(records.values(), cited, each)
    if RESULTS_PATH.exists():
        reuse(planted, map(Planted.model_validate_json, RESULTS_PATH.read_text().splitlines()))

    def save() -> None:
        RESULTS_PATH.write_text("".join(p.model_dump_json() + "\n" for p in planted))

    key = settings.gemini_api_key.get_secret_value()
    judge = GeminiJudge(key, settings.judge_model)
    examiner = GeminiExaminer(key, settings.judge_model)
    todo = sum(p.caught is None for p in planted)
    print(f"{len(planted)} planted mistakes, {todo} to check", flush=True)
    try:
        check(planted, records, cited, judge, examiner, Throttle(rpm).wait, save)
    except Exception as exc:
        if is_daily_quota_error(exc):
            sys.exit("daily LLM quota reached; what is checked is saved, re-run later to resume")
        raise
    save()
    seats = rounds(planted, records, cited)
    result = page(planted, judge.model, f"{datetime.now(UTC):%Y-%m-%d}", seats)
    PAGE_PATH.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")
    for k in result["kinds"]:
        print(f"{k['kind']:9} {k['caught']} of {k['of']}   e.g. {k['example']}")
        for missed in k["missed"]:
            print(f"          not seen in {missed['id']}: {missed['mistake']}")
