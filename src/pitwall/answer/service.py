"""Retrieve -> generate -> verify citations -> answer or refuse."""

from pitwall.answer.generator import Generator
from pitwall.answer.models import AskResponse, Citation
from pitwall.answer.prompt import SYSTEM, build_prompt
from pitwall.answer.verify import quote_in_text
from pitwall.retrieval.base import RetrievedChunk, Retriever

REFUSAL_NO_TEXT = (
    "I couldn't find anything in the 2026 F1 Sporting or Technical Regulations about this."
)
REFUSAL_UNSUPPORTED = "The regulation passages I found don't answer this, so I won't guess."


class Answerer:
    def __init__(
        self,
        retriever: Retriever,
        generator: Generator,
        k: int = 6,
        min_score: float | None = None,
    ) -> None:
        """`min_score`: refuse without calling the LLM if the best retrieval score is lower.
        Only meaningful for setups whose scores are comparable across queries (rerank)."""
        self.retriever = retriever
        self.generator = generator
        self.k = k
        self.min_score = min_score

    def ask(self, question: str) -> AskResponse:
        return self.answer(question, self.retriever.search(question, k=self.k))

    def answer(self, question: str, hits: list[RetrievedChunk]) -> AskResponse:
        """Answer from already-retrieved hits (lets evals score retrieval and answer together)."""
        hits = hits[: self.k]
        base = {"question": question, "retrieval_setup": self.retriever.name}
        if not hits or (self.min_score is not None and hits[0].score < self.min_score):
            return AskResponse(
                **base, answer=REFUSAL_NO_TEXT, refused=True, refusal_reason="no_relevant_text"
            )

        generation = self.generator.generate(SYSTEM, build_prompt(question, hits))
        llm = generation.answer
        if not llm.supported:
            return AskResponse(
                **base,
                answer=llm.answer or REFUSAL_UNSUPPORTED,
                refused=True,
                refusal_reason="not_supported",
                usage=generation.usage,
            )

        citations = verified_citations(llm.citations, hits)
        if not citations:
            return AskResponse(
                **base,
                answer=REFUSAL_UNSUPPORTED,
                refused=True,
                refusal_reason="unverified_citations",
                usage=generation.usage,
            )
        return AskResponse(
            **base,
            answer=llm.answer,
            refused=False,
            citations=citations,
            cited_article_ids=list(dict.fromkeys(c.article_id for c in citations)),
            usage=generation.usage,
        )


def verified_citations(llm_citations, hits: list[RetrievedChunk]) -> list[Citation]:
    """Keep citations that point at a real passage and quote it verbatim; drop duplicates."""
    out: list[Citation] = []
    seen: set[tuple[str, str]] = set()
    for cite in llm_citations:
        if not 1 <= cite.source <= len(hits):
            continue
        chunk = hits[cite.source - 1].chunk
        key = (chunk.chunk_id, cite.quote)
        if key in seen or not quote_in_text(cite.quote, chunk.text):
            continue
        seen.add(key)
        out.append(
            Citation(
                article_id=chunk.article_id,
                chunk_id=chunk.chunk_id,
                document=chunk.document,
                document_title=chunk.document_title,
                title=chunk.title,
                page=chunk.page_start,
                applies_from=chunk.applies_from,
                quote=cite.quote.strip(),
            )
        )
    return out


def make_answerer(retriever: Retriever, generator: Generator, settings) -> Answerer:
    """The score gate only makes sense for cross-encoder scores, which are comparable across
    queries; BM25 and RRF scores are not."""
    min_score = settings.refusal_min_score if retriever.name.endswith("_rerank") else None
    return Answerer(retriever, generator, k=settings.answer_k, min_score=min_score)
