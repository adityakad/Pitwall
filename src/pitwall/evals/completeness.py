"""Does an answer leave out something that matters?

An answer can cite the right rule, say only true things, and still mislead: "three engines", when
every driver gets a fourth in 2026. Each eval question lists the facts its answer must state
(`must_say`), and a model says which words of the answer state each one. Like the quotes in
PitWall's answers, those words are looked up in code: a fact is only stated if they are there.

The rules themselves aren't needed for this, so ten questions fit in one call.
"""

import re
from collections.abc import Callable, Sequence
from hashlib import sha256
from itertools import batched
from typing import Protocol

from pydantic import BaseModel, Field

from pitwall.answer.models import Usage
from pitwall.answer.verify import normalise
from pitwall.evals.records import EvalRecord

BATCH = 10

SYSTEM = """\
You check whether answers about the FIA Formula 1 regulations state the facts they should.

You get several questions, each with an answer and a numbered list of facts. Look at every fact \
on its own, and return one entry for each:
- "words": the words of that answer that state the fact, copied exactly as one contiguous span \
of at most 25 words. Leave it empty if the answer doesn't state it.
- "stated": true only if those words tell the reader this fact.

A fact is stated when a reader learns it from the answer:
- Other wording, other units and more detail are fine. "3" and "three" are the same.
- A total that includes an extra states both: "four engines" states "three" and "one more".
- A condition is stated when the answer names it. Saying that conditions or another article \
apply, without saying which, doesn't state it.
- An exception is stated only if the answer says what is different, and when.
- A fact that begins with "yes" or "no" is stated if the answer comes down to the same.
- If the answer says the opposite, the fact isn't stated.
Judge only what the answer says. Don't fill gaps from what you know.
"""


class Statement(BaseModel):
    id: str = Field(description="the question's ID")
    fact: int = Field(description="the fact's number")
    words: str
    stated: bool


class Statements(BaseModel):
    statements: list[Statement]


class Examiner(Protocol):
    model: str

    def examine(self, records: Sequence[EvalRecord]) -> tuple[list[Statement], Usage]: ...


def build_prompt(records: Sequence[EvalRecord]) -> str:
    return "\n\n".join(
        f"ID: {r.id}\nQuestion: {r.question}\nAnswer: {r.answer}\nFacts:\n"
        + "\n".join(f"{n}. {fact}" for n, fact in enumerate(r.must_say, start=1))
        for r in records
    )


class GeminiExaminer:
    def __init__(self, api_key: str, model: str, max_output_tokens: int = 8192) -> None:
        from pitwall.answer.generator import GeminiJSON

        self.model = model
        self._call = GeminiJSON(api_key, model, max_output_tokens=max_output_tokens)

    def examine(self, records: Sequence[EvalRecord]) -> tuple[list[Statement], Usage]:
        found, usage = self._call(SYSTEM, build_prompt(records), Statements)
        return found.statements, usage


def fingerprint(record: EvalRecord, model: str) -> str:
    """Of all that the verdict depends on: it is kept while none of it changes."""
    return sha256(f"{model}\n{SYSTEM}\n{build_prompt([record])}".encode()).hexdigest()[:16]


def needs_check(record: EvalRecord) -> bool:
    return record.refused is False and record.error is None and bool(record.must_say)


# " (Art. B8.2.3 a.)"
_SOURCE = re.compile(r"\s*\((?:Art\.|Appendix)(?:[^()]|\([a-z]\))*\)")


def _says(answer: str, words: str) -> bool:
    """The words are in the answer, with or without the sources that the answer has between them."""
    return _has(answer, words) or _has(_SOURCE.sub("", answer), _SOURCE.sub("", words))


def _has(answer: str, words: str) -> bool:
    """With "..." between them, each part is there, in order. Unlike a quote from a rule, "Yes"
    is long enough."""
    parts = [p.strip(" .,;:") for p in re.split(r"\.{3}", normalise(words))]
    rest = normalise(answer)
    for part in filter(None, parts):
        _, found, rest = rest.partition(part)
        if not found:
            return False
    return any(parts)


def left_out(record: EvalRecord, statements: Sequence[Statement]) -> list[str] | None:
    """The facts the answer doesn't state. None if that isn't settled: a fact without a verdict,
    or "stated" in words that aren't in the answer."""
    verdicts = {s.fact: s for s in statements if s.id == record.id}
    missing = []
    for n, fact in enumerate(record.must_say, start=1):
        verdict = verdicts.get(n)
        if verdict is None:
            return None
        if not verdict.stated:
            missing.append(fact)
        elif not _says(record.answer or "", verdict.words):
            return None
    return missing


def check_facts(
    records: Sequence[EvalRecord], examiner: Examiner, wait: Callable[[], None] = lambda: None
) -> None:
    """Fill in `left_out` where it isn't known yet. What isn't settled in a group is asked again
    on its own, once; after that it stays None, which the scores count as not checked."""

    def ask(group: Sequence[EvalRecord]) -> None:
        wait()
        statements, _ = examiner.examine(group)
        for record in group:
            record.left_out = left_out(record, statements)
            record.facts_sha = fingerprint(record, examiner.model)

    todo = [
        r
        for r in records
        if needs_check(r) and (r.left_out is None or r.facts_sha != fingerprint(r, examiner.model))
    ]
    for group in batched(todo, BATCH):
        ask(group)
    for record in todo:
        if record.left_out is None:
            ask([record])
