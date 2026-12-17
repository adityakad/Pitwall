"""LLM judge for faithfulness: is every claim in the answer backed by the cited passages?"""

from typing import Protocol

from pitwall.answer.models import Usage
from pitwall.evals.records import JudgeVerdict

SYSTEM = """\
You grade answers about the FIA Formula 1 regulations for FAITHFULNESS to the cited passages.

An answer is faithful when every factual claim in it is stated in, or directly implied by, \
the passages. Judge only against the passages: a claim that is true in reality but absent \
from the passages is unsupported. Ignore style, wording and article-number formatting. \
Mentions of approved future changes are fine if a passage marked with that year says so.

Verdicts:
- "supported": every claim is backed by the passages.
- "partially_supported": the main claim is backed but some detail is not.
- "unsupported": the main claim is not backed, or contradicts the passages.
List each unsupported claim (empty list if none) and explain in one or two sentences.
"""


class Judge(Protocol):
    model: str

    def judge(
        self, question: str, answer: str, passages: list[str]
    ) -> tuple[JudgeVerdict, Usage]: ...


def build_judge_prompt(question: str, answer: str, passages: list[str]) -> str:
    body = "\n\n".join(f"[{n}] {p}" for n, p in enumerate(passages, start=1))
    return f"Cited passages:\n\n{body}\n\nQuestion: {question}\n\nAnswer to grade: {answer}"


class GeminiJudge:
    def __init__(self, api_key: str, model: str, max_output_tokens: int = 4096) -> None:
        from pitwall.answer.generator import GeminiJSON

        self.model = model
        self._call = GeminiJSON(api_key, model, max_output_tokens=max_output_tokens)

    def judge(self, question: str, answer: str, passages: list[str]) -> tuple[JudgeVerdict, Usage]:
        return self._call(SYSTEM, build_judge_prompt(question, answer, passages), JudgeVerdict)
