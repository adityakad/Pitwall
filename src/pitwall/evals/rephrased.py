"""How well PitWall tells a question asked again in other words from a different question.

    make eval-rephrased      (no LLM calls)

`evals/same_question.jsonl` holds questions, each with ways to ask the same and with questions
that only look alike. Compared are the words (`pitwall.rephrased`), and the usual way: calling two
questions the same when their embeddings are similar enough. A miss costs one call to the model; a
mix-up gives a visitor the answer to another question.
"""

import json
from collections.abc import Callable, Iterable, Sequence
from itertools import product
from pathlib import Path

from pydantic import BaseModel

from pitwall.rephrased import meaning, same

PAIRS_PATH = Path("evals/same_question.jsonl")
PAGE_PATH = Path("web/data/rephrased.json")
SIMILARITIES = (0.80, 0.85, 0.90, 0.95, 0.97)
Pair = tuple[str, str]


class Wordings(BaseModel):
    question: str
    same: list[str]
    different: list[str]
    unseen: bool = False  # written after the rules in pitwall.rephrased, to test them once


def load_wordings(path: Path = PAIRS_PATH) -> list[Wordings]:
    return [Wordings.model_validate_json(line) for line in path.read_text().splitlines()]


def pairs(wordings: Iterable[Wordings]) -> tuple[list[Pair], list[Pair]]:
    """Pairs that ask the same, and pairs that don't: each wording against each near miss."""
    rows = list(wordings)
    alike = [(w.question, other) for w in rows for other in w.same]
    apart = [pair for w in rows for pair in product([w.question, *w.same], w.different)]
    return alike, apart


class Score(BaseModel):
    method: str
    recognised: int  # of the pairs that ask the same
    mixed_up: int  # of the pairs that don't


def score(
    method: str, alike: Sequence[Pair], apart: Sequence[Pair], judge: Callable[[str, str], bool]
) -> Score:
    return Score(
        method=method,
        recognised=sum(judge(*pair) for pair in alike),
        mixed_up=sum(judge(*pair) for pair in apart),
    )


def by_words(season: int) -> Callable[[str, str], bool]:
    return lambda a, b: same(meaning(a, season), meaning(b, season))


def by_meaning(
    wordings: Sequence[Wordings], embed: Callable[[str], Sequence[float]]
) -> Callable[[str, str], float]:
    questions = {q for w in wordings for q in [w.question, *w.same, *w.different]}
    vectors = {question: embed(question) for question in questions}
    # the vectors have length 1
    return lambda a, b: sum(x * y for x, y in zip(vectors[a], vectors[b], strict=True))


def measure(
    wordings: Sequence[Wordings], similarity: Callable[[str, str], float], season: int
) -> list[Score]:
    alike, apart = pairs(wordings)
    return [
        score("the words", alike, apart, by_words(season)),
        *(
            score(f"similarity {limit:.2f}", alike, apart, lambda a, b: similarity(a, b) >= limit)  # noqa: B023
            for limit in SIMILARITIES
        ),
    ]


def page(
    wordings: Sequence[Wordings], similarity: Callable[[str, str], float], season: int
) -> dict:
    """For the evals page: every pair with how similar its embeddings are, and which of those
    that ask the same are recognised by their words. Questions are given by their place."""
    alike, apart = pairs(wordings)
    questions = list(dict.fromkeys(q for pair in [*alike, *apart] for q in pair))
    place = {q: i for i, q in enumerate(questions)}
    agree = by_words(season)

    def row(a: str, b: str) -> tuple[int, int, float]:
        return place[a], place[b], round(similarity(a, b), 4)

    return {
        "questions": questions,
        "same": [row(*pair) for pair in alike],
        "different": [row(*pair) for pair in apart],
        "words": {
            "recognised": sum(agree(*pair) for pair in alike),
            "mixed_up": sum(agree(*pair) for pair in apart),
        },
    }


def main() -> None:
    from pitwall.config import get_settings
    from pitwall.retrieval import RetrievalComponents
    from pitwall.retrieval.seasons import Seasons

    wordings = load_wordings()
    components = RetrievalComponents(get_settings())
    season = Seasons(components.chunks).asked("")
    similarity = by_meaning(wordings, components.embedder.embed_query)
    alike, apart = pairs(wordings)
    print(f"{'':16} {'asks the same':>16} {'asks something else':>20}")
    for s in measure(wordings, similarity, season):
        print(f"{s.method:16} {s.recognised:>9} of {len(alike)} {s.mixed_up:>13} of {len(apart)}")
    PAGE_PATH.write_text(json.dumps(page(wordings, similarity, season), separators=(",", ":")))
    print(f"\n{PAGE_PATH}: {len(alike) + len(apart)} pairs")
    missed = [pair for pair in alike if not by_words(season)(*pair)]
    print("\nNot recognised:", *(json.dumps(pair) for pair in missed[:12]), sep="\n  ")
