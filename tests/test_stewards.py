"""Was that legal? An incident -> the rule, its penalty, and what can't be shown is left out."""

import json
from pathlib import Path
from time import monotonic, sleep

import pytest

from fakes import make_chunk
from pitwall.answer.incidents import USUAL, phrases_for, usual_rules
from pitwall.answer.models import LLMCitation, Usage
from pitwall.answer.penalties import (
    Powers,
    belongs_to_another_letter,
    penalties_in,
    place_in,
)
from pitwall.answer.wording import GeminiWording, Searches
from pitwall.ingest.models import Chunk
from pitwall.retrieval.base import RetrievedChunk
from pitwall.stewards import Stewards
from pitwall.stewards.models import LLMOpenFact, LLMPenalty, LLMVerdict
from pitwall.stewards.service import (
    NOT_FOUND,
    UNCONFIRMED,
    Draft,
    everyday,
    tidy_references,
)

ROOT = Path(__file__).resolve().parents[1]

RELEASE = make_chunk(
    "B1.6.2",
    "B1.6.2 Pit Lane Safety\n"
    "a. F1 Cars must not be released from a garage or Designated Pit Stop Position in a manner\n"
    "that creates an unsafe situation for Pit Lane personnel or another driver.\n"
    "b. F1 Cars must not be released from a garage or Designated Pit Stop Position in an unsafe\n"
    "condition.\n"
    "i. If an F1 Car is deemed to have been released in an unsafe condition during any LTCS, the\n"
    "stewards may drop the driver such number of grid positions as they consider appropriate.\n"
    "ii. If an F1 Car is deemed to have been released in an unsafe condition during a TTCS,\n"
    "a Stop-\nand-Go Penalty will be imposed on the driver concerned.\n"
    "c. F1 Team personnel are only allowed in the Pit Lane immediately before they are required.",
    title="Pit Lane Safety",
)
BLOCKING = make_chunk(
    "B4.1.1",
    "B4.1.1 Any driver taking part in any LTCS who, in the opinion of the stewards, stops\n"
    "unnecessarily on the circuit or unnecessarily impedes another driver shall be subject to the\n"
    "penalties referred to in Article B1.9.4.",
    title="General Provisions for LTCS",
)
BLAME = make_chunk(
    "B1.9.3",
    "B1.9.3 Imposition of Penalties\n"
    "It shall be at the discretion of the stewards to decide if any driver involved in an\n"
    "Incident should be penalised. Unless it is clear to the stewards that a driver was wholly or\n"
    "predominantly to blame for an Incident no penalty will be imposed.",
    title="Imposition of Penalties",
)
PRACTICE = make_chunk(
    "B1.9.4",
    "B1.9.4 Penalties for Incident(s) during a LTCS\n"
    "In the event of an incident during any LTCS the Stewards may delete a driver's lap time (or\n"
    "lap times) or drop the driver such number of grid positions as they consider appropriate.\n"
    "a. Unless it is completely clear that a driver committed a driving infringement any such\n"
    "incident will normally be investigated after the relevant session.",
    title="Penalties for Incident(s) during a LTCS",
)
RACE = make_chunk(
    "B1.9.5",
    "B1.9.5 Penalties for Incident(s) during a TTCS\n"
    "In the event of an incident during any TTCS, the stewards may impose any one of the\n"
    "penalties below on any driver involved in an Incident:\n"
    "a. A five (5) second time penalty (“5-Second Penalty”): The driver must enter the Pit Lane.\n"
    "b. A drive-through penalty (“Drive-Through Penalty”): The driver must enter the Pit Lane and\n"
    "re-join the TTCS without stopping.\n"
    "c. A Driver reprimand.\n"
    "Any driver who receives five (5) reprimands will be given a ten (10) grid place penalty.\n"
    "d. Disqualification from the results.",
    title="Penalties for Incident(s) during a TTCS",
)
ISC = make_chunk(
    "B1.8.3",
    "B1.8.3 Drivers must observe the provisions of the ISC relating to driving behaviour on\n"
    "circuits at all times.",
    title="Driving",
)
OVERSPEND = make_chunk(
    "D10.3.1",
    "D10.3.1 A Minor Overspend Breach is when Relevant Costs exceed the Cost Cap by less than 2%.",
    document="financial",
    chunk_id="financial:D10.3.1",
)
OVERSPEND_PENALTY = make_chunk(
    "D10.3.2",
    "D10.3.2 For a Minor Overspend Breach the Panel shall impose a Financial Penalty.",
    document="financial",
    chunk_id="financial:D10.3.2",
)
RULES = [RELEASE, BLOCKING, BLAME, PRACTICE, RACE, ISC, OVERSPEND, OVERSPEND_PENALTY]

UNSAFE = "must not be released from a garage or Designated Pit Stop Position in an unsafe condition"
STOP_AND_GO = "a Stop-and-Go Penalty will be imposed on the driver concerned"


class Found:
    """A search that always finds these, in this order."""

    name = "stub"

    def __init__(self, *chunks: Chunk) -> None:
        self.hits = [RetrievedChunk(chunk=c, score=9.0 - i) for i, c in enumerate(chunks)]

    def search(self, query, k=5):
        return self.hits[:k]


class ScriptedDrafter:
    """Proposes these verdicts, one per call; the last one again and again."""

    model, thinking = "fake-llm", "low"

    def __init__(self, *verdicts: LLMVerdict) -> None:
        self.verdicts, self.prompts = list(verdicts), []

    def generate(self, system, prompt):
        self.prompts.append(prompt)
        verdict = self.verdicts[min(len(self.prompts), len(self.verdicts)) - 1]
        return Draft(
            answer=verdict, usage=Usage(model=self.model, input_tokens=900, output_tokens=60)
        )


def proposal(outcome="against", reason="A car must leave safely (Art. B1.6.2).", **kw):
    given = {
        "rules": kw.pop("rules", ()),
        "penalties": kw.pop("penalties", ()),
        "open": kw.pop("open", ()),
    }
    return LLMVerdict(
        outcome=outcome,
        reason=reason,
        when=kw.pop("when", "race_or_sprint"),
        rules=[LLMCitation(source=n, quote=q) for n, q in given["rules"]],
        penalties=[LLMPenalty(applies=a, source=n, quote=q) for a, n, q in given["penalties"]],
        open=[LLMOpenFact(question=q, answers=a) for q, a in given["open"]],
    )


def judge(incident, *proposals, found=(RELEASE,), rules=RULES):
    drafter = ScriptedDrafter(*proposals)
    return Stewards(Found(*found), drafter, rules).judge(incident), drafter


# --- penalties, from the words of the rules ---------------------------------------------


@pytest.mark.parametrize(
    ("words", "kinds"),
    [
        ("a 5-Second Penalty, a 10-Second Penalty", ["five_seconds", "ten_seconds"]),
        ("a Stop-\nand-Go Penalty will be imposed", ["stop_and_go"]),
        ("will have that lap time deleted", ["lap_deleted"]),
        ("must start the Race from the Pit Lane.", ["pit_lane_start"]),
        ("drop the driver such number of grid positions", ["grid_drop"]),
        ("A ten second stop-and-go time penalty", ["stop_and_go"]),
        ("will be fined €100 for each km/h", ["fine"]),
        ("may be disqualified should its weight be less", ["disqualification"]),
        ("no penalty will be imposed", []),
        ("shall be subject to the penalties referred to in Article B1.9.4", []),
    ],
)
def test_penalties_are_read_from_the_words(words, kinds):
    assert penalties_in(words) == kinds


def test_where_a_sentence_stands_in_an_article():
    assert place_in(UNSAFE, RELEASE.text) == ("b", False)
    assert place_in(STOP_AND_GO, RELEASE.text) == ("b", True)  # b. ii., over a line break
    assert place_in("Pit Lane Safety", RELEASE.text) == (None, False)
    assert place_in("not in there", RELEASE.text) == (None, False)


def test_a_penalty_under_a_letter_is_only_for_that_letter():
    moment = "creates an unsafe situation for Pit Lane personnel or another driver"
    assert belongs_to_another_letter(STOP_AND_GO, [moment], RELEASE.text)
    assert not belongs_to_another_letter(STOP_AND_GO, [UNSAFE], RELEASE.text)
    assert not belongs_to_another_letter(STOP_AND_GO, [moment, UNSAFE], RELEASE.text)


def test_the_general_lists_come_from_their_articles():
    powers = Powers(RULES, 2026)
    assert [kind for kind, _ in powers.items(powers.lists["race_or_sprint"])] == [
        "five_seconds",
        "drive_through",
        "reprimand",  # not "grid_drop", which is what five reprimands lead to
        "disqualification",
    ]
    practice = powers.items(powers.lists["practice_or_qualifying"])
    assert [kind for kind, _ in practice] == ["lap_deleted", "grid_drop"]


# --- the usual incidents ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("incident", "words"),
    [
        ("He blocked her on a fast lap in qualifying.", "unnecessarily impedes another driver"),
        ("A slow car ruins the fast lap of another.", "unnecessarily impedes another driver"),
        ("A driver jumped the start.", "before the start signal is given"),
        ("He cut the chicane and kept the place.", "without gaining any lasting advantage"),
        ("Overtaking behind the safety car", "including the Safety Car"),
        ("Someone does 90 km/h in the pit lane.", "on any driver who exceeds the limit"),
        # asked on the live site, and answered with "not in these rules"
        ("what happens if a driver overtakes off of racing track", "any lasting advantage"),
        ("A driver overtakes another car off the racing track.", "any lasting advantage"),
        ("A car goes off at turn 4 and comes back ahead.", "any lasting advantage"),
        ("He passed me with all wheels outside the white lines.", "any lasting advantage"),
    ],
)
def test_everyday_words_lead_to_the_rule(incident, words):
    assert any(words in phrase for phrase in phrases_for(incident))


def test_other_words_lead_nowhere():
    assert phrases_for("A team plays loud music in the garage.") == []


def test_every_phrase_stands_in_the_rulebook():
    path = ROOT / "data/processed/chunks.jsonl"
    if not path.exists():
        pytest.skip("chunks.jsonl not built")
    chunks = [Chunk.model_validate_json(line) for line in path.read_text().splitlines()]
    seasons = {c.applies_from for c in chunks if c.document == "sporting"}
    now = [c for c in chunks if c.applies_from is None]
    assert set(usual_rules(now)) == {phrase for _, phrase in USUAL}
    for year in seasons - {None}:  # a rule may be the same next season, and then isn't repeated
        coming = [c for c in chunks if c.applies_from in (None, year)]
        assert set(usual_rules(coming)) == {phrase for _, phrase in USUAL}


def test_the_lists_and_the_discretion_are_in_the_rulebook():
    path = ROOT / "data/processed/chunks.jsonl"
    if not path.exists():
        pytest.skip("chunks.jsonl not built")
    chunks = [Chunk.model_validate_json(line) for line in path.read_text().splitlines()]
    for year in (2026, 2027):
        powers = Powers(chunks, year)
        assert len(powers.items(powers.lists["race_or_sprint"])) == 10
        assert len(powers.items(powers.lists["practice_or_qualifying"])) == 2
        assert powers.discretion and len(powers.standing) == 2


# --- what the model reads -----------------------------------------------------------------


def test_the_usual_rule_is_read_first_even_if_the_search_misses_it():
    stewards = Stewards(Found(RELEASE), ScriptedDrafter(proposal()), RULES)
    incident = "A driver blocks another one in qualifying."
    read = [h.chunk.article_id for h in stewards.passages(incident, stewards.search(incident))]
    assert read[0] == "B4.1.1"
    assert "B1.6.2" in read and "B1.8.3" in read  # what was found, and the rule on driving


def test_a_rule_brings_the_one_that_punishes_it():
    stewards = Stewards(Found(OVERSPEND, *RULES), ScriptedDrafter(proposal()), RULES)
    hits = stewards.search("A team spends too much.")
    read = stewards.passages("A team spends too much.", hits)
    assert "D10.3.2" in [h.chunk.article_id for h in read]


PARC_FERME = make_chunk(
    "B3.5.3",
    "B3.5.3 With the exceptions of work listed in Appendix B2, no part of the car may be replaced.",
)
PERMITTED = [
    make_chunk("Appendix B2", text, chunk_id=f"sporting:Appendix B2#{n}", title="PERMITTED WORKS")
    for n, text in enumerate(["1. BRAKES may be cooled.", "2. DRINK bottles may be filled."], 1)
]


def test_a_list_that_a_rule_names_is_read_whole():
    rules = [PARC_FERME, *PERMITTED, *RULES]
    stewards = Stewards(Found(PARC_FERME, PERMITTED[0]), ScriptedDrafter(proposal()), rules)
    incident = "They fill the drink bottle before the race."
    read = [h.chunk.chunk_id for h in stewards.passages(incident, stewards.search(incident))]
    assert {c.chunk_id for c in PERMITTED} <= set(read) and len(read) == len(set(read))


def test_a_long_list_is_read_in_part():
    long = [c.model_copy(update={"text": c.text + " And so on." * 900}) for c in PERMITTED]
    rules = [PARC_FERME, *long, *RULES]
    stewards = Stewards(Found(PARC_FERME, long[1]), ScriptedDrafter(proposal()), rules)
    read = [h.chunk.chunk_id for h in stewards.passages("Drinks.", stewards.search("Drinks."))]
    assert [r for r in read if "Appendix" in r] == ["sporting:Appendix B2#2"]


class Finds(Found):
    """Finds the rule on releases only if it is asked in the rulebook's words."""

    def search(self, query, k=5):
        return [h for h in self.hits if h.chunk != RELEASE or "released" in query][:k]


class Worded:
    """Says it in these words."""

    model, system = "small-llm", "Say it as a rulebook would."

    def __init__(self, *searches: str) -> None:
        self.found = list(searches)

    def searches(self, incident):
        if not self.found:
            raise RuntimeError("503 UNAVAILABLE")
        return self.found, Usage(model=self.model, input_tokens=100, output_tokens=20)


def judge_worded(*searches):
    drafter = ScriptedDrafter(proposal(rules=[(2, UNSAFE)]))
    stewards = Stewards(Finds(BLAME, RELEASE), drafter, RULES, wording=Worded(*searches))
    return stewards, stewards.judge("They let it go with a wobbly thing.")


def test_it_is_searched_in_the_rulebooks_words_too():
    _, verdict = judge_worded("cars released in an unsafe condition", "work in the pit lane")
    assert "sporting:B1.6.2" in [r.entry_id for r in verdict.read]
    assert verdict.outcome == "against" and [c.article_id for c in verdict.rules] == ["B1.6.2"]
    assert verdict.usage.model == "fake-llm" and verdict.usage.input_tokens == 1000
    assert verdict.searches == ["cars released in an unsafe condition", "work in the pit lane"]


def test_a_rule_found_that_way_brings_its_penalty_and_is_read_once():
    stewards, _ = judge_worded("cars released in an unsafe condition")
    found = [stewards.search("cars released in an unsafe condition")]
    read = [h.chunk.article_id for h in stewards.passages("Wobbly.", [], found * 2)]
    assert "B1.6.2" in read and len(read) == len(set(read))


def test_without_those_words_the_visitors_have_to_do():
    _, verdict = judge_worded()  # the small model is out of reach
    assert verdict.read and "sporting:B1.6.2" not in [r.entry_id for r in verdict.read]


def test_a_busy_model_isnt_waited_for():
    wording = GeminiWording("key", "small-llm", again=0.02, patience=0.05)
    said = Searches(act="release of cars", situation="")
    usage = Usage(model="small-llm", input_tokens=1, output_tokens=1)
    wording._call = lambda *_: (said, usage)
    assert wording.searches("Wobbly.") == (["release of cars"], usage)
    wording._call = lambda *_: sleep(0.4)
    started = monotonic()
    with pytest.raises(TimeoutError):
        wording.searches("Wobbly.")
    assert monotonic() - started < 0.3


@pytest.mark.parametrize("first", ["hangs", "fails"])
def test_the_second_try_can_be_the_first_to_reply(first):
    said = Searches(act="release of cars", situation="pit lane")
    calls = []

    def call(*_):
        calls.append(1)
        if len(calls) == 1:
            if first == "fails":
                raise RuntimeError("503 UNAVAILABLE")
            sleep(0.4)
        return said, Usage(model="small-llm", input_tokens=1, output_tokens=1)

    wording = GeminiWording("key", "small-llm", again=0.02)
    wording._call = call
    started = monotonic()
    assert wording.searches("Wobbly.")[0] == ["release of cars", "pit lane"]
    assert len(calls) == 2 and monotonic() - started < 0.3


def test_a_saved_verdict_is_out_of_date_when_the_searches_are_asked_for_differently():
    plain = Stewards(Found(RELEASE), ScriptedDrafter(proposal()), RULES)
    worded, _ = judge_worded("anything")
    assert plain.fingerprint("Wobbly.", []) != worded.fingerprint("Wobbly.", [])


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        ("The provided text does not name it.", "The F1 regulations do not name it."),
        ("Nothing in the passages forbids it.", "Nothing in the F1 regulations forbids it."),
        ("The provided passages contain no limit.", "The F1 regulations contain no limit."),
        (
            "The given rule sets a limit in an LTCS.",
            "The F1 regulations set a limit in practice or qualifying.",
        ),
        ("The passage of time doesn't count.", "The passage of time doesn't count."),
    ],
)
def test_the_reader_knows_of_no_passages(said, shown):
    assert everyday(said) == shown


def test_the_prompt_sha_changes_with_the_incident():
    stewards = Stewards(Found(RELEASE), ScriptedDrafter(proposal()), RULES)
    hits = stewards.search("x")
    assert stewards.fingerprint("a", hits) != stewards.fingerprint("b", hits)


# --- the checks -----------------------------------------------------------------------------


def test_a_rule_with_its_own_penalty():
    verdict, drafter = judge(
        "A wheel is loose as the car leaves its pit stop in the race.",
        proposal(rules=[(1, UNSAFE)], penalties=[("during a TTCS", 1, STOP_AND_GO)]),
    )
    assert verdict.outcome == "against" and len(drafter.prompts) == 1
    assert [c.article_id for c in verdict.rules] == ["B1.6.2"]
    [penalty] = verdict.penalties
    assert penalty.kinds == ["stop_and_go"] and penalty.applies == "during the race or sprint"
    assert verdict.general == []  # its own penalty is the answer
    assert "wholly or predominantly to blame" in " ".join(verdict.discretion.quote.split())


def test_a_penalty_of_another_letter_is_left_out_and_the_general_list_is_shown():
    moment = "creates an unsafe situation for Pit Lane personnel or another driver"
    verdict, drafter = judge(
        "A car is let go right in front of another one in the race.",
        proposal(rules=[(1, moment)], penalties=[("in the race", 1, STOP_AND_GO)]),
    )
    assert verdict.penalties == [] and len(drafter.prompts) == 1  # word for word, but not for this
    [general] = verdict.general
    assert general.session == "race_or_sprint" and general.citation.article_id == "B1.9.5"


def test_both_lists_if_the_session_is_not_known():
    verdict, _ = judge("A bad release.", proposal(rules=[(1, UNSAFE)], when="not_said"))
    assert [g.session for g in verdict.general] == ["practice_or_qualifying", "race_or_sprint"]


def test_a_rule_that_only_points_to_the_general_list():
    quote = "unnecessarily impedes another driver"
    verdict, _ = judge(
        "He blocked another driver in qualifying.",
        proposal(
            rules=[(1, quote)],
            when="practice_or_qualifying",
            penalties=[("in qualifying", 3, "drop the driver such number of grid positions")],
        ),
        found=(BLOCKING, PRACTICE),
    )
    assert verdict.penalties == []  # those of the list aren't the rule's own
    assert [p.kind for p in verdict.general[0].penalties] == ["lap_deleted", "grid_drop"]


def test_the_financial_rules_have_penalties_of_their_own():
    verdict, _ = judge(
        "A team spends 1% too much.",
        proposal(
            reason="Costs must stay under the cap (Art. D10.3.1).",
            when="other",
            rules=[(1, "exceed the Cost Cap by less than 2%")],
            penalties=[("for this breach", 2, "the Panel shall impose a Financial Penalty")],
        ),
        found=(OVERSPEND, OVERSPEND_PENALTY),
    )
    assert [p.kinds for p in verdict.penalties] == [["financial_penalty"]]
    assert verdict.general == [] and verdict.discretion is None


def test_what_is_allowed_has_no_penalty():
    verdict, _ = judge(
        "A car leaves the pits safely.",
        proposal("allowed", rules=[(1, UNSAFE)], penalties=[("always", 1, STOP_AND_GO)]),
    )
    assert (verdict.penalties, verdict.general, verdict.discretion) == ([], [], None)


def test_a_quote_with_a_gap_gets_a_second_try():
    gap = "F1 Cars must not be released from a garage in an unsafe condition"
    verdict, drafter = judge(
        "Loose wheel.", proposal(rules=[(1, gap)]), proposal(rules=[(1, UNSAFE)])
    )
    assert len(drafter.prompts) == 2 and gap in drafter.prompts[1]
    assert verdict.outcome == "against" and verdict.rules
    assert verdict.usage.input_tokens == 1800  # both calls


def test_no_verdict_without_a_rule_that_can_be_shown():
    made_up = proposal(rules=[(1, "Loose wheels are strictly forbidden at all times")])
    verdict, drafter = judge("Loose wheel.", made_up)
    assert len(drafter.prompts) == 2  # not a third time
    assert (verdict.outcome, verdict.reason, verdict.rules) == ("not_covered", UNCONFIRMED, [])


def test_nothing_about_it():
    verdict, drafter = judge("Loud music.", proposal("not_covered", reason=""))
    assert (verdict.outcome, verdict.reason) == ("not_covered", NOT_FOUND)
    assert len(drafter.prompts) == 1 and verdict.general == [] and verdict.open == []


def test_nobody_is_named():
    verdict, _ = judge(
        "Verstappen leaves the pits with a loose wheel.",
        proposal(
            reason="A car must be safe when it leaves (Art. B1.6.2). Verstappen did not do that.",
            rules=[(1, UNSAFE)],
        ),
    )
    assert verdict.reason == "A car must be safe when it leaves (Art. B1.6.2)."


def test_a_penalty_that_was_ignored_can_be_named():
    serving = make_chunk(
        "B1.9.6",
        "B1.9.6 Serving a Penalty\nIn the case of a Drive-Through Penalty the driver may cross the "
        "Control Line no more than twice before entering the Pit Lane.",
    )
    answer = proposal(
        reason="A driver with a drive-through penalty must come in within two laps (Art. B1.9.6). "
        "Staying out breaks this. Then a stop-and-go penalty follows.",
        rules=[(1, "no more than twice before entering the Pit Lane")],
    )
    ignored = "A driver ignores a drive-through penalty."
    told, _ = judge(ignored, answer, found=(serving,), rules=[*RULES, serving])
    assert told.reason.startswith("A driver with a drive-through penalty must come in")
    assert "stop-and-go" not in told.reason
    other, _ = judge("A driver stays out.", answer, found=(serving,), rules=[*RULES, serving])
    assert "drive-through" not in other.reason


def test_penalties_that_are_not_shown_are_not_mentioned():
    verdict, _ = judge(
        "Loose wheel in the race.",
        proposal(
            reason="It must be safe when it leaves (Art. B1.6.2). That is a drive-through penalty.",
            rules=[(1, UNSAFE)],
        ),
    )
    assert "drive-through" not in verdict.reason


def test_open_facts():
    session = ("In which session was it?", ["It was in qualifying.", "It was in the race."])
    wheel = ("Was the wheel loose?", ["The wheel was loose.", "The wheel was tight."])
    rules = [(1, UNSAFE)]
    asked = lambda **kw: [o.question for o in judge("Loose.", proposal(rules=rules, **kw))[0].open]  # noqa: E731
    assert asked(outcome="depends", open=[wheel]) == [wheel[0]]
    assert asked(open=[session], when="not_said") == [session[0]]
    assert asked(open=[wheel]) == []  # certain, and the session is known: nothing is open
    assert asked(outcome="depends", open=[("Was it loose?", ["Yes."])]) == []  # no choice


def test_words_for_the_sessions():
    assert everyday("during any LTCS") == "during practice or qualifying"
    assert everyday("In a TTCS") == "In the race or sprint"


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("Stand still (Art. B5.11.1a). Wait (Art. B5.11.1).", "Stand still (Art. B5.11.1). Wait."),
        ("Fits (Article B5.13.2c.viii).", "Fits (Art. B5.13.2)."),
        ("Too much (Article D10.3.1 (Overspend Breaches)).", "Too much (Art. D10.3.1)."),
        ("But not here (B3.5.3).", "But not here (Art. B3.5.3)."),
        ("Permitted (Appendix B2).", "Permitted (Appendix B2)."),
        ("Both (Art. B5.13.2, B9.9.9).", "Both (Art. B5.13.2)."),
        ("No rule on it (Art. B1.5.10).", "No rule on it."),
        ("Two (2) sets, a soft (red) one.", "Two (2) sets, a soft (red) one."),
    ],
)
def test_references_are_tidy_and_only_to_what_is_quoted(written, shown):
    quoted = ["B5.11.1", "B5.13.2", "D10.3.1", "B3.5.3", "Appendix B2"]
    assert tidy_references(written, quoted) == shown


def test_a_reference_after_the_full_stop_moves_into_the_sentence():
    verdict, _ = judge(
        "Loose wheel.",
        proposal(reason="A car must be safe. (Art. B1.6.2) It was not.", rules=[(1, UNSAFE)]),
    )
    assert verdict.reason == "A car must be safe (Art. B1.6.2). It was not."


def test_events_tell_how_far_it_is():
    events = []
    stewards = Stewards(Found(RELEASE), ScriptedDrafter(proposal(rules=[(1, UNSAFE)])), RULES)
    stewards.judge("Loose wheel.", on_event=lambda name, data: events.append((name, data)))
    stages = [data["stage"] for name, data in events if name == "stage"]
    assert stages == ["retrieving", "generating", "verifying"]
    assert json.dumps(events)  # can be streamed
