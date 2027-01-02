"""Answers written ahead of time for the questions the web app suggests."""

import json
from datetime import date
from pathlib import Path

import pytest

from fakes import CORPUS
from pitwall.answer import Answerer
from pitwall.evals.dataset import load_questions
from pitwall.evals.records import EvalRecord, JudgeVerdict
from pitwall.ingest.models import Chunk
from pitwall.labels import Relabelling, labels_of, save_labels
from pitwall.library import entry_id
from pitwall.limits import AnswerCache
from pitwall.prepared import (
    Suggested,
    checked,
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


def test_only_the_evals_right_answers_are_used_and_only_while_the_prompt_is_the_same():
    [made], _, _ = run(GOOD)
    supported = JudgeVerdict(verdict="supported", unsupported_claims=[], explanation="")
    right = EvalRecord(
        id="s008",
        setup="hybrid",
        question=DRIVERS.question,
        in_scope=True,
        expected_article_ids=["B1.7.1"],
        refused=False,
        answer=made.response.answer,
        citations=made.response.citations,
        cited_article_ids=["B1.7.1"],
        citation_correct=True,
        prompt_sha=made.prompt_sha,
        judge=supported,
    )
    others = [
        {"judge": None},  # nobody checked it
        {"judge": supported.model_copy(update={"verdict": "partially_supported"})},
        {"left_out": ["the fifth driver"]},
        {"citation_correct": False},
        {"prompt_sha": "older"},
        {"in_scope": False},
        {"dropped_claims": ["In 2027 it is five."]},
    ]
    records = [right, *(right.model_copy(update={"id": "x"} | o) for o in others)]
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(GOOD))
    [saved] = checked(records, {}, answerer, DAY)
    assert (saved.slug, saved.response.prepared_on) == ("s008", DAY)
    assert saved.response.read == made.response.read != []
    later = date(2026, 12, 30)  # the date says when the answer was written, not saved
    assert checked(records, {"s008": saved}, answerer, later) == [saved]

    # a new issue with the same words: kept, and still kept without the labels of that update
    _, _, answerer, labels = after_update(renumbered(), [made])
    [kept] = checked(records, {"s008": saved}, answerer, later, labels)
    assert kept.prompt_sha != saved.prompt_sha and kept.response.prepared_on == DAY
    assert [c.page for c in kept.response.citations] == [99]
    after = Relabelling(texts=labels.texts)
    assert checked(records, {"s008": kept}, answerer, later, after) == [kept]
    assert checked(records, {}, answerer, later, after) == []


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
    saved = [
        a
        for path in ("web/data/answers.json", "data/checked_answers.json")
        for a in load_saved(ROOT / path)
    ]
    for a in saved:
        assert quotes_hold(a.response, lambda e: [c for c in chunks if entry_id(c) == e]), a.slug


def test_checked_answers_are_to_eval_questions_as_they_are_now():
    questions = {q.id: q.question for q in load_questions(ROOT / "evals/questions.jsonl", "all")}
    saved = load_saved(ROOT / "data/checked_answers.json")
    assert len(saved) > 100
    for a in saved:
        assert questions[a.slug] == a.response.question and not a.response.refused
        assert a.response.citations and a.response.prepared_on


def test_the_answer_that_the_live_test_asks_for_is_stored():
    """An answer is left out of the store while its question waits to be asked with a new search.
    This one was missing once, and only the live site showed it."""
    asked = "How long can the wheelbase of the car be?"
    assert asked in (ROOT / "web/e2e/smoke.spec.ts").read_text()
    saved = load_saved(ROOT / "data/checked_answers.json")
    found = AnswerCache(0, [a.response for a in saved], season=2027).alike(asked)
    assert "What is the maximum wheelbase of the car?" in [r.question for r in found[:1]]


def test_cache_finds_a_suggested_question_however_it_is_typed():
    answers, _, _ = run(GOOD)
    cache = AnswerCache(0, [a.response for a in answers])
    assert cache.get("  how many DRIVERS ").prepared_on == DAY


# --- after an update of the regulations (pitwall.update) --------------------------------


def renumbered(**kw):
    """The rule as another issue prints it."""
    [rule] = [c for c in CORPUS if c.chunk_id == "sporting:B1.7.1"]
    return rule.model_copy(update={"issue": "Issue 10", "page_start": 99} | kw)


def after_update(chunk, saved, **kw):
    """The answers for the new issue, given those saved for the old one."""

    class NewIssue(StubRetriever):
        def search(self, query, k=5):
            return [h.model_copy(update={"chunk": chunk}) for h in super().search(query, k)]

    gen = ScriptedGenerator(GOOD)
    answerer = Answerer(NewIssue(["sporting:B1.7.1"]), gen)
    labels = Relabelling(before=labels_of(CORPUS), texts={entry_id(chunk): [chunk]})
    saved = {a.slug: a.model_copy(deep=True) for a in saved}
    [answer], _ = prepare([DRIVERS], saved, answerer, date(2027, 2, 1), labels=labels, **kw)
    return answer, len(gen.prompts), answerer, labels


def test_an_answer_is_kept_when_only_the_issue_and_the_page_are_others():
    [old], _, _ = run(GOOD)
    new, calls, answerer, _ = after_update(renumbered(), [old])
    assert calls == 0 and new.response.answer == old.response.answer
    assert new.response.prepared_on == DAY  # it wasn't written again
    assert [c.page for c in new.response.citations] == [99]  # but its link opens the right page
    # and it is known by the prompt of the new issue from now on
    assert new.prompt_sha != old.prompt_sha
    assert prepare([DRIVERS], {"drivers": new}, answerer, DAY) == ([new], [])


def test_an_answer_is_written_again_when_the_rule_says_something_else():
    [old], _, _ = run(GOOD)
    [rule] = [c for c in CORPUS if c.chunk_id == "sporting:B1.7.1"]
    new, calls, _, _ = after_update(renumbered(text=f"{rule.text} Or three."), [old])
    assert calls == 1 and new.response.prepared_on == date(2027, 2, 1)


def test_a_quote_has_the_page_of_its_own_part_of_a_long_article():
    """The answer reads the parts as one text, so its citation can name either of them."""
    first = renumbered(text="B1.7.1 The first page says this.", page_start=30)
    second = renumbered(text="The next one says that.", chunk_id="sporting:B1.7.1#2", page_start=31)
    labels = Relabelling(texts={"sporting:B1.7.1": [first, second]})
    [saved], _, _ = run(GOOD)
    [citation] = saved.response.citations
    for chunk_id in ("sporting:B1.7.1", "sporting:B1.7.1#2"):
        for quote, page in (("The first page says", 30), ("one says that", 31), ("gone", 7)):
            quoted = citation.model_copy(update=dict(chunk_id=chunk_id, quote=quote, page=7))
            assert labels.on_its_page(quoted).page == page


def test_labels_are_only_those_of_an_update(tmp_path):
    before, chunks = tmp_path / "labels.json", tmp_path / "chunks.jsonl"
    chunks.write_text(renumbered().model_dump_json() + "\n")
    now = {"sporting:B1.7.1": [renumbered()]}
    assert Relabelling.load(before, chunks) == Relabelling(texts=now)  # no update was made here
    save_labels(before, labels_of(CORPUS))
    assert Relabelling.load(before, chunks) == Relabelling(labels_of(CORPUS), now)
