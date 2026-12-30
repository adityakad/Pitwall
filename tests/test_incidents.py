"""Questions to the chat about what a driver did, and what follows from it."""

import pytest

from fakes import make_chunk
from pitwall.answer.context import Context
from pitwall.answer.incidents import (
    phrases_asked_about,
    place_gained_off_track,
    session_asked_about,
)
from pitwall.answer.prompt import about_the_incident, build_prompt
from pitwall.retrieval.base import RetrievedChunk
from pitwall.stewards.prompt import build_prompt as verdict_prompt

OFF_TRACK = make_chunk(
    "B1.8.6",
    "B1.8.6 Drivers may not leave the track without a justifiable reason. The driver may re-join "
    "without gaining any lasting advantage.",
    "Driving",
)
YELLOW = make_chunk(
    "B1.8.4",
    "B1.8.4 Any driver passing through a waved yellow flag marshalling sector must slow down, or "
    "a 5-Second Penalty will be imposed.",
    "Driving",
)
BLAME = make_chunk(
    "B1.9.3",
    "B1.9.3 Imposition of Penalties\nUnless it is clear to the stewards that a driver was wholly "
    "or predominantly to blame for an Incident no penalty will be imposed.",
    "Imposition of Penalties",
)
PRACTICE = make_chunk(
    "B1.9.4",
    "B1.9.4 Penalties for Incident(s) during a LTCS\nThe Stewards may delete a driver's lap time.",
    "Penalties for Incident(s) during a LTCS",
)
RACE = make_chunk(
    "B1.9.5",
    "B1.9.5 Penalties for Incident(s) during a TTCS\nThe stewards may impose any one of these:\n"
    "a. A five (5) second time penalty.\nb. A Driver reprimand.",
    "Penalties for Incident(s) during a TTCS",
)
OTHER = make_chunk("B7.2.4", "B7.2.4 Overtake mode is available on the whole track.", "Overtake")
CONTEXT = Context([OFF_TRACK, YELLOW, BLAME, PRACTICE, RACE, OTHER])


def read(question: str, *found) -> list[str]:
    hits = [RetrievedChunk(chunk=c, score=1.0) for c in found]
    return CONTEXT.with_the_rule(question, hits)


def ids(hits: list[RetrievedChunk]) -> list[str]:
    return [h.chunk.article_id for h in hits]


@pytest.mark.parametrize(
    "question",
    [
        "what happens if a driver overtakes off of racing track",
        "What happens if a driver overtakes off the racing track?",
        "Can a driver overtake outside the track limits?",
        "Is it legal to pass another car by going off the track?",
        "Does a driver have to give the position back after overtaking off track?",
        "A driver cuts a corner and gains a place. What is the penalty?",
        "What happened if a driver overtook off the track?",
    ],
)
def test_overtaking_off_the_track_leads_to_the_rule_and_the_penalties(question):
    hits = read(question, OTHER)
    assert ids(hits) == ["B1.8.6", "B7.2.4", "B1.9.3", "B1.9.5"]  # a place is gained in a race
    told = about_the_incident(question, hits)
    assert "PASSAGE 1 has the rule" in told and "keeping the place is against this rule" in told
    assert "in race or sprint those in PASSAGE 4" in told
    assert told in build_prompt(question, hits)


def test_what_search_found_is_not_read_twice():
    question = "What happens if a driver overtakes off the track?"
    assert ids(read(question, OTHER, OFF_TRACK, RACE)) == ["B7.2.4", "B1.8.6", "B1.9.5", "B1.9.3"]


def test_a_rule_with_its_own_penalty_needs_no_list():
    question = "What happens if a driver ignores yellow flags?"
    hits = read(question, OTHER)
    assert ids(hits) == ["B1.8.4", "B7.2.4"]
    assert "stewards decide" not in about_the_incident(question, hits)


def test_the_list_is_the_one_for_the_session():
    assert ids(read("What happens if a driver leaves the track in qualifying?")) == [
        "B1.8.6",
        "B1.9.3",
        "B1.9.4",
    ]
    asked = "What is the penalty for exceeding track limits?"
    assert ids(read(asked)) == ["B1.8.6", "B1.9.3", "B1.9.4", "B1.9.5"]
    assert session_asked_about(asked) is None


KEPT = "driver may not gain a lasting advantage by leaving the track"


@pytest.mark.parametrize(
    ("question", "begins"),
    [
        ("What happens if a driver overtakes off the track?", f"That is not allowed: a {KEPT}"),
        ("A driver cuts a corner and gains a place. What now?", None),  # asks for no penalty
        ("A driver cuts a corner and gains a place. What is the penalty?", KEPT),
        (
            "Does a driver have to give the position back after passing off track?",
            f'neither yes nor no. Begin the answer with "A {KEPT}',
        ),
        (
            "Must a driver return a place gained by cutting a corner?",
            f'neither yes nor no. Begin the answer with "A {KEPT}',
        ),
        ("What is the penalty for exceeding track limits?", "That is not allowed: "),
        ("What happens if a driver causes a collision?", "The stewards can give a penalty if"),
        ("Can a driver overtake off the track?", None),  # a question for yes or no
    ],
)
def test_an_answer_begins_with_the_rule_as_what_it_is(question, begins):
    """It forbids keeping a place, orders nothing, and the one on blame doesn't forbid at all."""
    last = about_the_incident(question, read(question)).split("\n")[-1]
    assert ("Begin the answer with" in last) == (begins is not None)
    assert begins is None or begins in last


@pytest.mark.parametrize(
    "question",
    [
        "What counts as going off the track?",  # search finds this, and no penalty was asked for
        "Who must the Race Director stay in radio contact with while cars are allowed on track?",
        "What happens if a team spends 1% more than the cost cap allows?",
        "What's the punishment for using too many engine parts?",  # not something a driver did
        "Must a driver return to the pit lane after a red flag?",
        "How long is the race?",
    ],
)
def test_other_questions_are_read_as_before(question):
    assert phrases_asked_about(question) == []
    assert ids(read(question, OTHER)) == ["B7.2.4"]
    assert about_the_incident(question, read(question, OTHER)) == ""


def test_nothing_is_added_when_the_rules_dont_have_it():
    bare = Context([OTHER])
    found = [RetrievedChunk(chunk=OTHER, score=1.0)]
    question = "What happens if a driver overtakes off the track?"
    assert bare.with_the_rule(question, found) == found
    assert about_the_incident(question, found) == ""


def test_a_verdict_is_told_what_gaining_a_place_is():
    hits = [RetrievedChunk(chunk=OFF_TRACK, score=1.0)]
    told = "is an advantage gained by leaving the track"
    assert told in verdict_prompt("A driver overtakes another car off the racing track.", hits)
    assert told in verdict_prompt("A car goes off the circuit and comes back ahead.", hits)
    assert told not in verdict_prompt("A driver leaves the track and hits a wall.", hits)
    told = verdict_prompt("He overtakes me off the track.", hits)
    assert "take it that it wasn't" in told and '"Was the place given back?"' in told
    assert "may not gain a lasting advantage" in told


def test_who_is_pushed_off_gains_nothing():
    assert place_gained_off_track("Verstappen pushes Norris off the track while overtaking.") == ""
