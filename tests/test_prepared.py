"""Answers written ahead of time for the questions the web app suggests."""

import json
from datetime import date
from pathlib import Path

import pytest

from fakes import CORPUS
from pitwall.answer import Answerer
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id
from pitwall.limits import AnswerCache
from pitwall.prepared import (
    Suggested,
    load_saved,
    load_suggested,
    prepare,
    quotes_hold,
    servable,
    write,
)
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 22)
DRIVERS = Suggested(slug="drivers", question="How many drivers?")
MONACO = Suggested(slug="monaco", question="Who won in Monaco?", refused=True)
GOOD = llm(answer="Four (Art. B1.7.1).", citations=[(1, DRIVERS_QUOTE)])


def parts(eid):
    return [c for c in CORPUS if entry_id(c) == eid]


def run(answer, questions=(DRIVERS,), saved=(), **kw):
    gen = ScriptedGenerator(answer)
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), gen)
    answers, failed = prepare(questions, {a.slug: a for a in saved}, answerer, DAY, **kw)
    return answers, failed, gen


def test_answers_come_from_the_real_pipeline_and_are_kept(tmp_path):
    answers, failed, _ = run(GOOD)
    [a] = answers
    assert failed == [] and a.response.prepared_on == DAY
    assert a.response.citations[0].quote == DRIVERS_QUOTE  # checked, like any answer
    write(tmp_path / "answers.json", answers)
    assert load_saved(tmp_path / "answers.json") == answers

    again, _, gen = run(GOOD, saved=answers)
    assert again == answers and gen.prompts == []  # nothing changed: no call
    [older] = [a.model_copy(deep=True) for a in answers]
    older.response.read = []  # saved before answers told how they were found
    again, _, gen = run(GOOD, saved=[older])
    assert again[0].response.read == a.response.read != [] and gen.prompts == []
    _, _, gen = run(GOOD, saved=answers, again=["drivers"])
    assert len(gen.prompts) == 1
    reworded = DRIVERS.model_copy(update={"question": "How many drivers may a team use?"})
    _, _, gen = run(GOOD, questions=[reworded], saved=answers)
    assert len(gen.prompts) == 1


@pytest.mark.parametrize(
    ("question", "answer", "why"),
    [
        (DRIVERS, llm(supported=False), "refused"),
        (MONACO, GOOD, "answered, though"),
        (
            DRIVERS,
            llm(answer="Four (Art. B1.7.1).", citations=[(1, DRIVERS_QUOTE), (1, "made up")]),
            "left out ['made up']",
        ),
    ],
)
def test_a_poor_answer_is_reported_and_never_replaces_a_good_one(question, answer, why):
    [old], _, _ = run(GOOD)
    old = old.model_copy(update={"slug": question.slug, "prompt_sha": "older"})
    answers, [failure], _ = run(answer, questions=[question], saved=[old])
    assert why in failure and answers == [old]
    assert run(answer, questions=[question])[0] == []  # and is not saved for want of one


def test_a_run_cut_short_keeps_what_it_has():
    class Quota(ScriptedGenerator):
        def generate(self, system, prompt):
            if self.prompts:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return super().generate(system, prompt)

    later = [DRIVERS.model_copy(update={"slug": s}) for s in ("second", "third")]
    [old], _, _ = run(GOOD)
    third = old.model_copy(update={"slug": "third", "prompt_sha": "older"})
    saves = []
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), Quota(GOOD))
    with pytest.raises(RuntimeError):
        prepare([DRIVERS, *later], {"third": third}, answerer, DAY, save=saves.append)
    assert [[a.slug for a in s] for s in saves] == [["drivers", "third"]]


def test_an_answer_whose_quote_is_gone_is_not_served(tmp_path):
    answers, _, _ = run(GOOD)
    path = tmp_path / "answers.json"
    write(path, answers)
    assert [r.answer for r in servable(path, parts)] == ["Four (Art. B1.7.1)."]
    assert servable(path, lambda _: []) == []  # the article is gone from the latest issue
    assert servable(tmp_path / "none.json", parts) == []


# --- the committed files --------------------------------------------------------------


def test_every_suggested_question_has_an_answer():
    suggested = load_suggested(ROOT / "web/data/suggested.json")
    saved = {a.slug: a.response for a in load_saved(ROOT / "web/data/answers.json")}
    assert len({s.slug for s in suggested}) == len(suggested) == len(saved)
    for s in suggested:
        assert saved[s.slug].question == s.question
        assert saved[s.slug].refused == s.refused
        assert bool(saved[s.slug].citations) != s.refused


def test_saved_quotes_are_in_the_regulations():
    chunks_path = ROOT / "data/processed/chunks.jsonl"
    if not chunks_path.exists():
        pytest.skip("chunks.jsonl not built")
    chunks = [Chunk.model_validate(json.loads(line)) for line in chunks_path.open()]
    for a in load_saved(ROOT / "web/data/answers.json"):
        assert quotes_hold(a.response, lambda e: [c for c in chunks if entry_id(c) == e]), a.slug


def test_cache_finds_a_suggested_question_however_it_is_typed():
    answers, _, _ = run(GOOD)
    cache = AnswerCache(0, [a.response for a in answers])
    assert cache.get("  how many DRIVERS ").prepared_on == DAY
