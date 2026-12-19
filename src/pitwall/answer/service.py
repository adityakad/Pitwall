"""Retrieve -> generate -> verify citations -> answer or refuse."""

import json
import logging
from collections.abc import Mapping

from pitwall.answer.generator import Generation, Generator
from pitwall.answer.models import AskResponse, Citation
from pitwall.answer.prompt import SYSTEM, build_prompt
from pitwall.answer.verify import quote_in_text, repair_quote
from pitwall.pricing import estimate_cost
from pitwall.retrieval.base import RetrievedChunk, Retriever, summarize
from pitwall.tracing import Tracer, span

logger = logging.getLogger("pitwall.answer")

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
        tracer: Tracer | None = None,
        prices: Mapping[str, tuple[float, float]] | None = None,
    ) -> None:
        """`min_score`: refuse without calling the LLM if the best retrieval score is lower.
        Only meaningful for setups whose scores are comparable across queries (rerank).
        `prices`: per-1M-token overrides for the cost estimate (see pitwall.pricing)."""
        self.retriever = retriever
        self.generator = generator
        self.k = k
        self.min_score = min_score
        self.tracer = tracer or Tracer()
        self.prices = prices

    def ask(self, question: str) -> AskResponse:
        """One traced request: retrieval -> generation -> verification, then a log line."""
        setup = self.retriever.name
        with self.tracer.trace(
            "ask",
            input={"question": question},
            metadata={"retrieval_setup": setup, "k": self.k},
            tags=[setup],
        ) as req:
            with span("retrieval", as_type="retriever", input={"query": question}) as obs:
                hits = self.retriever.search(question, k=self.k)
                obs.update(output=summarize(hits), metadata={"setup": setup})
            response = self.answer(question, hits)
            req.update(
                output={
                    "answer": response.answer,
                    "refused": response.refused,
                    "refusal_reason": response.refusal_reason,
                    "cited_article_ids": response.cited_article_ids,
                },
                metadata={"cost_usd": response.usage.cost_usd if response.usage else 0.0},
            )
        response.latency_ms = req.timings_ms["ask"]
        response.timings_ms = {k: round(v, 1) for k, v in req.timings_ms.items() if k != "ask"}
        response.trace_id = req.trace_id
        log_request(response)
        return response

    def answer(self, question: str, hits: list[RetrievedChunk]) -> AskResponse:
        """Answer from already-retrieved hits (lets evals score retrieval and answer together)."""
        hits = hits[: self.k]
        base = {"question": question, "retrieval_setup": self.retriever.name}
        if not hits or (self.min_score is not None and hits[0].score < self.min_score):
            return AskResponse(
                **base, answer=REFUSAL_NO_TEXT, refused=True, refusal_reason="no_relevant_text"
            )

        generation = self._generate(build_prompt(question, hits))
        llm = generation.answer
        if not llm.supported:
            return AskResponse(
                **base,
                answer=llm.answer or REFUSAL_UNSUPPORTED,
                refused=True,
                refusal_reason="not_supported",
                usage=generation.usage,
            )

        with span("verify", input={"proposed": len(llm.citations)}) as obs:
            citations = verified_citations(llm.citations, hits)
            proposed = {c.quote.strip() for c in llm.citations}
            repaired = sum(c.quote not in proposed for c in citations)
            obs.update(output={"verified": len(citations), "repaired": repaired})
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

    def _generate(self, prompt: str) -> Generation:
        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
        with span(
            "generation", as_type="generation", model=self.generator.model, input=messages
        ) as obs:
            generation = self.generator.generate(SYSTEM, prompt)
            usage = generation.usage
            cost = estimate_cost(usage.model, usage.input_tokens, usage.output_tokens, self.prices)
            usage.cost_usd = cost.total if cost else None
            obs.update(
                output=generation.answer.model_dump(),
                usage_details={"input": usage.input_tokens, "output": usage.output_tokens},
                cost_details=cost.model_dump() if cost else None,
            )
        return generation


def log_request(response: AskResponse) -> None:
    """One JSON line per request: what it cost and where the time went (no question text)."""
    usage = response.usage
    logger.info(
        json.dumps(
            {
                "event": "ask",
                "setup": response.retrieval_setup,
                "refused": response.refused,
                "refusal_reason": response.refusal_reason,
                "latency_ms": round(response.latency_ms or 0.0, 1),
                "timings_ms": response.timings_ms,
                "model": usage.model if usage else None,
                "input_tokens": usage.input_tokens if usage else 0,
                "output_tokens": usage.output_tokens if usage else 0,
                "cost_usd": usage.cost_usd if usage else 0.0,
                "trace_id": response.trace_id,
            }
        )
    )


def verified_citations(llm_citations, hits: list[RetrievedChunk]) -> list[Citation]:
    """Keep citations that point at a real passage and quote it verbatim (or near-verbatim, then
    repaired to the passage's exact words); drop duplicates."""
    out: list[Citation] = []
    seen: set[tuple[str, str]] = set()
    for cite in llm_citations:
        if not 1 <= cite.source <= len(hits):
            continue
        chunk = hits[cite.source - 1].chunk
        if quote_in_text(cite.quote, chunk.text):
            quote = cite.quote.strip()
        elif repaired := repair_quote(cite.quote, chunk.text):
            quote = repaired  # near-miss copy: use the passage's own words
        else:
            continue
        key = (chunk.chunk_id, quote)
        if key in seen:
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
                quote=quote,
            )
        )
    return out


def make_answerer(
    retriever: Retriever, generator: Generator, settings, tracer: Tracer | None = None
) -> Answerer:
    """The score gate only makes sense for cross-encoder scores, which are comparable across
    queries; BM25 and RRF scores are not."""
    min_score = settings.refusal_min_score if retriever.name.endswith("_rerank") else None
    return Answerer(
        retriever,
        generator,
        k=settings.answer_k,
        min_score=min_score,
        tracer=tracer,
        prices=settings.model_prices,
    )
