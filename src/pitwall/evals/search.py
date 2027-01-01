"""How often the first search finds the right rule, above all for questions in everyday words.

    make eval-search      (no LLM calls, about ten seconds)

An answer can only be right if the rule is among the passages that the model reads, so that is what
counts here, next to the place the rule has in the results. The questions are the eval's own, and
118 written only for this, in `evals/search_questions.jsonl`. Half of those were locked away while
the search was worked on and measured once at the end: their misses are counted but not listed, so
that nobody fixes them one by one and then believes the score.
"""

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from pydantic import BaseModel, Field

from pitwall.evals.dataset import load_questions
from pitwall.evals.metrics import article_matches, rule_of
from pitwall.retrieval import RetrievedChunk

EVALS = Path("evals")
PAGE = EVALS / "search.md"
RULEBOOK, EVERYDAY = "the rulebook's words", "everyday words"
OPEN, HELD_OUT = "everyday words, written for this", "everyday words, held out"


class SearchQuestion(BaseModel):
    id: str
    question: str
    expected_article_ids: list[str] = Field(min_length=1)
    document: str
    held_out: bool = False


class Result(BaseModel):
    id: str
    question: str
    expected: list[str]
    place: int | None  # of the right rule among the articles found, 1 for the first
    read: bool  # is it among what the model reads?


class Limits(BaseModel):
    """The least share of each group's questions whose rule the model has to read."""

    read: dict[str, float]


Groups = dict[str, list[SearchQuestion]]


def load_groups(evals: Path = EVALS) -> Groups:
    groups: Groups = {RULEBOOK: [], EVERYDAY: [], OPEN: [], HELD_OUT: []}
    for q in load_questions(evals / "questions.jsonl"):
        if q.in_scope:  # s and t were written with the rulebook at hand
            fields = {"id", "question", "expected_article_ids", "document"}
            group = RULEBOOK if q.id[0] in "st" else EVERYDAY
            groups[group].append(SearchQuestion(**q.model_dump(include=fields)))
    for line in (evals / "search_questions.jsonl").read_text(encoding="utf-8").splitlines():
        new = SearchQuestion.model_validate_json(line)
        groups[HELD_OUT if new.held_out else OPEN].append(new)
    return groups


def _rules(hits: Iterable[RetrievedChunk]) -> list[str]:
    """The articles of the results, each once, best first."""
    return list(dict.fromkeys(rule_of(h.chunk) for h in hits))


def look_up(
    question: SearchQuestion,
    search: Callable[[str], list[RetrievedChunk]],
    passages: Callable[[str, list[RetrievedChunk]], list[RetrievedChunk]],
) -> Result:
    hits, expected = search(question.question), question.expected_article_ids
    places = (n for n, a in enumerate(_rules(hits), start=1) if article_matches(a, expected))
    read = _rules(passages(question.question, hits))
    return Result(
        id=question.id,
        question=question.question,
        expected=expected,
        place=next(places, None),
        read=any(article_matches(a, expected) for a in read),
    )


def share_read(results: list[Result]) -> float:
    return sum(r.read for r in results) / len(results)


def render(found: Mapping[str, list[Result]]) -> str:
    def cell(results: list[Result], wanted: Callable[[Result], bool]) -> str:
        n = sum(map(wanted, results))
        return f"{n} / {len(results)} ({n / len(results):.0%})"

    def within(k: int) -> Callable[[Result], bool]:
        return lambda r: r.place is not None and r.place <= k

    lines = [
        "# Does the first search find the right rule?",
        "",
        "Written by `make eval-search`. No model is asked anything here: this is the search alone.",
        "",
        "| Questions in | First | In the first three | Among what the model reads |",
        "|---|---|---|---|",
    ]
    for group, results in found.items():
        cells = (cell(results, want) for want in (within(1), within(3), lambda r: r.read))
        lines.append(f"| {group} | {' | '.join(cells)} |")
    lines += ["", "## Not among what the model reads", ""]
    for group, results in found.items():
        if group == HELD_OUT:
            continue
        for r in results:
            if not r.read:
                where = f"place {r.place}" if r.place else "not found"
                lines.append(f"- `{r.id}` {r.question} ({', '.join(r.expected)}: {where})")
    lines += ["", f"Those of the group “{HELD_OUT}” are only counted, so that nobody fixes them"]
    lines += ["one by one and then believes the score."]
    return "\n".join(lines) + "\n"


def failures(found: Mapping[str, list[Result]], limits: Limits) -> list[str]:
    return [
        f"{group}: {share_read(found[group]):.0%} is below {least:.0%}"
        for group, least in limits.read.items()
        if share_read(found[group]) < least
    ]


def main(check: Path | None = None) -> None:
    from pitwall.answer.context import Context
    from pitwall.answer.service import Answerer
    from pitwall.config import get_settings
    from pitwall.retrieval import RetrievalComponents

    limits = Limits.model_validate_json(check.read_text()) if check else None
    settings = get_settings()
    parts = RetrievalComponents(settings)
    # the app's own way from a question to what the model reads; there is no model to read it
    answerer = Answerer(
        parts.build(settings.retrieval_setup),
        generator=None,
        k=settings.answer_k,
        context=Context(parts.chunks),
    )
    found = {
        group: [look_up(q, answerer.search, answerer.passages) for q in questions]
        for group, questions in load_groups().items()
    }
    page = render(found)
    PAGE.write_text(page, encoding="utf-8")
    print(page)
    if limits and (failed := failures(found, limits)):
        raise SystemExit("The search got worse. " + "; ".join(failed))
