import pytest

from fakes import CORPUS
from pitwall.answer import Answerer
from pitwall.answer.generator import Generation
from pitwall.answer.models import LLMAnswer, LLMCitation, Usage
from pitwall.answer.prompt import build_prompt
from pitwall.answer.verify import normalise, quote_in_text, repair_quote
from pitwall.retrieval.base import RetrievedChunk

BY_ID = {c.chunk_id: c for c in CORPUS}


class StubRetriever:
    name = "stub"

    def __init__(self, chunk_ids, score=5.0):
        self.hits = [
            RetrievedChunk(chunk=BY_ID[c], score=score - i, scores={"rerank": score - i})
            for i, c in enumerate(chunk_ids)
        ]

    def search(self, query, k=5):
        return self.hits[:k]


class ScriptedGenerator:
    model = "fake-llm"

    def __init__(self, answer: LLMAnswer):
        self.answer = answer
        self.prompts: list[str] = []

    def generate(self, system, prompt):
        self.prompts.append(prompt)
        return Generation(
            answer=self.answer, usage=Usage(model=self.model, input_tokens=900, output_tokens=60)
        )


def llm(supported=True, answer="Four drivers (Art. B1.7.1).", citations=()):
    return LLMAnswer(
        supported=supported,
        answer=answer,
        citations=[LLMCitation(source=s, quote=q) for s, q in citations],
    )


DRIVERS_QUOTE = "each Competitor may use a maximum of four (4) drivers in Races"


# --- quote verification ---------------------------------------------------------


@pytest.mark.parametrize(
    "quote",
    [
        DRIVERS_QUOTE,
        "  EACH competitor may use a maximum\nof four (4) drivers  ",  # case, whitespace
        # smart quotes
        "\N{LEFT DOUBLE QUOTATION MARK}each Competitor may use a maximum of four (4) drivers"
        "\N{RIGHT DOUBLE QUOTATION MARK}",
        "During a Championship ... four (4) drivers in Races",  # ellipsis, fragments in order
    ],
)
def test_quote_found(quote):
    assert quote_in_text(quote, BY_ID["sporting:B1.7.1"].text)


@pytest.mark.parametrize(
    "quote",
    [
        "each Competitor may use a maximum of five (5) drivers",  # altered fact
        "four (4) drivers ... During a Championship",  # fragments out of order
        "four (4)",  # too short to mean anything
        "",
    ],
)
def test_quote_rejected(quote):
    assert not quote_in_text(quote, BY_ID["sporting:B1.7.1"].text)


def test_normalise_unifies_dashes_and_spaces():
    raw = "1600cc (+0\N{MINUS SIGN}10cc)\N{NO-BREAK SPACE}max"
    assert normalise(raw) == "1600cc (+0-10cc) max"


# --- answer flow ------------------------------------------------------------------


def test_supported_answer_returns_verified_citations():
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1", "sporting:B1.6.4"]), gen).ask("How many?")
    assert not resp.refused
    assert resp.cited_article_ids == ["B1.7.1"]
    [cite] = resp.citations
    assert (cite.chunk_id, cite.page, cite.title) == ("sporting:B1.7.1", 1, "Changes Of Driver")
    assert cite.quote == DRIVERS_QUOTE
    assert resp.usage.input_tokens == 900
    assert resp.retrieval_setup == "stub"


def test_fabricated_and_out_of_range_citations_are_dropped():
    gen = ScriptedGenerator(
        llm(citations=[(1, DRIVERS_QUOTE), (2, "a quote that is not in the passage"), (9, "x")])
    )
    resp = Answerer(StubRetriever(["sporting:B1.7.1", "sporting:B1.6.4"]), gen).ask("q")
    assert [c.article_id for c in resp.citations] == ["B1.7.1"]


def test_duplicate_citations_collapse():
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE), (1, DRIVERS_QUOTE)]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen).ask("q")
    assert len(resp.citations) == 1


def test_refuses_when_no_citation_survives_verification():
    gen = ScriptedGenerator(llm(citations=[(1, "each Competitor may use five (5) drivers")]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen).ask("q")
    assert resp.refused
    assert resp.refusal_reason == "unverified_citations"
    assert resp.citations == []
    assert "won't guess" in resp.answer


def test_refuses_when_model_says_unsupported():
    gen = ScriptedGenerator(llm(supported=False, answer="The regulations don't cover this."))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen).ask("Who won Monaco 2023?")
    assert resp.refused
    assert resp.refusal_reason == "not_supported"
    assert resp.answer == "The regulations don't cover this."
    assert resp.usage is not None


def test_low_retrieval_score_refuses_without_calling_llm():
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"], score=-11.0), gen, min_score=-8.0).ask("q")
    assert resp.refused
    assert resp.refusal_reason == "no_relevant_text"
    assert gen.prompts == []
    assert resp.usage is None


def test_no_hits_refuses_without_calling_llm():
    gen = ScriptedGenerator(llm())
    resp = Answerer(StubRetriever([]), gen).ask("q")
    assert resp.refusal_reason == "no_relevant_text"
    assert gen.prompts == []


def test_future_change_citation_is_labelled():
    gen = ScriptedGenerator(
        llm(
            answer="40 minutes before (Art. B5.2.2); from 2027 this changes to 30 minutes.",
            citations=[
                (1, "opened forty (40) minutes before the start of the formation lap"),
                (2, "opened thirty (30) minutes before the start of the formation lap"),
            ],
        )
    )
    resp = Answerer(StubRetriever(["sporting:B5.2.2", "sporting:B5.2.2@2027"]), gen).ask("q")
    assert [c.applies_from for c in resp.citations] == [None, 2027]
    assert resp.cited_article_ids == ["B5.2.2"]
    assert "[2] Article B5.2.2" in gen.prompts[0]
    assert "APPROVED FUTURE CHANGE, applies from 2027; NOT the current rule" in gen.prompts[0]


def test_prompt_numbers_passages_with_source_details():
    hits = StubRetriever(["sporting:B1.7.1", "technical:C2.3.3"]).hits
    prompt = build_prompt("What is the wheelbase?", hits)
    assert prompt.startswith("Passages:\n\n[1] Article B1.7.1 (Changes Of Driver) | 2026 F1")
    assert "[2] Article C2.3.3 (Wheelbase)" in prompt
    assert prompt.endswith("Question: What is the wheelbase?")


# --- near-miss quote repair --------------------------------------------------------

TYRES = (
    "Unless they have used intermediate or wet-weather tyres during the Race, each driver "
    "must use at\nleast two (2) different specifications of dry-weather tyres during the Race, "
    "at least one (1) of which must be a mandatory dry-weather Race tyre specification."
)


def test_repair_fixes_word_repeated_at_a_line_break():
    # Seen live from Gemini on eval question s038.
    quote = (
        "Unless they have used intermediate or wet-weather tyres during the Race, each driver "
        "must use at\nat least two (2) different specifications of dry-weather"
    )
    assert not quote_in_text(quote, TYRES)
    fixed = repair_quote(quote, TYRES)
    assert fixed == TYRES[: TYRES.index("dry-weather") + len("dry-weather")]
    assert fixed in TYRES  # always the passage's own text


@pytest.mark.parametrize(
    "quote",
    [
        # dropped word
        "each driver must use at least two (2) different specifications of tyres during the Race",
        # typo
        "each driver must use at least two (2) diferent specifications of dry-weather tyres",
    ],
)
def test_repair_accepts_one_word_slips(quote):
    fixed = repair_quote(quote, TYRES)
    assert fixed is not None and fixed in TYRES


@pytest.mark.parametrize(
    "quote",
    [
        # a changed number is a different rule, never repaired
        "each driver must use at least three (3) different specifications of dry-weather tyres",
        # too short to judge
        "must use at at least",
        # two slips in a short quote
        "each driver may use at most two (2) different specifications of dry-weather tyres",
        # unrelated text
        "the pit lane exit will be opened forty minutes before the formation lap starts",
        # ellipses must match exactly
        "each driver must use at at least two ... specifications of dry-weather tyres",
    ],
)
def test_repair_rejects(quote):
    assert repair_quote(quote, TYRES) is None


def test_answerer_keeps_a_repaired_citation_with_the_exact_text():
    slip = DRIVERS_QUOTE.replace("maximum of", "maximum of of")
    assert not quote_in_text(slip, BY_ID["sporting:B1.7.1"].text)
    answerer = Answerer(
        StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(llm(citations=[(1, slip)]))
    )
    resp = answerer.ask("How many drivers can a team use?")
    assert not resp.refused
    [cite] = resp.citations
    assert normalise(cite.quote) == normalise(DRIVERS_QUOTE) + "."  # passage text, as written
    assert cite.quote in BY_ID["sporting:B1.7.1"].text
