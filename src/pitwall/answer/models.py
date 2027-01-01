from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pitwall.ingest.models import DeletedRule


class Turn(BaseModel):
    """One earlier message in a conversation, as the client shows it."""

    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    history: list[Turn] = Field(
        default_factory=list,
        max_length=20,
        description="Earlier turns, oldest first. Follow-ups ('and from 2027?') are rewritten "
        "into a standalone question before retrieval.",
    )
    fresh: bool = Field(
        default=False,
        description="Answer this very question, not one asked before that seems to mean the same.",
    )


class Citation(BaseModel):
    article_id: str = Field(description="e.g. 'B1.7.4' or 'Appendix C1'.")
    chunk_id: str
    entry_id: str = Field(
        default="", description="Id for the regulations browser, e.g. 'sporting:B1.6.2'."
    )
    document: str
    document_title: str
    title: str | None
    page: int = Field(description="1-based PDF page where the article starts.")
    applies_from: int | None = Field(
        default=None,
        description="Set when the quote isn't the rule in force: the first season it applies to.",
    )
    applies_until: int | None = Field(
        default=None, description="Last season the quoted text applies to, if a change ends it."
    )
    same_in: int | None = Field(
        default=None, description="Another season whose own rulebook has this rule word for word."
    )
    again_from: int | None = Field(
        default=None, description="The season from which this text, now over, is the rule again."
    )
    quote: str = Field(description="Verbatim snippet from the article supporting the answer.")
    table_heading: list[str] | None = Field(
        default=None,
        description="Column headings, when the quote is a table row ('| cell | cell |').",
    )

    @model_validator(mode="after")
    def _entry_from_chunk(self) -> "Citation":
        if not self.entry_id:  # records saved before entry ids existed
            self.entry_id = self.chunk_id.split("#", 1)[0]
        return self


class Usage(BaseModel):
    model: str
    input_tokens: int = 0
    output_tokens: int = Field(default=0, description="Includes thinking tokens.")
    cost_usd: float | None = Field(
        default=None,
        description="Estimated at paid-tier list prices (the free tier is billed $0).",
    )


def together(first: Usage, second: Usage) -> Usage:
    """What two calls used, under the second one's model."""
    costs = [u.cost_usd for u in (first, second) if u.cost_usd is not None]
    return second.model_copy(
        update={
            "input_tokens": first.input_tokens + second.input_tokens,
            "output_tokens": first.output_tokens + second.output_tokens,
            "cost_usd": sum(costs) if costs else None,
        }
    )


class ReadPassage(BaseModel):
    """An article the model was given to answer from, and how it got there."""

    entry_id: str
    article_id: str
    title: str | None
    document: str
    applies_from: int | None = None
    ranks: dict[str, int] = Field(
        default_factory=dict,
        description="Place in each search's list, best first: bm25 (words), vector (meaning), "
        "rrf (both together). A search that didn't list it is left out.",
    )
    scores: dict[str, float] = Field(default_factory=dict, description="Each search's own score.")
    added: str | None = Field(
        default=None,
        description="Set when it isn't here for its place in the results: 'named' (the question "
        "names it), 'related' (it adds to or limits one that was found), 'meaning' (it says what "
        "a term in one of them means), 'other_year' (that article's text for another season) or "
        "'section' (it stands next to one that was found, and was read in a second look).",
    )


class AskResponse(BaseModel):
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None = Field(
        default=None,
        description="no_relevant_text | not_supported | unverified_citations | deleted_rule",
    )
    deleted: DeletedRule | None = Field(
        default=None,
        description="Set when the question names a rule the FIA has crossed out in the PDF.",
    )
    citations: list[Citation] = Field(default_factory=list)
    cited_article_ids: list[str] = Field(default_factory=list)
    read_entry_ids: list[str] = Field(
        default_factory=list,
        description="Entries whose text the model was given, best match first (cited or not).",
    )
    read: list[ReadPassage] = Field(
        default_factory=list, description="The same entries, with how each was found."
    )
    search_terms: list[str] = Field(
        default_factory=list,
        description="The rulebook's words searched for besides the question's own.",
    )
    second_look: list[str] | None = Field(
        default=None,
        description="Set when the first articles held no answer and others were read before "
        "answering or refusing: what was searched for the second time, in the rulebook's words.",
    )
    dropped_claims: list[str] = Field(
        default_factory=list,
        description="Sentences taken out: they said a rule changes, and no cited rule says so.",
    )
    dropped_quotes: list[str] = Field(
        default_factory=list,
        description="Quotes the model gave that aren't in the regulations text it was shown.",
    )
    retrieval_setup: str
    usage: Usage | None = None
    latency_ms: float | None = None
    timings_ms: dict[str, float] = Field(
        default_factory=dict,
        description="Time per stage, e.g. retrieval, bm25, vector, rerank, generation, verify.",
    )
    standalone_question: str | None = Field(
        default=None,
        description="The follow-up rewritten as a standalone question, when history was given.",
    )
    condense_usage: Usage | None = Field(
        default=None, description="Tokens and cost of rewriting the follow-up."
    )
    trace_id: str | None = Field(default=None, description="Langfuse trace id, when tracing.")
    cached: bool = Field(default=False, description="Served from the answer cache (no LLM call).")
    same_as: str | None = Field(
        default=None,
        description="The question this answer was written for, when it is another one that asks "
        "the same. `fresh: true` in the request gets an answer of its own.",
    )
    prepared_on: date | None = Field(
        default=None,
        description="Set when the answer was written ahead of time, for a suggested question.",
    )
    share: str | None = Field(
        default=None,
        description="Signed copy of the answer for a link: GET /shared/{share} opens it.",
    )


# --- what the LLM must return (JSON schema enforced by the API) -------------------


class LLMCitation(BaseModel):
    source: int = Field(description="Number of the passage, e.g. 2 for PASSAGE 2.")
    quote: str = Field(description="Exact contiguous text copied from that passage.")


class LLMAnswer(BaseModel):
    notes: str = Field(
        default="",
        description="Written first, in under 60 words: each passage that bears on the question "
        "and what it contributes (a limit, an addition or exception to it, a later year).",
    )
    exceptions: list[str] = Field(
        default_factory=list,
        description="Written second: each exception, condition or different value that the "
        "passages give for what was asked, in under 20 words, with its article. Empty if there "
        "is none. Everything listed here must also be in the answer.",
    )
    supported: bool = Field(description="True only if the passages contain the answer.")
    direct: str = Field(
        default="",
        description='The shortest answer to exactly what was asked, in under 15 words: "Yes" or '
        '"No" and what it is about, or the amount, date, place or group of people asked for, '
        "as the passage prints it: never add amounts up.",
    )
    answer: str = Field(description="Starts with what `direct` says.")
    citations: list[LLMCitation]
