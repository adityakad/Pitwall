"""Does an answer leave out something that matters? (pitwall.evals.completeness)"""

import json

import pytest

from pitwall.answer import Answerer
from pitwall.answer.models import Usage
from pitwall.evals.completeness import (
    BATCH,
    Statement,
    build_prompt,
    check_facts,
    left_out,
    needs_check,
)
from pitwall.evals.dataset import EvalQuestion
from pitwall.evals.metrics import compute_metrics
from pitwall.evals.records import EvalRecord
from pitwall.evals.report import render
from pitwall.evals.runner import QuotaExhaustedError, load_cached, run_setup
from pitwall.evals.thresholds import Thresholds, check
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm
from test_evals import Overloaded

THREE, EXTRA = "three", "one more in 2026"
FULL = "Yes: no more than 3 engines (ICE), and one additional unit in 2026 (Art. B8.2.3)."


def record(qid="s1", answer=FULL, must_say=(THREE, EXTRA), **kw) -> EvalRecord:
    values = {
        "setup": "stub",
        "question": "How many engines?",
        "in_scope": True,
        "expected_article_ids": ["B8.2.2"],
        "refused": False,
        "citation_correct": True,
        "latency_ms": 1000.0,
    }
    return EvalRecord(id=qid, answer=answer, must_say=list(must_say), **(values | kw))


def said(fact, words, stated=True, qid="s1") -> Statement:
    return Statement(id=qid, fact=fact, words=words, stated=stated)


class FakeExaminer:
    """Finds a fact stated when `finds` has words for it that are in the answer."""

    model = "fake-examiner"

    def __init__(self, finds=None, failures=()):
        self.finds = finds or {THREE: "3 engines", EXTRA: "one additional unit in 2026"}
        self.failures = list(failures)
        self.groups = []

    def examine(self, records):
        if self.failures and (failure := self.failures.pop(0)):
            raise failure
        self.groups.append([r.id for r in records])
        found = []
        for r in records:
            for n, fact in enumerate(r.must_say, start=1):
                words = self.finds.get(fact, "")
                stated = words in r.answer and bool(words)
                found.append(said(n, words if stated else "", stated, r.id))
        return found, Usage(model=self.model)


# --- one answer ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("statements", "missing"),
    [
        ([said(1, "no more than 3 engines"), said(2, "one additional unit in 2026")], []),
        ([said(1, "3 Engines (ICE),"), said(2, "", stated=False)], [EXTRA]),
        ([said(1, "Yes"), said(2, "one additional unit ... (Art. B8.2.3)")], []),
        ([said(1, "3 engines")], None),  # no word about the second fact
        ([said(1, "3 engines"), said(2, "one more unit in 2026")], None),  # not in the answer
        ([said(1, "3 engines"), said(2, "in 2026 ... one additional unit")], None),  # wrong order
        ([said(1, "3 engines"), said(2, " ... ")], None),  # no words at all
        ([said(1, "3 engines"), said(2, "one additional unit", qid="s2")], None),
    ],
)
def test_a_fact_is_stated_only_in_words_that_are_in_the_answer(statements, missing):
    assert left_out(record(), statements) == missing


def test_words_may_skip_the_source_between_two_sentences():
    # Seen in the eval: right words, without the "(Art. ...)" in the middle.
    answer = "First places count (Art. A2.1.4.c.i). If equal, second places (Appendix B1 (c))."
    one = record(answer=answer, must_say=["second places come next"])
    assert left_out(one, [said(1, "First places count. If equal, second places")]) == []
    assert left_out(one, [said(1, "First places count (Art. A2.1.4.c.i). If equal")]) == []
    assert left_out(one, [said(1, "First places count. If not, second places")]) is None


def test_the_examiner_reads_the_answer_and_the_facts():
    prompt = build_prompt([record(), record("s2", answer="Three.")])
    assert prompt.count("Question: How many engines?") == 2
    assert f"ID: s1\n{'Question: How many engines?'}\nAnswer: {FULL}" in prompt
    assert "Facts:\n1. three\n2. one more in 2026" in prompt


# --- many answers -------------------------------------------------------------------


def test_only_answers_are_checked():
    assert needs_check(record())
    assert not needs_check(record(refused=True))
    assert not needs_check(record(refused=None))  # retrieval only
    assert not needs_check(record(error="503"))
    assert not needs_check(record(must_say=()))


def test_answers_are_checked_in_groups_and_once():
    records = [record(f"s{n}", answer="3 engines." if n == 4 else FULL) for n in range(BATCH + 2)]
    examiner = FakeExaminer()
    check_facts(records, examiner)
    assert [len(g) for g in examiner.groups] == [BATCH, 2]
    assert [r.id for r in records if r.left_out] == ["s4"] and records[4].left_out == [EXTRA]
    check_facts(records, examiner)
    assert len(examiner.groups) == 2  # nothing has changed
    records[0].answer = "3 engines."
    records[1].must_say = [THREE]
    check_facts(records, examiner)
    assert examiner.groups[2:] == [["s0", "s1"]]
    assert (records[0].left_out, records[1].left_out) == ([EXTRA], [])


def test_what_is_not_settled_is_asked_again_alone_and_then_left():
    class Vague(FakeExaminer):
        def examine(self, records):
            statements, usage = super().examine(records)
            return [s for s in statements if s.id != "s2"], usage

    records = [record("s1"), record("s2"), record("s3")]
    examiner = Vague()
    check_facts(records, examiner)
    assert examiner.groups == [["s1", "s2", "s3"], ["s2"]]
    assert [r.left_out for r in records] == [[], None, []]


# --- in a run -------------------------------------------------------------------------


def run(tmp_path, examiner, answer="Four drivers (Art. B1.7.1).", **kw):
    asked = [
        EvalQuestion(
            id="s1",
            question="How many drivers?",
            in_scope=True,
            expected_article_ids=["B1.7"],
            must_say=["four", "any of them may score points"],
        ),
        EvalQuestion(id="o1", question="Who won?", in_scope=False, expected_article_ids=[]),
    ]
    retriever = StubRetriever(["sporting:B1.7.1"])
    generator = ScriptedGenerator(llm(answer=answer, citations=[(1, DRIVERS_QUOTE)]))
    answerer = Answerer(retriever, generator)
    pauses = []
    records = run_setup(
        retriever,
        asked,
        tmp_path / "stub.jsonl",
        answerer,
        examiner=examiner,
        retry_after=(60, 180),
        sleep=pauses.append,
        **kw,
    )
    return records, pauses, generator


def test_a_run_finds_and_saves_what_is_left_out(tmp_path):
    examiner = FakeExaminer({"four": "Four drivers"})
    records, _, _ = run(tmp_path, examiner)
    assert records[0].left_out == ["any of them may score points"]
    assert records[1].left_out is None and examiner.groups == [["s1"]]  # not the one outside
    assert load_cached(tmp_path / "stub.jsonl")["s1"].left_out == records[0].left_out
    _, _, generator = run(tmp_path, examiner)
    assert (len(examiner.groups), len(generator.prompts)) == (1, 0)  # all of it is reused

    metrics = compute_metrics("stub", records)
    assert (metrics.completeness, metrics.n_unchecked) == (0.0, 0)
    report = render([metrics], {"stub": records}, dataset="d", model="m", judge_model="j")
    assert "**Left something out**" in report
    assert "- `s1` How many drivers? Not stated: any of them may score points" in report


def test_the_check_is_tried_again_when_the_model_was_not_there(tmp_path):
    failures = [Overloaded("high demand"), Overloaded("high demand")]
    records, pauses, generator = run(tmp_path, FakeExaminer(failures=failures))
    assert pauses == [60, 180] and records[0].left_out is not None
    assert len(generator.prompts) == 2  # the answers were not written again


def test_a_check_that_never_happened_fails_the_gate_but_keeps_the_answers(tmp_path):
    records, _, _ = run(tmp_path, FakeExaminer(failures=[Overloaded("high demand")] * 3))
    assert records[0].error is None and records[0].left_out is None
    gate = Thresholds(setup="stub", min={"completeness": 0.5})
    assert check(gate, [compute_metrics("stub", records)]) == [
        "completeness was not measured (floor 0.500)"
    ]
    some = [records[0], record(left_out=[])]
    assert check(gate, [compute_metrics("stub", some)]) == [
        "1 answers weren't checked for what they leave out"
    ]
    report = render(
        [compute_metrics("stub", some)],
        {"stub": some},
        dataset="d",
        model="m",
        judge_model="j",
    )
    assert "weren't checked for what they leave out:** `s1`\n" in report


def test_a_used_up_quota_stops_the_check_and_keeps_the_answers(tmp_path):
    gone = RuntimeError("429 RESOURCE_EXHAUSTED quotaId: 'PerDay'")
    with pytest.raises(QuotaExhaustedError):
        run(tmp_path, FakeExaminer(failures=[gone]))
    saved = [json.loads(line) for line in (tmp_path / "stub.jsonl").read_text().splitlines()]
    assert all(r["answer"] and r["error"] is None for r in saved)


def test_our_own_errors_are_not_hidden(tmp_path):
    with pytest.raises(KeyError):
        run(tmp_path, FakeExaminer(failures=[KeyError("bug")]))
