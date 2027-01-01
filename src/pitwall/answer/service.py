"""Retrieve -> generate -> verify citations -> answer or refuse."""

import json
import logging
from collections.abc import Callable, Mapping, Sequence

from pitwall.answer.condense import Condenser, fallback_question
from pitwall.answer.context import (
    Context,
    check_references,
    drop_unbacked_changes,
    finish_lists,
    keep_the_limit,
    mend_unless,
    name_abbreviations,
    name_articles,
    name_versions,
    only_quoted,
    quote_marks,
    read_out_rows,
    right_numbers,
    say_once,
    tell_everyone,
    tell_extra_first,
)
from pitwall.answer.generator import Generation, Generator
from pitwall.answer.models import AskResponse, Citation, ReadPassage, Turn, Usage, together
from pitwall.answer.prompt import (
    SYSTEM,
    build_prompt,
    conditions_met,
    prompt_sha,
    system_prompt,
)
from pitwall.answer.verify import (
    as_abbreviated,
    list_quote,
    quote_in_text,
    quotes_in_note,
    repair_quote,
    table_row,
)
from pitwall.answer.wording import Wording, in_rulebook_words
from pitwall.ingest.changes import family_of
from pitwall.ingest.deleted import asked_about, load_deleted
from pitwall.ingest.models import Chunk, DeletedRule
from pitwall.library import entry_id
from pitwall.pricing import estimate_cost
from pitwall.retrieval.base import RetrievedChunk, Retriever, summarize
from pitwall.retrieval.hybrid import merge_searches
from pitwall.retrieval.seasons import asks_about_the_past, years_asked
from pitwall.tracing import Tracer, span

logger = logging.getLogger("pitwall.answer")

REFUSAL_NO_TEXT = "I couldn't find anything in the F1 regulations about this."
REFUSAL_UNSUPPORTED = "The regulation passages I found don't answer this, so I won't guess."

REACH = 2  # results looked at, for each one that the model reads
WIDE_REACH = 50  # results of each search, for a second look

# Progress callback: (event, data). Used by the streaming endpoint; a no-op otherwise.
Events = Callable[[str, dict], None]


def _ignore(event: str, data: dict) -> None:
    pass


class Answerer:
    def __init__(
        self,
        retriever: Retriever,
        generator: Generator,
        k: int = 6,
        min_score: float | None = None,
        tracer: Tracer | None = None,
        prices: Mapping[str, tuple[float, float]] | None = None,
        condenser: Condenser | None = None,
        context: Context | None = None,
        deleted: Sequence[DeletedRule] = (),
        wording: Wording | None = None,
    ) -> None:
        """`min_score`: refuse without calling the LLM if the best retrieval score is lower.
        Only meaningful for setups whose scores are comparable across queries (rerank).
        `prices`: per-1M-token overrides for the cost estimate (see pitwall.pricing).
        `condenser`: rewrites follow-ups into standalone questions (else a simple fallback).
        `context`: adds neighbouring articles and other years' versions to what was found.
        `deleted`: rules the FIA has crossed out, to say so when someone asks about one.
        `wording`: says what to search for before a question is refused (else it is refused at
        once)."""
        self.retriever = retriever
        self.generator = generator
        self.k = k
        self.min_score = min_score
        self.tracer = tracer or Tracer()
        self.prices = prices
        self.condenser = condenser
        self.context = context or Context()
        now, before = self.context.now, self.context.before
        self.system = system_prompt(now, before) if now else SYSTEM
        self.deleted = deleted
        self.wording = wording

    def search(self, question: str) -> list[RetrievedChunk]:
        """The results for a question, best first: many more than the model reads at first."""
        return self.retriever.search(question, k=WIDE_REACH)

    def passages(self, question: str, hits: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """What the model reads: the best k articles, those that build on them, what their terms
        mean and other years' versions. And, if it asks what follows from something a driver did,
        the rule on that and the penalties for it. More than k results are looked at, because some
        of the best can be parts of one article, and one further down can build on the best."""
        past = asks_about_the_past(question, self.context.now)
        found = self.context.complete(hits[: REACH * self.k], self.k, past)
        return self.context.with_the_rule(question, found)

    def look_again(
        self, question: str, hits: list[RetrievedChunk], searches: Sequence[str]
    ) -> list[RetrievedChunk]:
        """What the model reads when its first passages held no answer: the best of the first
        search and of `searches`, which are in the rulebook's words, and the sections these are
        from. People ask whether teams can "fix" a car under a "red flag"; the rule is about
        "work" during a "suspension"."""
        now = self.context.now
        year = max(years_asked(question, now), default=now)
        said = [f"{words} in {year}" if year != now else words for words in searches]
        found = merge_searches([hits, *(self.retriever.search(s, k=WIDE_REACH) for s in said)])
        read = self.passages(question, found)
        return read + self.context.around(found, read, year)

    def second_fingerprint(self, question: str, passages: list[RetrievedChunk]) -> str:
        """As `fingerprint`, for a second look: it also changes with how the searches are made."""
        how = f"{self.wording.model}\n{self.wording.system}\n{self.system}"
        return prompt_sha(question, passages, self.generator.thinking, how)

    def fingerprint(self, question: str, passages: list[RetrievedChunk]) -> str:
        """Changes with anything that could change the answer to these passages."""
        return prompt_sha(question, passages, self.generator.thinking, self.system)

    def ask(
        self, question: str, history: Sequence[Turn] = (), on_event: Events | None = None
    ) -> AskResponse:
        """One traced request: [condense follow-up] -> retrieval -> generation -> verification,
        then a log line. `on_event` receives progress events as each stage starts."""
        emit = on_event or _ignore
        setup = self.retriever.name
        with self.tracer.trace(
            "ask",
            input={"question": question, "history_turns": len(history)},
            metadata={"retrieval_setup": setup, "k": self.k},
            tags=[setup, "follow-up"] if history else [setup],
        ) as req:
            query, condense_usage = question, None
            if history:
                emit("stage", {"stage": "condensing"})
                query, condense_usage = self._condense(list(history), question)
                emit("rewritten", {"question": query})
            emit("stage", {"stage": "retrieving"})
            with span("retrieval", as_type="retriever", input={"query": query}) as obs:
                hits = self.search(query)
                obs.update(output=summarize(hits), metadata={"setup": setup})
            emit("sources", {"passages": [passage_summary(h) for h in self.passages(query, hits)]})
            response = self.answer(query, hits, on_event=emit)
            response.question = question
            self.explain(response, query, hits)
            if history:
                response.standalone_question = query
                response.condense_usage = condense_usage
            req.update(
                output={
                    "answer": response.answer,
                    "refused": response.refused,
                    "refusal_reason": response.refusal_reason,
                    "cited_article_ids": response.cited_article_ids,
                    "standalone_question": response.standalone_question,
                    "second_look": response.second_look,
                },
                metadata={"cost_usd": total_cost(response)},
            )
            # filtering on anything but "answered" lists what people ask that PitWall can't answer
            req.label("outcome", response.refusal_reason or "answered")
        response.latency_ms = req.timings_ms["ask"]
        response.timings_ms = {k: round(v, 1) for k, v in req.timings_ms.items() if k != "ask"}
        response.trace_id = req.trace_id
        log_request(response)
        return response

    def explain(self, response: AskResponse, query: str, hits: list[RetrievedChunk]) -> None:
        """Adds what the model read and how each article was found: its place in the word search,
        the meaning search and both together."""
        if response.second_look is None:  # else that is there already
            self._say_what_was_read(response, self.passages(query, hits))
        added_terms = getattr(self.retriever, "added_terms", None)  # with the glossary only
        response.search_terms = added_terms(query) if added_terms else []

    def _say_what_was_read(self, response: AskResponse, passages: list[RetrievedChunk]) -> None:
        read: dict[str, ReadPassage] = {}
        for hit in passages:
            c = hit.chunk
            read.setdefault(  # the best part of an article that is stored in several
                entry_id(c),
                ReadPassage(
                    entry_id=entry_id(c),
                    article_id=c.article_id,
                    title=c.title,
                    document=c.document,
                    applies_from=c.applies_from,
                    ranks=hit.ranks,
                    scores={stage: round(score, 4) for stage, score in hit.scores.items()},
                    added=hit.added,
                ),
            )
        response.read = list(read.values())
        response.read_entry_ids = list(read)

    def _condense(self, history: list[Turn], question: str) -> tuple[str, Usage | None]:
        if self.condenser is None:
            return fallback_question(history, question), None
        with span(
            "condense",
            as_type="generation",
            model=self.condenser.model,
            input={"turns": len(history), "question": question},
        ) as obs:
            try:
                query, usage = self.condenser.condense(history, question)
            except Exception as exc:  # a failed rewrite shouldn't fail the request
                logger.warning("condense failed (%s); using fallback", type(exc).__name__)
                query = fallback_question(history, question)
                obs.update(output={"question": query, "fallback": True})
                return query, None
            cost = estimate_cost(usage.model, usage.input_tokens, usage.output_tokens, self.prices)
            usage.cost_usd = cost.total if cost else None
            obs.update(
                output={"question": query},
                usage_details={"input": usage.input_tokens, "output": usage.output_tokens},
                cost_details=cost.model_dump() if cost else None,
            )
        return query, usage

    def answer(
        self, question: str, hits: list[RetrievedChunk], on_event: Events | None = None
    ) -> AskResponse:
        """Answer from already-retrieved hits (lets evals score retrieval and answer together).
        The model never sees crossed-out text. If it finds no answer and the question names a
        deleted rule, that is the reason, and more use than "the rules don't cover this"."""
        response = self._answer(question, hits, on_event or _ignore)
        response.deleted = asked_about(question, self.deleted)
        if response.refused and response.deleted:
            response.answer = say_deleted(response.deleted)
            response.refusal_reason = "deleted_rule"
        return response

    def _answer(self, question: str, hits: list[RetrievedChunk], emit: Events) -> AskResponse:
        passages = self.passages(question, hits)
        if not passages or (self.min_score is not None and passages[0].score < self.min_score):
            return AskResponse(
                question=question,
                retrieval_setup=self.retriever.name,
                answer=REFUSAL_NO_TEXT,
                refused=True,
                refusal_reason="no_relevant_text",
            )
        response = self._read(question, passages, emit)
        if not response.refused or self.wording is None or asked_about(question, self.deleted):
            return response
        return self._second_look(question, hits, response, emit)

    def _second_look(
        self, question: str, hits: list[RetrievedChunk], first: AskResponse, emit: Events
    ) -> AskResponse:
        """Most questions that were refused although the rules do answer them had the wrong
        articles in front of the model, not a wrong model. So before a refusal the search is made
        again, in the rulebook's words. What is found is read and checked as strictly as before."""
        emit("stage", {"stage": "searching_again"})
        searches, usage = in_rulebook_words(self.wording, question, self.prices)
        with span("second_look", as_type="retriever", input={"queries": searches}) as obs:
            passages = self.look_again(question, hits, searches)
            obs.update(output=summarize(passages, len(passages)))
        emit("sources", {"passages": [passage_summary(h) for h in passages]})
        try:
            second = self._read(question, passages, emit)
        except Exception as exc:  # out of quota, say: then the first reading stands
            logger.warning("no second look: %s", type(exc).__name__)
            return first
        for used in (usage, first.usage):
            if used and second.usage:
                second.usage = together(used, second.usage)
        second.second_look = searches
        self._say_what_was_read(second, passages)
        return second

    def _read(self, question: str, hits: list[RetrievedChunk], emit: Events) -> AskResponse:
        """One reading of these passages, with its quotes checked."""
        base = {"question": question, "retrieval_setup": self.retriever.name}
        emit("stage", {"stage": "generating"})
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

        emit("stage", {"stage": "verifying"})
        with span("verify", input={"proposed": len(llm.citations)}) as obs:
            citations, dropped_quotes = verified_citations(llm.citations, hits)
            proposed = {c.quote.strip() for c in llm.citations}
            repaired = sum(c.quote not in proposed for c in citations)
            by_id = {h.chunk.chunk_id: h.chunk for h in hits}
            text, dropped = drop_unbacked_changes(
                llm.answer, [by_id[c.chunk_id] for c in citations]
            )
            text = name_abbreviations(quote_marks(read_out_rows(text)), hits)
            text = check_references(text, list(by_id.values()))
            quotes = [(by_id[c.chunk_id], c.quote) for c in citations]
            text = mend_unless(text, list(by_id.values()))
            text = right_numbers(text, quotes, list(by_id.values()))
            text = only_quoted(text, {c.article_id for c in citations})
            cited = [by_id[c.chunk_id] for c in citations]
            text = say_once(name_versions(name_articles(text, cited), cited))
            text = tell_extra_first(text, cited)
            text = tell_everyone(
                text, [year for rule, _, year in conditions_met(question, hits) if rule in cited]
            )
            text = finish_lists(keep_the_limit(text, [c.quote for c in citations]), cited)
            obs.update(
                output={
                    "verified": len(citations),
                    "repaired": repaired,
                    "dropped_claims": dropped,
                    "dropped_quotes": dropped_quotes,
                }
            )
        if not citations or not text:
            return AskResponse(
                **base,
                answer=REFUSAL_UNSUPPORTED,
                refused=True,
                refusal_reason="unverified_citations",
                dropped_claims=dropped,
                dropped_quotes=dropped_quotes,
                usage=generation.usage,
            )
        return AskResponse(
            **base,
            answer=text,
            refused=False,
            dropped_claims=dropped,
            dropped_quotes=dropped_quotes,
            citations=citations,
            cited_article_ids=list(dict.fromkeys(c.article_id for c in citations)),
            usage=generation.usage,
        )

    def _generate(self, prompt: str) -> Generation:
        messages = [
            {"role": "system", "content": self.system},
            {"role": "user", "content": prompt},
        ]
        with span(
            "generation", as_type="generation", model=self.generator.model, input=messages
        ) as obs:
            generation = self.generator.generate(self.system, prompt)
            usage = generation.usage
            cost = estimate_cost(usage.model, usage.input_tokens, usage.output_tokens, self.prices)
            usage.cost_usd = cost.total if cost else None
            obs.update(
                model=usage.model,  # the second model's name when it stood in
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
                "cost_usd": total_cost(response),
                "follow_up": response.standalone_question is not None,
                "second_look": response.second_look is not None,
                "trace_id": response.trace_id,
            }
        )
    )


def total_cost(response: AskResponse) -> float | None:
    """Answer plus follow-up rewrite; None if the answer's model has no known price."""
    extra = (response.condense_usage.cost_usd if response.condense_usage else 0.0) or 0.0
    if response.usage is None:  # refused before the LLM call
        return extra
    if response.usage.cost_usd is None:
        return None
    return round(response.usage.cost_usd + extra, 8)


def say_deleted(rule: DeletedRule) -> str:
    number = f" Its number now belongs to “{rule.number_now}”." if rule.number_now else ""
    book = f"{rule.season} " if rule.season else ""
    return (
        f"The FIA has deleted the “{rule.title}” rule, so it no longer applies. {rule.issue} of "
        f"the {book}{rule.document.capitalize()} Regulations still shows it on page {rule.page}, "
        f"as Art. {rule.article_id}, with a line through it.{number}"
    )


def passage_summary(hit: RetrievedChunk) -> dict:
    """What the client can show while the answer is generated: which articles were found."""
    c = hit.chunk
    return {
        "entry_id": entry_id(c),
        "article_id": c.article_id,
        "title": c.title,
        "document": c.document,
        "page": c.page_start,
        "applies_from": c.applies_from,
    }


def quoted_passage(quote: str, source: int, hits: list[RetrievedChunk]) -> Chunk:
    """The passage a quote is from. Usually the one the model named; when the words are in
    another version of that article instead, or in one other passage only, it is that one."""
    named = hits[source - 1].chunk
    if quote_in_text(quote, named.text) or table_row(quote, named.text):
        return named
    others = [h.chunk for h in hits if quote_in_text(quote, h.chunk.text)]
    versions = [c for c in others if family_of(c) == family_of(named)]
    if versions:
        return versions[0]
    return others[0] if len(others) == 1 else named


def verify(
    quote: str, source: int, hits: list[RetrievedChunk]
) -> tuple[Chunk, str, list[str] | None] | None:
    """(passage, its exact words, column headings if they are a table row), or None if the quote
    isn't in what the model read."""
    if not any(quote_in_text(quote, h.chunk.text) for h in hits):
        quote = as_abbreviated(quote, {k: v for h in hits for k, v in h.abbreviations.items()})
    chunk = quoted_passage(quote, source, hits)
    if row := table_row(quote, chunk.text):
        return chunk, row[1], row[0]
    if quote_in_text(quote, chunk.text):
        return chunk, quote.strip(), None
    # near-miss copy: use the passage's own words
    words = list_quote(quote, chunk.text) or repair_quote(quote, chunk.text)
    return (chunk, words, None) if words else None


def verified_citations(
    llm_citations, hits: list[RetrievedChunk]
) -> tuple[list[Citation], list[str]]:
    """Keep citations that point at a real passage and quote it verbatim (or near-verbatim, then
    repaired to the passage's exact words); drop duplicates. A quote of a note about a change
    counts for the rule's words in it. Also returns the rejected quotes."""
    out: list[Citation] = []
    rejected: list[str] = []
    seen: set[tuple[str, str]] = set()
    for cite in llm_citations:
        if not 1 <= cite.source <= len(hits):
            rejected.append(cite.quote)
            continue
        quotes = quotes_in_note(cite.quote) or [cite.quote]
        found = [match for quote in quotes if (match := verify(quote, cite.source, hits))]
        if not found:
            rejected.append(cite.quote)
        for chunk, quote, heading in found:
            key = (chunk.chunk_id, quote)
            if key in seen:
                continue
            seen.add(key)
            out.append(
                Citation(
                    article_id=chunk.article_id,
                    chunk_id=chunk.chunk_id,
                    entry_id=entry_id(chunk),
                    document=chunk.document,
                    document_title=chunk.document_title,
                    title=chunk.title,
                    page=chunk.page_start,
                    applies_from=chunk.applies_from,
                    applies_until=chunk.applies_until,
                    same_in=chunk.same_in,
                    again_from=chunk.again_from,
                    quote=quote,
                    table_heading=heading,
                )
            )
    return out, rejected


def make_answerer(
    retriever: Retriever,
    generator: Generator,
    settings,
    tracer: Tracer | None = None,
    condenser: Condenser | None = None,
    context: Context | None = None,
    wording: Wording | None = None,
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
        condenser=condenser,
        context=context,
        deleted=load_deleted(settings.deleted_path),
        wording=wording,
    )
