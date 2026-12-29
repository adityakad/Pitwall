"""An incident in everyday words -> the rule that decides it, and its penalty, each with a quote.

What the model says is only a proposal. Shown are: rules with a quote that is word for word in the
regulations, and penalties with a quote that names them, from the rule that was broken or one that
belongs to it. A verdict that is left without any rule is not given.
"""

import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import lru_cache
from typing import Literal, Protocol

from pydantic import BaseModel

from pitwall.answer.context import (
    Context,
    check_references,
    mend_unless,
    mentions,
    name_abbreviations,
    name_articles,
    read_out_rows,
    right_numbers,
)
from pitwall.answer.generator import GeminiJSON
from pitwall.answer.incidents import phrases_for, usual_rules
from pitwall.answer.models import Citation, ReadPassage, Usage
from pitwall.answer.penalties import (
    Powers,
    Session,
    belongs_to_another_letter,
    penalties_in,
)
from pitwall.answer.service import passage_summary, verified_citations
from pitwall.ingest.changes import family_of
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id
from pitwall.pricing import estimate_cost
from pitwall.retrieval.base import RetrievedChunk, Retriever, summarize
from pitwall.retrieval.seasons import Seasons, in_force
from pitwall.stewards.models import (
    GeneralPenalties,
    ListedPenalty,
    LLMVerdict,
    OpenFact,
    Penalty,
    Verdict,
    When,
)
from pitwall.stewards.prompt import ask_again, build_prompt, prompt_sha, system_prompt
from pitwall.stewards.wording import SYSTEM, Wording
from pitwall.tracing import Tracer, span

logger = logging.getLogger("pitwall.stewards")

NOT_FOUND = "I found no rule about this in the F1 regulations."
UNCONFIRMED = (
    "I found rules that may be about this, but couldn't confirm the words that decide it, so I "
    "won't say."
)

LOOKED_AT = 100  # results that a rule's penalty is looked for in
REACH = 12  # results that the best rules come from
BEST = 3  # results whose references and penalties are read too
MAX_USUAL = 3
LEAST_FOUND = 4  # places for what the search finds, next to the usual rules
MAX_NAMED = 2
MAX_PENALTIES = 2
LONGEST_LIST = 10_000  # characters; of a longer one, only the best part is read
WORDED = 2  # best articles of a search in the rulebook's words, read if they aren't yet
MAX_OPEN = 2

Events = Callable[[str, dict], None]


class Draft(BaseModel):
    answer: LLMVerdict
    usage: Usage


class Drafter(Protocol):
    """Like `pitwall.answer.generator.Generator`, so `FallbackGenerator` works for both."""

    model: str
    thinking: str

    def generate(self, system: str, prompt: str) -> Draft: ...


class GeminiDrafter:
    def __init__(
        self,
        api_key: str,
        model: str,
        thinking: str = "",
        max_output_tokens: int = 4096,
        attempts: int = 4,
    ) -> None:
        self.model, self.thinking = model, thinking
        self._call = GeminiJSON(api_key, model, thinking, max_output_tokens, attempts)

    def generate(self, system: str, prompt: str) -> Draft:
        answer, usage = self._call(system, prompt, LLMVerdict)
        return Draft(answer=answer, usage=usage)


_LISTED_IN = re.compile(r"\blisted\s+in\s+(Appendix [A-F]\d+)")


def _once(chunk: Chunk) -> str:
    """What is read only once: an article, but each part of a list."""
    return chunk.chunk_id if chunk.article_id.startswith("Appendix ") else family_of(chunk)


def _ignore(event: str, data: dict) -> None:
    pass


class Stewards:
    def __init__(
        self,
        retriever: Retriever,
        drafter: Drafter,
        chunks: Iterable[Chunk],
        context: Context | None = None,
        k: int = 6,
        tracer: Tracer | None = None,
        prices: Mapping[str, tuple[float, float]] | None = None,
        wording: Wording | None = None,
    ) -> None:
        self.retriever, self.drafter, self.k = retriever, drafter, k
        self.wording = wording
        self.tracer = tracer or Tracer()
        self.prices = prices
        chunks = list(chunks)
        self._context = context or Context(chunks)
        self._seasons = Seasons(chunks)
        self._chunks = chunks
        self._words = frozenset(re.findall(r"[a-z]+", " ".join(c.text.lower() for c in chunks)))
        self.powers = lru_cache(maxsize=4)(lambda year: Powers(chunks, year))
        self._usual = lru_cache(maxsize=4)(
            lambda year: usual_rules(c for c in chunks if in_force(c, year))
        )

    def season(self, incident: str) -> int:
        """Incidents are judged by the rules in force, unless another season is named."""
        return self._seasons.asked(incident)

    # --- what the model reads ---------------------------------------------------------

    def search(
        self, words: str, year: int | None = None, k: int = LOOKED_AT
    ) -> list[RetrievedChunk]:
        year = year or self.season(words)
        return [h for h in self.retriever.search(words, k=k) if in_force(h.chunk, year)]

    def passages(
        self,
        incident: str,
        hits: Sequence[RetrievedChunk],
        worded: Sequence[Sequence[RetrievedChunk]] = (),
    ) -> list[RetrievedChunk]:
        """The rule on a usual incident, the best articles found, in the visitor's words and in the
        rulebook's (`worded`), those they send the reader to, those that name a penalty for them,
        and the short rules on driving that apply to every incident on the track."""
        year = self.season(incident)
        rules = self._usual(year)
        usual = [rules[phrase] for phrase in phrases_for(incident) if phrase in rules][:MAX_USUAL]
        read = [self._with_names(chunk, "named") for chunk in usual]
        have = {family_of(h.chunk) for h in read}
        others = [h for h in hits if family_of(h.chunk) not in have]
        found = self._context.complete(others[:REACH], max(self.k - len(read), LEAST_FOUND))
        read += [h for h in found if in_force(h.chunk, year) and family_of(h.chunk) not in have]
        best = [h.chunk for h in read[:BEST]]
        for more in worded:
            have |= {family_of(h.chunk) for h in read}
            new = [h for h in more[:WORDED] if family_of(h.chunk) not in have]
            found = self._context.complete(new, len(new)) if new else []
            read += [h for h in found if in_force(h.chunk, year) and family_of(h.chunk) not in have]
            best += [h.chunk for h in new[:1]]
        have |= {_once(h.chunk) for h in read}

        def add(more: Iterable[Chunk], most: int) -> None:
            for chunk in more:
                if most == 0:
                    return
                if _once(chunk) not in have:
                    have.add(_once(chunk))
                    read.append(self._with_names(chunk, "related"))
                    most -= 1

        rest = [h.chunk for h in (*hits, *(h for more in worded for h in more))]
        add((c for c in rest if any(mentions(b.text, c.article_id) for b in best)), MAX_NAMED)
        add((c for c in rest if penalties_in(c.text) and _punishes(c, best)), MAX_PENALTIES)
        for parts in self._lists([h.chunk for h in read], year):
            # what is described is on the list or it isn't: one part of it won't do
            short = sum(len(c.text) for c in parts) <= LONGEST_LIST
            ranked = [c for c in rest if c in parts]
            add(parts if short else ranked, len(parts) if short else 1)
        add(self.powers(year).standing, len(self.powers(year).standing))
        return read

    def _lists(self, rules: Iterable[Chunk], year: int) -> list[list[Chunk]]:
        """The lists that these rules send the reader to, each with all its parts: "with the
        exceptions of work listed in Appendix B2"."""
        named = dict.fromkeys(name for rule in rules for name in _LISTED_IN.findall(rule.text))
        return [
            [c for c in self._chunks if c.article_id == name and in_force(c, year)]
            for name in named
        ]

    def _with_names(self, chunk: Chunk, why: Literal["named", "related"]) -> RetrievedChunk:
        """Its whole article, with the meaning of its abbreviations, as for one that was found."""
        hit = RetrievedChunk(chunk=chunk, score=0.0, added=why)
        return self._context.complete([hit], 1)[0]

    def fingerprint(self, incident: str, passages: Sequence[RetrievedChunk]) -> str:
        """Changes with anything that could change the verdict, given the passages that are found
        without a model."""
        words = f"{self.wording.model}\n{SYSTEM}" if self.wording else ""
        year = self.season(incident)
        return prompt_sha(incident, passages, f"{self.drafter.thinking}\n{words}", year)

    # --- the verdict ------------------------------------------------------------------

    def judge(self, incident: str, on_event: Events | None = None) -> Verdict:
        """One traced request: search -> model -> checks."""
        emit = on_event or _ignore
        setup = self.retriever.name
        with self.tracer.trace(
            "verdict",
            input={"incident": incident},
            metadata={"retrieval_setup": setup, "k": self.k},
            tags=[setup, "incident"],
        ) as req:
            emit("stage", {"stage": "retrieving"})
            with span("retrieval", as_type="retriever", input={"query": incident}) as obs:
                hits = self.search(incident)
                obs.update(output=summarize(hits), metadata={"setup": setup})
            searches, usage = self._searches(incident)
            worded = [self.search(words, self.season(incident), REACH) for words in searches]
            passages = self.passages(incident, hits, worded)
            emit("sources", {"passages": [passage_summary(h) for h in passages]})
            emit("stage", {"stage": "generating"})
            system = system_prompt(self.season(incident))
            prompt = build_prompt(incident, passages)
            draft = self._generate(system, prompt)
            if usage:
                draft.usage = _both(usage, draft.usage)
            emit("stage", {"stage": "verifying"})
            verdict = self._checked(incident, draft, passages)
            if missing := _quotes_missed(draft.answer, verdict, passages):
                # the right rule, with a few words left out in the middle: worth a second try
                emit("stage", {"stage": "generating"})
                second = self._generate(system, ask_again(prompt, missing))
                emit("stage", {"stage": "verifying"})
                better = self._checked(incident, second, passages)
                if not _quotes_missed(second.answer, better, passages):
                    verdict = better
                draft.usage = _both(draft.usage, second.usage)
            verdict.usage = draft.usage
            verdict.read, verdict.searches = _read(passages), searches
            req.update(
                output={
                    "outcome": verdict.outcome,
                    "reason": verdict.reason,
                    "rules": list(dict.fromkeys(c.entry_id for c in verdict.rules)),
                    "penalties": [p.kinds for p in verdict.penalties],
                },
                metadata={"cost_usd": draft.usage.cost_usd},
            )
            req.label("outcome", verdict.outcome)
        verdict.latency_ms = req.timings_ms["verdict"]
        verdict.timings_ms = {k: round(v, 1) for k, v in req.timings_ms.items() if k != "verdict"}
        verdict.trace_id = req.trace_id
        _log(verdict, setup)
        return verdict

    def _searches(self, incident: str) -> tuple[list[str], Usage | None]:
        """What to search for in the rulebook's words. A help, so its failure is no failure."""
        if self.wording is None:
            return [], None
        try:
            model = self.wording.model
            with span("wording", as_type="generation", model=model, input=incident) as obs:
                searches, usage = self.wording.searches(incident)
                self._account(obs, usage, searches)
        except Exception as exc:  # the visitor's own words have to do
            logger.warning("no searches in the rulebook's words: %s", type(exc).__name__)
            return [], None
        return searches, usage

    def _checked(self, incident: str, draft: Draft, passages: list[RetrievedChunk]) -> Verdict:
        with span("verify", input={"proposed": len(draft.answer.rules)}) as obs:
            verdict = self.check(incident, draft.answer, passages)
            obs.update(output={"dropped_quotes": verdict.dropped_quotes})
        return verdict

    def _generate(self, system: str, prompt: str) -> Draft:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        with span(
            "generation", as_type="generation", model=self.drafter.model, input=messages
        ) as obs:
            draft = self.drafter.generate(system, prompt)
            self._account(obs, draft.usage, draft.answer.model_dump())
        return draft

    def _account(self, obs, usage: Usage, output: object) -> None:
        cost = estimate_cost(usage.model, usage.input_tokens, usage.output_tokens, self.prices)
        usage.cost_usd = cost.total if cost else None
        obs.update(
            model=usage.model,
            output=output,
            usage_details={"input": usage.input_tokens, "output": usage.output_tokens},
            cost_details=cost.model_dump() if cost else None,
        )

    def check(self, incident: str, llm: LLMVerdict, hits: list[RetrievedChunk]) -> Verdict:
        """What can be shown of the model's proposal."""
        year = self.season(incident)
        rules, dropped = verified_citations(llm.rules, hits)
        verdict = Verdict(
            incident=incident,
            season=year,
            outcome=llm.outcome,
            reason=NOT_FOUND,
            when=llm.when,
            rules=rules,
            dropped_quotes=dropped,
        )
        if llm.outcome != "not_covered" and not rules:
            verdict.outcome, verdict.reason = "not_covered", UNCONFIRMED
            return verdict
        if llm.outcome in ("against", "depends"):
            verdict.penalties, more = self._penalties(year, llm, rules, hits)
            verdict.dropped_quotes += more
            if not verdict.penalties:
                verdict.general = general_penalties(self.powers(year), llm.when, rules)
            verdict.discretion = discretion(self.powers(year), rules)
        verdict.open = _open_facts(llm)
        named = {kind for p in verdict.penalties for kind in p.kinds}
        # "ignores a drive-through": then the rule on serving one can't be told without naming it
        ruled = {h.chunk.chunk_id: h.chunk.text for h in hits}
        about = {kind for c in rules for kind in penalties_in(ruled[c.chunk_id])}
        named |= about & set(penalties_in(incident))
        verdict.reason = self._reason(llm.reason, incident, rules, hits, named) or (
            NOT_FOUND if llm.outcome == "not_covered" else _see(rules)
        )
        return verdict

    def _penalties(
        self, year: int, llm: LLMVerdict, rules: list[Citation], hits: list[RetrievedChunk]
    ) -> tuple[list[Penalty], list[str]]:
        """Those whose quote names a penalty and comes from a rule that was broken, or from one
        that belongs to it. The others are returned as dropped, except quotes of the general
        lists: those are shown anyway, in full."""
        lists = {c.chunk_id for c in self.powers(year).lists.values()}
        texts = {h.chunk.chunk_id: h.chunk for h in hits}
        broken = [texts[c.chunk_id] for c in rules]
        out: list[Penalty] = []
        dropped: list[str] = []
        for proposed in llm.penalties:
            citations, rejected = verified_citations([proposed], hits)
            dropped += rejected
            for citation in citations:
                if citation.chunk_id in lists:
                    continue
                chunk, kinds = texts[citation.chunk_id], penalties_in(citation.quote)
                same = [c.quote for c in rules if c.chunk_id == citation.chunk_id]
                if (
                    not kinds
                    or not _punishes(chunk, broken)
                    or belongs_to_another_letter(citation.quote, same, chunk.text)
                ):
                    dropped.append(citation.quote)
                elif all(p.citation.quote != citation.quote for p in out):
                    applies = everyday(proposed.applies.strip().rstrip("."))
                    out.append(Penalty(applies=applies, kinds=kinds, citation=citation))
        return out, dropped

    def _reason(
        self,
        text: str,
        incident: str,
        rules: list[Citation],
        hits: list[RetrievedChunk],
        named: set[str],
    ) -> str:
        chunks = {h.chunk.chunk_id: h.chunk for h in hits}
        quotes = [(chunks[c.chunk_id], c.quote) for c in rules]
        shown = list(chunks.values())
        text = name_abbreviations(read_out_rows(" ".join(text.split())), hits)
        text = mend_unless(check_references(text, shown), shown)
        text = everyday(right_numbers(text, quotes, shown))
        text = tidy_references(text, [c.article_id for c in rules])
        names = names_in(incident, self._words)
        kept = [
            s
            for s in _SENTENCE_END.split(text)
            if not (names & set(re.findall(r"\w+", s))) and set(penalties_in(s)) <= named
        ]
        return name_articles(" ".join(kept), [chunk for chunk, _ in quotes]) if kept else ""


def _quotes_missed(llm: LLMVerdict, verdict: Verdict, hits: list[RetrievedChunk]) -> list[str]:
    """The quotes that aren't in the rules word for word, if the verdict lacks its rule or its
    penalty because of that."""
    rules = [] if verdict.rules else llm.rules
    penalties = [] if verdict.penalties else [p for p in llm.penalties if penalties_in(p.quote)]
    return verified_citations([*rules, *penalties], hits)[1]


def _both(first: Usage, second: Usage) -> Usage:
    costs = [u.cost_usd for u in (first, second) if u.cost_usd is not None]
    return second.model_copy(
        update={
            "input_tokens": first.input_tokens + second.input_tokens,
            "output_tokens": first.output_tokens + second.output_tokens,
            "cost_usd": sum(costs) if costs else None,
        }
    )


_ON_TRACK = ("sporting", "technical")


def general_penalties(
    powers: Powers, when: When, rules: Sequence[Citation]
) -> list[GeneralPenalties]:
    """The list for the session, or both if the session isn't known. The financial rules have
    penalties of their own, and what happens outside the sessions is on neither list."""
    if when == "other" or not any(c.document in _ON_TRACK for c in rules):
        return []
    sessions: list[Session] = (
        ["practice_or_qualifying", "race_or_sprint"] if when == "not_said" else [when]
    )
    return [
        GeneralPenalties(
            session=session,
            penalties=[ListedPenalty(kind=kind, text=text) for kind, text in Powers.items(chunk)],
            citation=_cite(chunk, Powers.opening(chunk)),
        )
        for session in sessions
        if (chunk := powers.lists.get(session))
    ]


def discretion(powers: Powers, rules: Sequence[Citation]) -> Citation | None:
    """That the stewards decide, in the words of the rule."""
    chunk = powers.discretion
    if chunk is None or not any(c.document in _ON_TRACK for c in rules):
        return None
    sentence = re.search(r"Unless it is clear to the stewards[^.]*\.", chunk.text)
    return _cite(chunk, " ".join(sentence[0].split())) if sentence else None


_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!Art\.)(?<!No\.)\s+(?=[A-Z“\"(])")


def names_in(incident: str, known: frozenset[str]) -> set[str]:
    """Words with a capital letter that the rulebook never uses: people, teams, places. A verdict
    is about what is described, never about whoever was named."""
    return {w for w in re.findall(r"\b[A-Z][\w-]+", incident) if w.lower() not in known}


def _punishes(chunk: Chunk, broken: Sequence[Chunk]) -> bool:
    """Whether a rule's penalty can be about one of these: it is that rule, it names it or is
    named by it, or stands in the same section (Art. D10.3.2 for D10.3.1)."""
    section = chunk.article_id.rpartition(".")[0]
    return any(
        family_of(chunk) == family_of(rule)
        or mentions(chunk.text, rule.article_id)
        or mentions(rule.text, chunk.article_id)
        or ("." in section and rule.article_id.rpartition(".")[0] == section)
        for rule in broken
    )


def _cite(chunk: Chunk, quote: str) -> Citation:
    return Citation(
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
        quote=quote,
    )


def _see(rules: list[Citation]) -> str:
    named = ", ".join(dict.fromkeys(c.article_id for c in rules))
    return f"The rule that decides this is quoted below (Art. {named})."


_SESSIONS = (
    (re.compile(r"\b(?:(?:an?|any|each|the) )?LTCS\b"), "practice or qualifying"),
    (re.compile(r"\b(?:(?:an?|any|each|the) )?TTCS\b"), "the race or sprint"),
)
# what the model was given is, for the reader, the regulations
_THE_PASSAGES = re.compile(
    r"\b(?P<the>[Tt])he (?:(?:provided|given|supplied) (?:text|passage|rule|regulation|excerpt)s?|"
    r"text of the passages?|passages?(?! of))\b"
    r"(?: (?P<verb>is|has|does|doesn't|isn't|contains|says|sets|forbids|allows|requires|states))?"
)
_AFTER_PREPOSITION = re.compile(r"\b(?:in|of|by|from|under|with) $")
_PLURAL = {"is": "are", "has": "have", "does": "do", "doesn't": "don't", "isn't": "aren't"}
_ARTICLE = re.compile(r"\b(?:[A-F]\d+(?:\.\d+)+|Appendix [A-F]\d+)")
_IN_BRACKETS = re.compile(r"\s*\(((?:[^()]|\([^()]*\))*)\)")
_ONLY_REFERENCES = re.compile(r"(?:Art\w*\.? )?(?:[A-F]\d+\.\d|Appendix [A-F]\d)")
_LATE = re.compile(
    r"\.\s+(\((?:Art\w*\.? )?(?:[A-F]\d+\.\d|Appendix)(?:[^()]|\([^()]*\))*\))\.?(?=\s|$)"
)


def everyday(text: str) -> str:
    """Most readers don't know the rulebook's names for the sessions, nor of any passages."""
    for session, name in _SESSIONS:
        text = session.sub(name, text)
    return _THE_PASSAGES.sub(_the_regulations, text)


def _the_regulations(match: re.Match) -> str:
    verb = match["verb"]
    name = f"{match['the']}he F1 regulations"
    if verb and not _AFTER_PREPOSITION.search(match.string[: match.start()]):
        verb = _PLURAL.get(verb, verb.removesuffix("s"))  # not in "nothing in the text says"
    return f"{name} {verb}" if verb else name


def tidy_references(text: str, quoted: Iterable[str]) -> str:
    """Each article in brackets once, in one form, and only if a quote of it is shown:
    "(Article B1.6.3a.i)", "(B1.6.3)" -> "(Art. B1.6.3)". The quote shows which letter it is."""
    quoted, said = list(quoted), set()

    def fix(match: re.Match) -> str:
        if not _ONLY_REFERENCES.match(match[1]):
            return match[0]
        named = [
            i
            for i in dict.fromkeys(_ARTICLE.findall(match[1]))
            if i not in said and any(f"{q}.".startswith(f"{i}.") for q in quoted)
        ]
        said.update(named)
        names = ", ".join(i if i.startswith("Appendix") else f"Art. {i}" for i in named)
        return f" ({names})" if names else ""

    text = _LATE.sub(r" \1.", text)  # "... at the start. (Art. B5.11.1)"
    return _IN_BRACKETS.sub(fix, text)


def _open_facts(llm: LLMVerdict) -> list[OpenFact]:
    """What it depends on. A verdict that is certain has nothing open but the session, which
    decides the penalty."""
    if llm.outcome not in ("against", "depends"):
        return []
    certain = llm.outcome == "against"
    out = []
    for fact in llm.open[:MAX_OPEN]:
        if certain and llm.when != "not_said":
            break
        answers = list(dict.fromkeys(a.strip() for a in fact.answers if a.strip()))[:3]
        if fact.question.strip() and len(answers) > 1:
            out.append(OpenFact(question=fact.question.strip(), answers=answers))
    return out


def _read(passages: Sequence[RetrievedChunk]) -> list[ReadPassage]:
    read: dict[str, ReadPassage] = {}
    for hit in passages:
        c = hit.chunk
        read.setdefault(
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
    return list(read.values())


def _log(verdict: Verdict, setup: str) -> None:
    """One JSON line per request, without what was described."""
    usage = verdict.usage
    logger.info(
        json.dumps(
            {
                "event": "verdict",
                "setup": setup,
                "outcome": verdict.outcome,
                "own_penalty": bool(verdict.penalties),
                "latency_ms": round(verdict.latency_ms or 0.0, 1),
                "timings_ms": verdict.timings_ms,
                "model": usage.model if usage else None,
                "input_tokens": usage.input_tokens if usage else 0,
                "output_tokens": usage.output_tokens if usage else 0,
                "cost_usd": usage.cost_usd if usage else None,
                "trace_id": verdict.trace_id,
            }
        )
    )
