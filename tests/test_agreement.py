"""The judge against a person's marks."""

from pitwall.evals.agreement import Agreement, Mark, answer_sha, compare, sample
from test_planted import record


def mark(r, backed=True, complete=True):
    return Mark(id=r.id, answer_sha=answer_sha(r), backed=backed, complete=complete)


def test_the_sample_has_what_the_judge_doubted_and_hides_which():
    good = [record(f"t{i:03}") for i in range(40)]
    bad = [record("x1", verdict="unsupported"), record("x2", left_out=["724 kg"])]
    others = [record("r1", refused=True), record("r2", judge=None)]
    chosen = sample([*good, *bad, *others], size=10)
    ids = [r.id for r in chosen]
    assert len(set(ids)) == 10 and {"x1", "x2"} <= set(ids) and not {"r1", "r2"} & set(ids)
    assert ids[:2] != ["x1", "x2"] and chosen == sample([*others, *bad, *good], size=10)
    many = [record(f"x{i}", verdict="unsupported") for i in range(30)]
    assert sum(r.judge.verdict == "supported" for r in sample([*good, *many], size=10)) == 5


def test_each_way_of_agreeing_and_not():
    fine, doubted, gap = (
        record("a"),
        record("b", verdict="unsupported"),
        record("c", left_out=["x"]),
    )
    records = {r.id: r for r in (fine, doubted, gap)}
    marks = [mark(fine, backed=False), mark(doubted), mark(gap, complete=False)]
    backed, complete, differ = compare(marks, records)
    assert (backed.both_good, backed.judge_missed, backed.judge_too_strict) == (1, 1, 1)
    assert (complete.both_good, complete.both_bad) == (2, 1)
    assert [m.id for m, _ in differ] == ["a", "b"]

    rewritten = fine.model_copy(update={"answer": "Another."})  # what was marked is gone
    assert compare(marks[:1], {"a": rewritten})[0].total == 0


def test_agreeing_by_chance_is_worth_nothing():
    assert Agreement(both_good=10, both_bad=10).kappa == 1
    assert Agreement(both_good=5, both_bad=5, judge_too_strict=5, judge_missed=5).kappa == 0
    assert Agreement(both_good=20).kappa is None  # nothing to tell apart
    assert Agreement().kappa is None
