"""LLM judge for faithfulness: is every claim in the answer backed by the cited passages?"""

from typing import Protocol

from pitwall.answer.models import Usage
from pitwall.answer.prompt import (
    articles_named,
    format_passages,
    names_of_abbreviations,
    seasons_met,
    what_changed,
)
from pitwall.evals.records import JudgeVerdict
from pitwall.retrieval.base import RetrievedChunk

# Bump when the judge prompt or its inputs change, so cached verdicts are redone.
JUDGE_VERSION = "5"

SYSTEM = """\
You grade answers about the FIA Formula 1 regulations for FAITHFULNESS to the cited passages.

An answer is faithful when every factual claim in it is stated in, or directly implied by, \
the passages. Judge only against the passages: a claim that is true in reality but absent \
from the passages is unsupported. Ignore style, wording and article-number formatting.

Be strict about later years. A claim that a rule changes, or that a value differs in a later \
year, is backed only if an "APPROVED CHANGES" line or a passage approved for that year says \
exactly that. If a passage has "no approved change", "no change has been approved" is backed.

"Facts from the rulebook", if there are any, were checked against the whole rulebook and count \
like a passage. Where a passage can be read in two ways, they say which one is right.

Verdicts:
- "supported": every claim is backed by the passages.
- "partially_supported": the main claim is backed but some detail is not.
- "unsupported": the main claim is not backed, or contradicts the passages.
List each unsupported claim (empty list if none) and explain in one or two sentences.
"""


class Judge(Protocol):
    model: str

    def judge(
        self, question: str, answer: str, passages: list[RetrievedChunk]
    ) -> tuple[JudgeVerdict, Usage]: ...


def build_judge_prompt(question: str, answer: str, passages: list[RetrievedChunk]) -> str:
    """Same passage headers the answer model saw (article, page, current vs future change), and
    the facts it was told beside them: what an abbreviation stands for, what an article named in
    them is about, that a condition which only names the season is met, and what is different
    from the season before. Without them, answers that used these were marked down."""
    body = format_passages(passages)
    facts = [
        names_of_abbreviations(passages),
        articles_named(passages),
        *seasons_met(question, passages),
        *what_changed(question, passages),
    ]
    if told := "\n".join(filter(None, facts)):
        body += f"\n\nFacts from the rulebook:\n{told}"
    return f"Cited passages:\n\n{body}\n\nQuestion: {question}\n\nAnswer to grade: {answer}"


class GeminiJudge:
    def __init__(self, api_key: str, model: str, max_output_tokens: int = 4096) -> None:
        from pitwall.answer.generator import GeminiJSON

        self.model = model
        self._call = GeminiJSON(api_key, model, max_output_tokens=max_output_tokens)

    def judge(
        self, question: str, answer: str, passages: list[RetrievedChunk]
    ) -> tuple[JudgeVerdict, Usage]:
        return self._call(SYSTEM, build_judge_prompt(question, answer, passages), JudgeVerdict)
