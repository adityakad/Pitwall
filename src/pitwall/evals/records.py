from typing import Literal

from pydantic import BaseModel

from pitwall.answer.models import Citation, Usage


class JudgeVerdict(BaseModel):
    verdict: Literal["supported", "partially_supported", "unsupported"]
    unsupported_claims: list[str]
    explanation: str


class RetrievedRef(BaseModel):
    chunk_id: str
    article_id: str
    applies_from: int | None = None  # as in Chunk
    score: float


class EvalRecord(BaseModel):
    """One question run through one setup. Written to evals/runs/<setup>.jsonl."""

    id: str
    setup: str
    question: str
    in_scope: bool
    expected_article_ids: list[str]
    retrieved: list[RetrievedRef] = []
    hit_rank: int | None = None  # rank of first matching article in the top 5
    # Generation (None when run with --retrieval-only)
    refused: bool | None = None
    refusal_reason: str | None = None
    answer: str | None = None
    cited_article_ids: list[str] = []
    citations: list[Citation] = []
    citation_correct: bool | None = None
    usage: Usage | None = None
    latency_ms: float | None = None
    model: str | None = None
    prompt_sha: str | None = None  # of everything the answer model was sent
    second_look: list[str] | None = None  # searched for before refusing, as in AskResponse
    second_sha: str | None = None  # of everything the model was sent the second time
    dropped_claims: list[str] = []  # change claims the app took out of the answer
    dropped_quotes: list[str] = []  # quotes the app rejected
    false_changes: list[str] = []  # later years the answer names and nothing it cites backs
    # Judge (in-scope answered questions only)
    judge: JudgeVerdict | None = None
    judge_model: str | None = None
    judge_version: str | None = None
    # What the answer must state, and which of that it doesn't (None: not checked)
    must_say: list[str] = []
    left_out: list[str] | None = None
    facts_sha: str | None = None  # of the question, the answer, the facts and the judge
    error: str | None = None
