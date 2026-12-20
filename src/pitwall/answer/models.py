from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class Citation(BaseModel):
    article_id: str = Field(description="e.g. 'B1.7.4' or 'Appendix C1'.")
    chunk_id: str
    document: str
    document_title: str
    title: str | None
    page: int = Field(description="1-based PDF page where the article starts.")
    applies_from: int | None = Field(
        default=None, description="Set when the quote is an approved change for a future year."
    )
    quote: str = Field(description="Verbatim snippet from the article supporting the answer.")


class Usage(BaseModel):
    model: str
    input_tokens: int = 0
    output_tokens: int = Field(default=0, description="Includes thinking tokens.")
    cost_usd: float | None = Field(
        default=None,
        description="Estimated at paid-tier list prices (the free tier is billed $0).",
    )


class AskResponse(BaseModel):
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None = Field(
        default=None,
        description="no_relevant_text | not_supported | unverified_citations",
    )
    citations: list[Citation] = Field(default_factory=list)
    cited_article_ids: list[str] = Field(default_factory=list)
    retrieval_setup: str
    usage: Usage | None = None
    latency_ms: float | None = None
    timings_ms: dict[str, float] = Field(
        default_factory=dict,
        description="Time per stage, e.g. retrieval, bm25, vector, rerank, generation, verify.",
    )
    trace_id: str | None = Field(default=None, description="Langfuse trace id, when tracing.")
    cached: bool = Field(default=False, description="Served from the answer cache (no LLM call).")


# --- what the LLM must return (JSON schema enforced by the API) -------------------


class LLMCitation(BaseModel):
    source: int = Field(description="Number of the passage, e.g. 2 for [2].")
    quote: str = Field(description="Exact contiguous text copied from that passage.")


class LLMAnswer(BaseModel):
    supported: bool = Field(description="True only if the passages contain the answer.")
    answer: str
    citations: list[LLMCitation]
