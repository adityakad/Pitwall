"""What the web app's evals page is built from."""

import json
from pathlib import Path

import pytest

from pitwall.answer.models import Citation, Usage
from pitwall.evals.dataset import EvalQuestion, load_questions
from pitwall.evals.publish import Run, in_full, load_history, outcome, publish, write
from pitwall.evals.records import EvalRecord, JudgeVerdict

ROOT = Path(__file__).resolve().parents[1]


def cited(chunk_id: str, article_id: str) -> Citation:
    return Citation(
        article_id=article_id,
        chunk_id=chunk_id,
        document="sporting",
        document_title="2027 F1 Regulations - Section B [Sporting]",
        title=None,
        page=1,
        quote="Four.",
    )


def record(qid="s1", verdict="supported", **kw) -> EvalRecord:
    judge = JudgeVerdict(verdict=verdict, unsupported_claims=[], explanation="Says more.")
    values = {
        "id": qid,
        "setup": "hybrid",
        "question": "How many?",
        "in_scope": True,
        "expected_article_ids": ["B1.7.1"],
        "hit_rank": 1,
        "refused": False,
        "answer": "Four.",
        "cited_article_ids": ["B1.7.1"],
        "citation_correct": True,
        "judge": judge,
        "judge_model": "judge",
        "model": "gemini-3.5-flash-lite",
        "usage": Usage(model="gemini-3.5-flash-lite", input_tokens=1000, output_tokens=100),
        "latency_ms": 1500.0,
    }
    return EvalRecord(**(values | kw))


REFUSED = {"refused": True, "citation_correct": False, "judge": None, "cited_article_ids": []}
OUTSIDE = {"in_scope": False, "expected_article_ids": [], "hit_rank": None, "judge": None}


@pytest.mark.parametrize(
    ("rec", "result"),
    [
        (record(), "right"),
        (record(verdict="partially_supported"), "doubtful"),
        (record(must_say=["four", "more in 2026"], left_out=["more in 2026"]), "incomplete"),
        (record(must_say=["four"], left_out=[]), "right"),
        (record(must_say=["four"]), "right"),  # not checked
        (record(verdict="partially_supported", left_out=["four"]), "doubtful"),
        (record(citation_correct=False, left_out=["four"]), "other_article"),
        (record(citation_correct=False), "other_article"),
        (record(**REFUSED), "missed"),
        (record(**(REFUSED | OUTSIDE)), "refused"),
        (record(**(OUTSIDE | {"citation_correct": None})), "invented"),
        (record(error="503 UNAVAILABLE", refused=None), "failed"),
    ],
)
def test_every_question_has_one_outcome(rec, result):
    assert outcome(rec) == result


def test_a_run_is_counted_added_to_the_history_once_and_written(tmp_path):
    records = [
        record(),
        record("s2", hit_rank=None, **REFUSED),
        record("s3", **(REFUSED | OUTSIDE)),
        record("s4", error="503 UNAVAILABLE"),  # the model wasn't there: not counted
        record("e1", verdict="unsupported", false_changes=["2027"]),
        record("e2", must_say=["four", "or five"], left_out=["or five"]),
        record("e3", must_say=["four"], left_out=[]),
        record("n1", must_say=["four"], citations=[cited("sporting:B8.2.7@2027", "B8.2.7")]),
    ]
    before = Run(date="2026-12-17", commit="a", name="First", changed="-")
    history = [before]
    for name in ("Draft", "Second"):  # published twice, with a better name
        history, page = publish(
            records, history, date="2026-12-22", commit="b", name=name, changed="The glossary."
        )
    assert [r.name for r in history] == ["First", "Second"]
    rulebook, everyday = history[-1].rulebook, history[-1].everyday
    assert (rulebook.found, rulebook.cited, rulebook.faithful) == ((1, 2), (1, 2), (1, 1))
    assert (rulebook.refused, rulebook.false_changes) == ((1, 1), 0)
    assert (everyday.faithful, everyday.refused, everyday.false_changes) == ((2, 3), None, 1)
    assert (everyday.complete, rulebook.complete) == ((1, 2), None)
    assert history[-1].next_season.complete is None  # there are facts, but no check
    assert history[-1].next_season.cited == (1, 1) and history[0].next_season is None

    write(history, page, tmp_path / "history.json", tmp_path / "evals.json")
    assert load_history(tmp_path / "history.json") == history
    saved = json.loads((tmp_path / "evals.json").read_text())
    assert saved["p50_ms"] == 1500 and saved["model"] == "gemini-3.5-flash-lite"
    asked = {q["id"]: q for q in saved["questions"]}
    assert asked["s1"]["judge"] is None and asked["e1"]["judge"] == "Says more."
    assert asked["e2"]["left_out"] == ["or five"] and asked["s1"]["left_out"] == []
    assert asked["s4"]["outcome"] == "failed" and asked["s4"]["answer"] is None
    assert (asked["n1"]["group"], asked["n1"]["cited"]) == ("next_season", ["B8.2.7@2027"])


def test_a_question_that_failed_is_shown_as_left_out():
    asked = [
        EvalQuestion(id=i, question=f"{i}?", in_scope=True, expected_article_ids=["B1"])
        for i in ("s2", "s1")
    ]
    full = in_full([record("s1")], asked)
    assert [(r.id, outcome(r)) for r in full] == [("s2", "failed"), ("s1", "right")]


def test_the_published_page_matches_the_questions_and_the_history():
    page = json.loads((ROOT / "web/data/evals.json").read_text())
    assert page["runs"] == json.loads((ROOT / "evals/history.json").read_text())
    dataset = load_questions(ROOT / "evals/questions.jsonl", "all")
    assert {q["id"]: q["question"] for q in page["questions"]} == {
        q.id: q.question for q in dataset
    }
    assert page["unreviewed"] == sum(not q.reviewed for q in dataset)
