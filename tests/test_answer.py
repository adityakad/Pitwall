from types import SimpleNamespace

import pytest

from fakes import CORPUS, make_chunk
from pitwall.answer import Answerer
from pitwall.answer.context import Context
from pitwall.answer.generator import GeminiGenerator, Generation
from pitwall.answer.models import LLMAnswer, LLMCitation, Usage
from pitwall.answer.prompt import build_prompt, prompt_sha
from pitwall.answer.service import verify
from pitwall.answer.verify import (
    list_quote,
    normalise,
    quote_in_text,
    repair_quote,
    table_row,
)
from pitwall.ingest.models import DeletedRule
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
    model, thinking = "fake-llm", "low"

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


LIMITS = """B8.2.2 Each driver may use no more than:
a. 3 engines (ICE): an engine will be considered to be all the components listed.
b. 3 turbochargers (TC): a turbocharger will be considered to be all the components listed.
c. 2 MGU-K."""


def test_list_quoted_by_its_items_shows_what_was_left_out():
    # Seen in the evals: the right limits, and the quote behind them thrown away.
    quote = (
        "Each driver may use no more than: a. 3 engines (ICE) b. 3 turbochargers (TC) c. 2 MGU-K"
    )
    shown = quote.replace(" b.", " … b.").replace(" c.", " … c.")
    assert list_quote(quote, LIMITS) == shown
    assert quote_in_text(list_quote(quote, LIMITS), LIMITS)


@pytest.mark.parametrize(
    "quote",
    [
        "Each driver may use no more than: a. 4 engines (ICE) b. 3 turbochargers (TC)",  # number
        "Each driver may use no more than: b. 3 turbochargers (TC) a. 3 engines (ICE)",  # order
        "Each driver may use at least: a. 3 engines (ICE) b. 3 turbochargers (TC)",  # wording
        "Each driver may use no more than 3 turbochargers (TC)",  # not quoted as a list
    ],
)
def test_list_quote_with_anything_changed_is_rejected(quote):
    assert list_quote(quote, LIMITS) is None


def test_compound_word_cut_by_a_line_break_still_matches():
    # Seen in the evals: a correct quote from Art. C16.4.3 was refused.
    text = "Two samples must be submitted to the FIA-\nnominated laboratory for analysis."
    assert quote_in_text("submitted to the FIA-nominated laboratory", text)
    assert quote_in_text("submitted to the FIA-\nnominated laboratory", text)
    assert quote_in_text("submitted to the FIAnominated laboratory", text)
    assert not quote_in_text("Articles 56 and 7 apply here", "Articles 5-6 and 7 apply here")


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
    assert resp.dropped_quotes == ["a quote that is not in the passage", "x"]


def test_gemini_requests_give_up_instead_of_hanging():
    from pitwall.answer.generator import TIMEOUT_MS, GeminiJSON

    options = GeminiJSON("no-key", "some-model")._connect()._api_client._http_options
    assert options.timeout == TIMEOUT_MS <= 60_000
    assert options.retry_options.attempts > 1


class Failing:
    model, thinking = "first", "low"

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), 0

    def generate(self, system, prompt):
        self.calls += 1
        if error := self.errors.pop(0):
            raise error
        return Generation(answer=llm(), usage=Usage(model="first"))


class GeminiError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def fallback(*errors):
    from pitwall.answer.generator import FallbackGenerator

    now = [0.0]
    second = ScriptedGenerator(llm())
    second.model = "second"
    first = Failing(*errors)
    return FallbackGenerator(first, second, clock=lambda: now[0]), first, now


def test_second_model_answers_while_the_first_is_out_of_quota():
    gen, first, now = fallback(GeminiError(429), None)
    assert gen.model == "first"
    assert gen.generate("s", "p").usage.model == "second"
    now[0] = 599
    gen.generate("s", "p")
    assert first.calls == 1  # not asked again: every try would only cost the visitor time
    now[0] = 601
    assert gen.generate("s", "p").usage.model == "first"


def test_second_model_answers_when_the_first_is_overloaded_or_silent():
    class ReadTimeout(Exception):
        pass

    for error in (GeminiError(503), ReadTimeout()):
        gen, _, now = fallback(error, None)
        assert gen.generate("s", "p").usage.model == "second"
        now[0] = 61
        assert gen.generate("s", "p").usage.model == "first"


def test_other_errors_are_not_hidden_by_the_second_model():
    gen, _, _ = fallback(GeminiError(400))
    with pytest.raises(GeminiError):
        gen.generate("s", "p")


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


# --- a second look before refusing ------------------------------------------------

LONG = "How long can the car be between its axles?"
BY_RULEBOOK = ["maximum wheelbase", "distance between the axle planes"]
WHEELBASE = "the planes XF = 0 and XR = 0 must be less than or equal to 3400mm"


class FindsByWords:
    """The visitor's words find the wrong rule, the rulebook's the right one."""

    name = "stub"

    def __init__(self):
        self.queries = []

    def search(self, query, k=5):
        self.queries.append(query)
        found = "technical:C2.3.3" if "axle planes" in query else "sporting:B1.7.1"
        return [RetrievedChunk(chunk=BY_ID[found], score=1.0, ranks={"bm25": 2, "rrf": 1})]


class Rewords:
    model, system = "small-llm", "Say it as a rulebook would."

    def __init__(self, *searches):
        self.found = list(searches)

    def searches(self, said):
        if not self.found:
            raise RuntimeError("503 UNAVAILABLE")
        return self.found, Usage(model=self.model, input_tokens=100, output_tokens=20)


class Scripted(ScriptedGenerator):
    """Gives these answers one after the other; an exception is raised."""

    def __init__(self, *answers):
        super().__init__(answers[0])
        self.answers = list(answers)

    def generate(self, system, prompt):
        self.answer = self.answers.pop(0)
        if isinstance(self.answer, Exception):
            raise self.answer
        return super().generate(system, prompt)


NO = llm(supported=False, answer="The regulations don't cover it.")
YES = llm(answer="At most 3400mm (Art. C2.3.3).", citations=[(2, WHEELBASE)])


def look_twice(*answers, wording=None, question=LONG, **kw):
    events = []
    gen = Scripted(*answers)
    wording = wording or Rewords(*BY_RULEBOOK)
    answerer = Answerer(FindsByWords(), gen, context=Context(CORPUS), wording=wording, **kw)
    return answerer, gen, answerer.ask(question, on_event=lambda *e: events.append(e)), events


def test_before_a_refusal_it_is_searched_again_in_the_rulebooks_words():
    answerer, gen, resp, events = look_twice(NO, YES)
    assert not resp.refused and resp.cited_article_ids == ["C2.3.3"]
    assert answerer.retriever.queries[-2:] == BY_RULEBOOK
    assert "C2.3.3" not in gen.prompts[0] and "C2.3.3" in gen.prompts[1]
    assert resp.second_look == BY_RULEBOOK
    assert [p.article_id for p in resp.read] == ["B1.7.1", "C2.3.3"]
    assert (resp.usage.input_tokens, resp.usage.output_tokens) == (1900, 140)  # of all three
    stages = [data["stage"] for name, data in events if name == "stage"]
    assert stages == ["retrieving", "generating", "searching_again", "generating", "verifying"]
    shown = [data["passages"] for name, data in events if name == "sources"]
    assert [p["article_id"] for p in shown[-1]] == ["B1.7.1", "C2.3.3"]


def test_the_second_look_is_checked_as_strictly_as_the_first():
    made_up = llm(answer="At most 3500mm.", citations=[(2, "must be less than or equal to 3500mm")])
    _, _, resp, _ = look_twice(NO, made_up)
    assert resp.refused and resp.refusal_reason == "unverified_citations"


def test_what_isnt_there_the_second_time_either_is_refused():
    _, gen, resp, _ = look_twice(NO, NO)
    assert resp.refused and resp.refusal_reason == "not_supported"
    assert resp.second_look == BY_RULEBOOK and len(gen.prompts) == 2
    assert resp.read_entry_ids == ["sporting:B1.7.1", "technical:C2.3.3"]


def test_quotes_that_arent_in_the_rules_get_a_second_look_too():
    made_up = llm(citations=[(1, "each Competitor may use a maximum of five (5) drivers")])
    _, _, resp, _ = look_twice(made_up, YES)
    assert resp.cited_article_ids == ["C2.3.3"]


def test_an_answer_found_at_once_takes_no_second_look():
    found = llm(citations=[(1, DRIVERS_QUOTE)])
    _, gen, resp, _ = look_twice(found, question="How many drivers?")
    assert not resp.refused and resp.second_look is None and len(gen.prompts) == 1


def test_without_the_rulebooks_words_it_still_reads_around_what_was_found():
    _, gen, resp, _ = look_twice(NO, NO, wording=Rewords())
    assert resp.second_look == [] and len(gen.prompts) == 2


def test_if_the_second_look_fails_the_first_refusal_stands():
    _, _, resp, _ = look_twice(NO, RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert resp.refused and resp.answer == NO.answer and resp.second_look is None
    assert resp.read_entry_ids == ["sporting:B1.7.1"]


def test_the_second_look_is_for_the_season_asked_about():
    answerer = look_twice(NO, YES, question="How long could it be in 2027?")[0]
    assert answerer.retriever.queries[-1] == "distance between the axle planes in 2027"


def test_a_saved_second_look_is_out_of_date_when_the_searches_are_asked_for_differently():
    first, second = look_twice(NO, NO)[0], look_twice(NO, NO)[0]
    passages = first.look_again(LONG, first.search(LONG), BY_RULEBOOK)
    assert first.second_fingerprint(LONG, passages) == second.second_fingerprint(LONG, passages)
    second.wording.system = "Say it otherwise."
    assert first.second_fingerprint(LONG, passages) != second.second_fingerprint(LONG, passages)


RAIN = DeletedRule(
    article_id="B1.5.11",
    title="Rain Hazard",
    text="A “Rain Hazard” may be declared.",
    document="sporting",
    issue="Issue 09",
    page=8,
    number_now="Low Grip",
)


def ask_about_rain(answer: LLMAnswer, question="What is a Rain Hazard?", rule=RAIN):
    gen = ScriptedGenerator(answer)
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen, deleted=[rule]).ask(question)
    assert not any("may be declared" in p for p in gen.prompts)  # the model never reads it
    return resp


@pytest.mark.parametrize(
    "unanswered", [llm(supported=False, answer="Not covered."), llm(citations=[(1, "made up")])]
)
def test_says_a_rule_was_deleted_instead_of_not_covered(unanswered):
    resp = ask_about_rain(unanswered)
    assert (resp.refused, resp.refusal_reason, resp.deleted) == (True, "deleted_rule", RAIN)
    assert resp.answer == (
        "The FIA has deleted the “Rain Hazard” rule, so it no longer applies. Issue 09 of the "
        "Sporting Regulations still shows it on page 8, as Art. B1.5.11, with a line through it. "
        "Its number now belongs to “Low Grip”."
    )
    assert resp.citations == []  # a deleted rule is never a source

    alone = ask_about_rain(unanswered, rule=RAIN.model_copy(update={"number_now": None}))
    assert alone.answer.endswith("with a line through it.")


def test_an_answer_the_rules_do_support_stands_beside_the_deleted_rule():
    resp = ask_about_rain(llm(citations=[(1, DRIVERS_QUOTE)]), "How many drivers in a rain hazard?")
    assert not resp.refused and resp.citations
    assert resp.answer == "Four drivers (Art. B1.7.1)." and resp.deleted == RAIN


def test_a_rule_that_was_deleted_is_not_searched_for_again():
    gen = Scripted(llm(supported=False))
    answerer = Answerer(FindsByWords(), gen, deleted=[RAIN], wording=Rewords("rain"))
    resp = answerer.ask("What is a Rain Hazard?")
    assert resp.refusal_reason == "deleted_rule" and resp.second_look is None


def test_other_refusals_are_unchanged():
    resp = ask_about_rain(llm(supported=False, answer="Not covered."), "Who won Monaco 2023?")
    assert (resp.refusal_reason, resp.answer, resp.deleted) == (
        "not_supported",
        "Not covered.",
        None,
    )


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
    assert "PASSAGE 2: Article B5.2.2" in gen.prompts[0]
    assert "NOT IN FORCE YET: approved for 2027 onwards" in gen.prompts[0]


def test_an_answer_is_out_of_date_when_the_form_it_fills_in_changes(monkeypatch):
    hits = [RetrievedChunk(chunk=CORPUS[0], score=1.0)]
    before = prompt_sha("How many drivers?", hits)
    assert before == prompt_sha("How many drivers?", hits)
    fields = list(LLMAnswer.model_fields)
    for first in ("exceptions", "direct"):  # written first, so the answer can use them
        assert fields.index(first) < fields.index("answer")
    monkeypatch.setattr(LLMAnswer, "model_json_schema", lambda: {"title": "Another form"})
    assert prompt_sha("How many drivers?", hits) != before


def test_an_abbreviation_spelled_out_in_a_quote_is_put_back():
    """The prompt asks for full names in the answer; one in a quote cost the answer its source."""
    names = {"TTCS": "Total Time Classified Session (such as Sprint and Race)"}
    rule = make_chunk("B5.9.1", "Such cars must start the TTCS from the end of the Pit Lane.")
    hits = [RetrievedChunk(chunk=rule, score=1.0, abbreviations=names)]
    for spelled_out in (
        "must start the Total Time Classified Session (TTCS) from the end of the Pit Lane",
        "start the total time classified session (such as Sprint and Race) (TTCS) from the end",
    ):
        chunk, words, heading = verify(spelled_out, 1, hits)
        assert chunk is rule and heading is None
        assert words in rule.text and "start the TTCS from the end" in words
    assert verify("must start the Qualifying Session (TTCS) from the end", 1, hits) is None


def test_an_answer_is_out_of_date_when_the_model_thinks_longer():
    generator = ScriptedGenerator(llm())
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), generator)
    hits = answerer.passages("How many drivers?", answerer.search("How many drivers?"))
    before = answerer.fingerprint("How many drivers?", hits)
    generator.thinking = "high"
    assert answerer.fingerprint("How many drivers?", hits) != before


def test_the_model_is_told_how_long_to_think():
    configs = []

    class Client:
        def generate_content(self, model, contents, config):
            configs.append(config)
            return SimpleNamespace(parsed=llm(), usage_metadata=None)

    for level in ("medium", ""):
        generator = GeminiGenerator("no-key", "gemini-test", level)
        generator._call._client = SimpleNamespace(models=Client())
        assert generator.generate("system", "prompt").answer == llm()
        assert generator.thinking == level
    assert configs[0].thinking_config.thinking_level.value.lower() == "medium"
    assert configs[1].thinking_config is None  # the model's own default


def test_prompt_numbers_passages_with_source_details():
    hits = StubRetriever(["sporting:B1.7.1", "technical:C2.3.3"]).hits
    prompt = build_prompt("What is the wheelbase?", hits)
    assert prompt.startswith("Passages:\n\nPASSAGE 1: Article B1.7.1 (Changes Of Driver) | 2026 F1")
    assert "PASSAGE 2: Article C2.3.3 (Wheelbase)" in prompt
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


def test_repair_puts_back_the_rulebooks_quotation_marks():
    # Seen in the eval: every quote that was thrown out had hyphens for quotation marks.
    rule = "Components shown as “INC” in the column “Supply Perimeter” do not fall under these."
    said = (
        "Components shown as \N{HYPHEN}INC\N{HYPHEN} in the column "
        "\N{HYPHEN}Supply Perimeter\N{HYPHEN} do not fall under these."
    )
    assert repair_quote(said, rule) == rule
    below = "The height of any part of the plank must be \N{MINUS SIGN}5mm or more at the front"
    assert (
        repair_quote(below.replace("\N{MINUS SIGN}", ""), below) is None
    )  # that is no such hyphen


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


# --- quotes from tables --------------------------------------------------------------

TYRE_TABLE = make_chunk(
    "B6.2.4",
    "B6.2.4 Sets for each driver:\n| Tyre | Normal | Sprint |\n|---|---|---|\n"
    "| Medium | 3 | 4 |\n| Soft | 8 | 6 |",
    "Tyre Allocation",
)


@pytest.mark.parametrize(
    "quote",
    [
        "| Soft | 8 | 6 |",  # as in the regulations
        "| Tyre: Soft | Normal: 8 | Sprint: 6 |",  # as the model is shown it
        "Soft | Normal: 8",  # part of the row
    ],
)
def test_quote_from_a_table_becomes_the_whole_row_with_its_headings(quote):
    assert table_row(quote, TYRE_TABLE.text) == (["Tyre", "Normal", "Sprint"], "| Soft | 8 | 6 |")


@pytest.mark.parametrize("quote", ["| Soft | 8 | 7 |", "8 | 6", "B6.2.4 Sets for each driver"])
def test_table_quote_must_match_and_be_long_enough(quote):
    assert table_row(quote, TYRE_TABLE.text) is None


def test_model_reads_each_value_beside_its_column_name_and_cites_the_row():
    class Table(StubRetriever):
        def __init__(self):
            self.hits = [RetrievedChunk(chunk=TYRE_TABLE, score=1.0)]

    gen = ScriptedGenerator(
        llm(answer="Six (Art. B6.2.4).", citations=[(1, "Soft | Normal: 8 | Sprint: 6")])
    )
    resp = Answerer(Table(), gen).ask("How many softs on a sprint weekend?")
    assert "| Tyre: Soft | Normal: 8 | Sprint: 6 |" in gen.prompts[0]
    [cite] = resp.citations
    assert (cite.quote, cite.table_heading) == ("| Soft | 8 | 6 |", ["Tyre", "Normal", "Sprint"])


# --- quotes given for the wrong passage ------------------------------------------------


def test_quote_from_another_version_of_the_article_is_credited_to_it():
    gen = ScriptedGenerator(llm(citations=[(1, "opened thirty (30) minutes before the start")]))
    resp = Answerer(StubRetriever(["sporting:B5.2.2", "sporting:B5.2.2@2027"]), gen).ask("q")
    assert [c.applies_from for c in resp.citations] == [2027]


OPENS_2026 = "will be opened forty (40) minutes before the start"
OPENS_2027 = "opened thirty (30) minutes before the start"


@pytest.mark.parametrize(
    ("note", "quotes"),
    [
        (f"From 2027: “{OPENS_2026}” is removed.", [(None, OPENS_2026)]),
        (f"“{OPENS_2026}” becomes “{OPENS_2027} …”", [(None, OPENS_2026), (2027, OPENS_2027)]),
        ("From 2027: “opened fifty (50) minutes before the start” is removed.", []),
        (f"The rule “{OPENS_2026}” no longer applies", []),  # not one of our notes: no quote
    ],
)
def test_a_quoted_note_about_a_change_counts_for_the_words_of_the_rule_in_it(note, quotes):
    gen = ScriptedGenerator(llm(citations=[(1, note)]))
    resp = Answerer(StubRetriever(["sporting:B5.2.2", "sporting:B5.2.2@2027"]), gen).ask("q")
    assert [(c.applies_from, c.quote.rstrip(" …")) for c in resp.citations] == quotes
    assert resp.dropped_quotes == ([] if quotes else [note])


# --- invented changes ----------------------------------------------------------------


def test_invented_change_is_removed_from_the_answer_and_reported():
    said = "Four drivers (Art. B1.7.1). From 2027 this changes to five (Art. B1.7.1)."
    gen = ScriptedGenerator(llm(answer=said, citations=[(1, DRIVERS_QUOTE)]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen).ask("How many drivers?")
    assert resp.answer == "Four drivers (Art. B1.7.1)."
    assert resp.dropped_claims == ["From 2027 this changes to five (Art. B1.7.1)."]


def test_answer_that_is_only_an_invented_change_is_refused():
    said = "From 2027 this changes to five (Art. B1.7.1)."
    gen = ScriptedGenerator(llm(answer=said, citations=[(1, DRIVERS_QUOTE)]))
    resp = Answerer(StubRetriever(["sporting:B1.7.1"]), gen).ask("What changes in 2027?")
    assert resp.refused and resp.refusal_reason == "unverified_citations"
