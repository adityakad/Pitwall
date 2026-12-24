"""Mistakes planted in right answers, to see whether the judge finds them."""

import json

import pytest

from fakes import CORPUS
from pitwall.answer.models import Citation, Usage
from pitwall.evals.completeness import Statement
from pitwall.evals.planted import Planted, _changed, check, choose, page, plant, reuse, rounds
from pitwall.evals.records import EvalRecord, JudgeVerdict
from pitwall.retrieval.base import RetrievedChunk

RULES = "The minimum mass is 726kg in Qualifying. In all other sessions it is 724kg."
ANSWER = (
    "In Qualifying the minimum mass must be 726kg (Art. C4.1). "
    "In all other sessions it is 724kg (Art. C4.1)."
)


def cite(**kw):
    values = {"article_id": "C4.1", "chunk_id": "technical:C4.1", "document": "technical"}
    return Citation(**values, document_title="", title=None, page=1, quote="", **kw)


def rule(chunk_id="technical:C4.1"):
    chunk = CORPUS[0].model_copy(update={"chunk_id": chunk_id, "text": RULES})
    return RetrievedChunk(chunk=chunk, score=1.0)


def record(qid="t062", answer=ANSWER, verdict="supported", **kw):
    values = {
        "setup": "hybrid",
        "question": "What is the minimum mass?",
        "in_scope": True,
        "expected_article_ids": ["C4.1"],
        "refused": False,
        "citation_correct": True,
        "citations": [cite()],
        "must_say": ["724 kg", "726 kg in Qualifying"],
        "left_out": [],
        "judge": JudgeVerdict(verdict=verdict, unsupported_claims=[], explanation=""),
    }
    return EvalRecord(id=qid, answer=answer, **(values | kw))


@pytest.mark.parametrize(
    ("kind", "answer", "mistake"),
    [
        ("number", ANSWER.replace("726", "727"), "726 became 727"),
        ("opposite", ANSWER.replace("must", "need not"), '"must" became "need not"'),
        ("later", f"{ANSWER} From 2028, this rule no longer applies.", None),
        ("missing", "In Qualifying the minimum mass must be 726kg (Art. C4.1).", "724 kg"),
    ],
)
def test_each_kind_of_mistake(kind, answer, mistake):
    made, what = plant(record(), kind, RULES)
    assert made == answer
    assert what == mistake or mistake is None


def test_a_mistake_is_only_planted_where_it_is_one():
    no_numbers = record(answer="It must be weighed (Art. C4.1, 2027 version).", must_say=["yes"])
    assert plant(no_numbers, "number", RULES) is None  # an article's number or a year isn't one
    assert plant(no_numbers, "missing", RULES) is None
    assert plant(record(answer="It is 726kg."), "opposite", RULES) is None
    changes = record(citations=[cite(applies_until=2027)])  # then "no longer from 2028" is true
    assert plant(changes, "later", RULES) is None
    one = record(answer="At least 724kg (Art. C4.1).")
    assert plant(one, "missing", RULES) is None  # nothing would be left of it


def test_only_answers_that_passed_are_used_and_always_the_same_ones():
    records = [record(f"t{i:03}") for i in range(9)]
    records += [record("bad", verdict="unsupported"), record("gap", left_out=["724 kg"])]
    first, again = (choose(records, lambda r: [rule()], each=3) for _ in range(2))
    assert first == again and not {"bad", "gap"} & {p.id for p in first}
    assert [p.kind for p in first] == [
        k for k in ("number", "opposite", "extra", "later", "missing") for _ in range(3)
    ]
    # without a rule that the answer cites, the judge would doubt it for that alone
    assert choose(records, lambda r: [rule("technical:C4.2")], each=3) == []


class SharpJudge:
    model = "fake-judge"

    def __init__(self):
        self.asked = []

    def judge(self, question, answer, passages):
        self.asked.append(answer)
        verdict = "supported" if "need not" in answer else "partially_supported"
        found = JudgeVerdict(verdict=verdict, unsupported_claims=[], explanation="Not there.")
        return found, Usage(model=self.model)


class SharpExaminer:
    model = "fake-judge"

    def examine(self, records):
        found = [
            Statement(id=r.id, fact=n, words="726kg", stated="726" in fact)
            for r in records
            for n, fact in enumerate(r.must_say, start=1)
        ]
        return found, Usage(model=self.model)


def test_what_is_caught_is_counted_and_never_asked_twice():
    records = {r.id: r for r in (record(), record("t063"))}
    planted = choose(records.values(), lambda r: [rule()], each=2)
    judge, saves = SharpJudge(), []
    check(
        planted, records, lambda r: [rule()], judge, SharpExaminer(), save=lambda: saves.append(1)
    )
    result = page(planted, judge.model, "2026-12-24")
    assert {k["kind"]: (k["caught"], k["of"]) for k in result["kinds"]} == {
        "number": (2, 2),
        "opposite": (0, 2),
        "extra": (2, 2),
        "later": (2, 2),
        "missing": (2, 2),
    }
    [opposite] = [k for k in result["kinds"] if k["kind"] == "opposite"]
    assert opposite["missed"][0]["mistake"] == '"must" became "need not"'
    assert len(judge.asked) == 8 and len(saves) == 9

    saved = [Planted.model_validate_json(p.model_dump_json()) for p in planted]
    later = choose(records.values(), lambda r: [rule()], each=2)
    reuse(later, saved)
    check(later, records, lambda r: [rule()], judge, SharpExaminer())
    assert len(judge.asked) == 8 and later == planted
    json.dumps(result)


def test_visitors_judge_the_same_rules_and_answers():
    records = {r.id: r for r in (record(f"t{i:03}") for i in range(12))}
    planted = choose(records.values(), lambda r: [rule()], each=6)
    check(planted, records, lambda r: [rule()], SharpJudge(), SharpExaminer())
    found = rounds(planted, records, lambda r: [rule()])
    assert len({r["id"] for r in found}) == len(found) == 9
    untouched = [r for r in found if "planted" not in r]
    assert len(untouched) == 3 and all(r["answer"] == ANSWER for r in untouched)
    shown = {"article": "B1.7.1", "title": rule().chunk.title, "from": None, "text": RULES}
    assert found[0]["rules"] == [shown]
    changes = {r["answer"][slice(*r["planted"])]: r["was"] for r in found if "planted" in r}
    assert changes["727kg"] == "726kg" and changes["need not"] == "must"
    assert changes["From 2028, this rule no longer applies."] == ""

    assert _changed("It may not exceed 5.", "It may exceed 5.") == (3, 6, "may not")

    table = rule().chunk.model_copy(update={"text": "| a | b |"})
    assert rounds(planted, records, lambda r: [RetrievedChunk(chunk=table, score=1.0)]) == []
