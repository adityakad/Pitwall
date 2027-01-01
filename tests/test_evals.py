import json
from pathlib import Path

import httpx2
import pytest

from fakes import CORPUS, make_chunk
from pitwall.answer import Answerer
from pitwall.answer.context import Context
from pitwall.answer.models import Usage
from pitwall.evals.dataset import EvalQuestion, load_questions
from pitwall.evals.judge import build_judge_prompt
from pitwall.evals.metrics import article_matches, compute_metrics, first_hit_rank, rule_of
from pitwall.evals.records import EvalRecord, JudgeVerdict, RetrievedRef
from pitwall.evals.report import render
from pitwall.evals.runner import Throttle, load_cached, run_setup
from pitwall.ingest.models import Chunk
from test_answer import (
    BY_RULEBOOK,
    DRIVERS_QUOTE,
    LONG,
    NO,
    YES,
    FindsByWords,
    Rewords,
    Scripted,
    ScriptedGenerator,
    StubRetriever,
    llm,
)

QUESTIONS = Path(__file__).resolve().parents[1] / "evals" / "questions.jsonl"
CHUNK_IDS = [c.chunk_id for c in CORPUS]


# --- the committed dataset --------------------------------------------------------


def test_dataset_shape():
    questions = load_questions(QUESTIONS)
    assert len(questions) >= 100
    out = [q for q in questions if not q.in_scope]
    assert len(out) == 39
    everyday = [q for q in questions if q.id.startswith("e")]
    assert len(everyday) == 143  # worded as people ask, not as the rulebook writes
    later = [q for q in questions if q.id.startswith("n")]
    assert len(later) == 23  # naming a season: 2027, or the one before
    others = [q for q in questions if q.id.startswith("r")]
    assert len(others) == 28  # about the sections that came in last: money, points, factories
    assert all(q.must_say for q in questions if q.in_scope)
    ci = load_questions(QUESTIONS, "ci")
    assert len(ci) == 36
    assert sum(not q.in_scope for q in ci) >= 5


def test_dataset_expected_ids_exist_in_corpus():
    chunks = Path(__file__).resolve().parents[1] / "data" / "processed" / "chunks.jsonl"
    if not chunks.exists():
        pytest.skip("chunks.jsonl not built")
    ids = {rule_of(Chunk.model_validate_json(line)) for line in chunks.open()}
    for q in load_questions(QUESTIONS):
        for e in q.expected_article_ids:
            assert any(article_matches(i, [e]) for i in ids), (q.id, e)


def test_question_validation():
    with pytest.raises(ValueError, match="needs expected_article_ids"):
        EvalQuestion(id="x", question="q", in_scope=True, expected_article_ids=[])
    with pytest.raises(ValueError, match="must not expect"):
        EvalQuestion(id="x", question="q", in_scope=False, expected_article_ids=["B1"])
    with pytest.raises(ValueError, match="no facts"):
        EvalQuestion(
            id="x", question="q", in_scope=False, expected_article_ids=[], must_say=["four"]
        )


def test_duplicate_ids_rejected(tmp_path):
    row = json.dumps({"id": "a", "question": "q?", "in_scope": False, "expected_article_ids": []})
    path = tmp_path / "q.jsonl"
    path.write_text(row + "\n" + row + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(path)


# --- metrics ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("article_id", "expected", "match"),
    [
        ("B1.7.4", ["B1.7.4"], True),
        ("B1.7.4", ["B1.7"], True),  # parent covers its clauses
        ("B1.7", ["B1.7.4"], False),  # but not the other way round
        ("B1.71", ["B1.7"], False),  # no false prefix match
        ("Appendix B1", ["Appendix B1"], True),
        ("B8.2.7@2027", ["B8.2.7"], True),  # any version will do, unless one is named:
        ("B8.2.7@2027", ["B8.2.7@2027"], True),
        ("B8.2.7", ["B8.2.7@2027"], False),  # another rule had that number in 2026
        ("B8.2.7@2028", ["B8.2.7@2027"], False),
        ("B8.2.7@2026", ["B8.2.7@2026"], True),  # the text of a season that is over
        ("B8.2.7@2027", ["B8.2.7@2026"], False),
        ("C3.10.10@2027", ["C3.10@2027"], True),
    ],
)
def test_article_matches(article_id, expected, match):
    assert article_matches(article_id, expected) is match


def test_a_rule_is_named_with_the_season_of_its_text():
    def ref(chunk_id, applies_from=None):
        return RetrievedRef(
            chunk_id=chunk_id, article_id="B2.5.2", applies_from=applies_from, score=1
        )

    assert rule_of(ref("sporting:B2.5.2")) == "B2.5.2"
    assert rule_of(ref("sporting:B2.5.2@2027#1", 2027)) == "B2.5.2@2027"
    # in 2027: this season's text, and last season's
    assert rule_of(ref("sporting:B2.5.2@2027")) == "B2.5.2@2027"
    assert rule_of(ref("sporting:B2.5.2", 2026)) == "B2.5.2@2026"


def test_first_hit_rank_only_looks_at_top_k():
    retrieved = ["C1", "C2", "C3", "C4", "C5", "B1.7.1"]
    assert first_hit_rank(retrieved, ["B1.7"]) is None
    assert first_hit_rank(retrieved, ["C3"]) == 3


def rec(qid, in_scope=True, hit=1, refused=False, correct=True, verdict="supported", **kw):
    return EvalRecord(
        id=qid,
        setup="s",
        question="q",
        in_scope=in_scope,
        expected_article_ids=["B1"] if in_scope else [],
        hit_rank=hit if in_scope else None,
        refused=refused,
        citation_correct=correct if in_scope and not refused else False,
        judge=JudgeVerdict(verdict=verdict, unsupported_claims=[], explanation="")
        if in_scope and not refused
        else None,
        latency_ms=kw.pop("latency_ms", 1000.0),
        usage=kw.pop("usage", Usage(model="m", input_tokens=100, output_tokens=10)),
        **kw,
    )


def test_compute_metrics():
    records = [
        rec("a", hit=1),
        rec("b", hit=2, verdict="partially_supported"),
        rec("c", hit=None, correct=False, verdict="unsupported"),
        rec("d", hit=1, refused=True),  # false refusal: citation miss, not judged
        rec("o1", in_scope=False, refused=True),
        rec("o2", in_scope=False, refused=False),
        rec("e", error="boom"),
    ]
    m = compute_metrics("s", records)
    assert (m.n_in_scope, m.n_out_of_scope, m.n_errors) == (4, 2, 1)
    assert m.hit_at_5 == pytest.approx(3 / 4)
    assert m.mrr_at_5 == pytest.approx((1 + 0.5 + 0 + 1) / 4)
    assert m.citation_accuracy == pytest.approx(2 / 4)
    assert m.answer_rate == pytest.approx(3 / 4)
    assert m.faithfulness == pytest.approx(1 / 3)  # a supported; b partial; c judged unsupported
    assert m.n_judged == 3
    assert m.refusal_accuracy == pytest.approx(1 / 2)
    assert m.p50_latency_ms == 1000.0


def test_retrieval_only_metrics_leave_answer_metrics_empty():
    records = [
        EvalRecord(
            id="a", setup="s", question="q", in_scope=True, expected_article_ids=["B1"], hit_rank=1
        )
    ]
    m = compute_metrics("s", records)
    assert m.hit_at_5 == 1.0
    assert m.citation_accuracy is None and m.refusal_accuracy is None


# --- runner -----------------------------------------------------------------------


class FakeJudge:
    model = "fake-judge"

    def __init__(self):
        self.calls = []

    def judge(self, question, answer, passages):
        self.calls.append(passages)
        return JudgeVerdict(verdict="supported", unsupported_claims=[], explanation="ok"), Usage(
            model=self.model
        )


def questions():
    return [
        EvalQuestion(
            id="s1", question="How many drivers?", in_scope=True, expected_article_ids=["B1.7"]
        ),
        EvalQuestion(id="o1", question="Who won Monaco?", in_scope=False, expected_article_ids=[]),
    ]


LONG_QUESTION = EvalQuestion(id="t1", question=LONG, in_scope=True, expected_article_ids=["C2.3.3"])


def test_run_setup_scores_retrieval_answer_and_judge(tmp_path):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    retriever = StubRetriever(["sporting:B1.7.1", "sporting:B1.6.4"])
    judge = FakeJudge()
    out = tmp_path / "runs" / "stub.jsonl"
    records = run_setup(retriever, questions(), out, Answerer(retriever, gen), judge)
    s1, o1 = records
    assert s1.hit_rank == 1 and s1.citation_correct and s1.judge.verdict == "supported"
    assert [[h.chunk.chunk_id for h in c] for c in judge.calls] == [["sporting:B1.7.1"]]
    assert o1.refused is False and o1.judge is None  # out-of-scope answers are not judged
    assert [r.id for r in load_cached(out).values()] == ["o1", "s1"]


def test_run_setup_reuses_cache_and_keeps_other_questions(tmp_path):
    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    run_setup(retriever, questions(), out, Answerer(retriever, gen))
    assert len(gen.prompts) == 2
    run_setup(retriever, questions()[:1], out, Answerer(retriever, gen))  # subset re-run
    assert len(gen.prompts) == 2  # cached
    assert set(load_cached(out)) == {"s1", "o1"}  # o1 kept although not in this run


def test_run_setup_records_errors_and_retries_them(tmp_path):
    class Broken(ScriptedGenerator):
        def generate(self, system, prompt):
            raise RuntimeError("429 quota")

    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    [r, _] = run_setup(retriever, questions(), out, Answerer(retriever, Broken(llm())))
    assert r.error == "RuntimeError: 429 quota"
    assert load_cached(out) == {}  # errored records are not reused
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    [r, _] = run_setup(retriever, questions(), out, Answerer(retriever, gen))
    assert r.error is None and r.citation_correct


class Flaky(ScriptedGenerator):
    """Fails the first `failures` calls."""

    def __init__(self, exc, failures):
        super().__init__(llm(citations=[(1, DRIVERS_QUOTE)]))
        self.exc, self.failures = exc, failures

    def generate(self, system, prompt):
        if self.failures:
            self.failures -= 1
            raise self.exc
        return super().generate(system, prompt)


class Overloaded(Exception):
    code = 503


def run_flaky(tmp_path, gen, judge=None):
    retriever, pauses = StubRetriever(["sporting:B1.7.1"]), []
    out = tmp_path / "stub.jsonl"
    records = run_setup(
        retriever,
        questions(),
        out,
        Answerer(retriever, gen),
        judge,
        retry_after=(60, 180),
        sleep=pauses.append,
    )
    return records, pauses, load_cached(out)


@pytest.mark.parametrize(
    "exc",
    [
        Overloaded("high demand"),
        RuntimeError("429 RESOURCE_EXHAUSTED PerMinute"),
        httpx2.ConnectError("no route"),
    ],
)
def test_a_failure_outside_the_app_is_tried_again(tmp_path, exc):
    records, pauses, saved = run_flaky(tmp_path, Flaky(exc, failures=1))
    assert [(r.id, r.error) for r in records] == [("s1", None), ("o1", None)]
    assert pauses == [60]  # one pause was enough
    assert set(saved) == {"s1", "o1"}


def test_a_failure_that_lasts_stays_an_error(tmp_path):
    records, pauses, _ = run_flaky(tmp_path, Flaky(Overloaded("high demand"), failures=99))
    assert all(r.error for r in records) and pauses == [60, 180]


def test_our_own_errors_are_not_tried_again(tmp_path):
    records, pauses, _ = run_flaky(tmp_path, Flaky(KeyError("bug"), failures=1))
    assert records[0].error == "KeyError: 'bug'" and pauses == []


def test_when_only_the_judge_failed_the_answer_is_kept(tmp_path):
    class FlakyJudge(FakeJudge):
        def judge(self, *args):
            if not self.calls:
                self.calls.append("failed")
                raise Overloaded("high demand")
            return super().judge(*args)

    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    records, _, _ = run_flaky(tmp_path, gen, FlakyJudge())
    assert records[0].error is None and records[0].judge.verdict == "supported"
    assert len(gen.prompts) == 2  # one per question: the answer wasn't written twice


def test_retrieval_only_then_generation_invalidates_cache(tmp_path):
    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    run_setup(retriever, questions(), out)
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    run_setup(retriever, questions(), out, Answerer(retriever, gen))
    assert len(gen.prompts) == 2


def test_retrieval_only_run_keeps_saved_answers(tmp_path):
    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    run_setup(retriever, questions(), out, Answerer(retriever, gen))
    [s1, _] = run_setup(retriever, questions(), out)
    assert s1.answer is None and s1.hit_rank == 1  # what this run measured
    assert load_cached(out)["s1"].answer  # what is saved


def test_answer_is_redone_when_the_model_would_be_sent_something_else(tmp_path):
    out = tmp_path / "stub.jsonl"
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    before = StubRetriever(["sporting:B1.7.1"])
    run_setup(before, questions(), out, Answerer(before, gen))
    after = StubRetriever(["sporting:B1.7.1", "sporting:B1.6.4"])  # search finds more now
    run_setup(after, questions(), out, Answerer(after, gen))
    assert len(gen.prompts) == 4


def test_a_refusal_from_before_there_were_second_looks_is_asked_again(tmp_path):
    out, asked, judge = tmp_path / "stub.jsonl", [LONG_QUESTION], FakeJudge()
    once = Answerer(FindsByWords(), Scripted(NO), context=Context(CORPUS))
    [old] = run_setup(once.retriever, asked, out, once)
    assert old.refused and old.second_look is None

    def twice(*answers):
        said = Rewords(*BY_RULEBOOK)
        gen = Scripted(*answers)
        return Answerer(FindsByWords(), gen, context=Context(CORPUS), wording=said), gen

    answerer, gen = twice(NO, YES)
    [new] = run_setup(answerer.retriever, asked, out, answerer, judge)
    assert new.citation_correct and new.second_look == BY_RULEBOOK and len(gen.prompts) == 2
    # the judge is shown what the second look found, which the first search had not
    assert [[h.chunk.article_id for h in c] for c in judge.calls] == [["C2.3.3"]]

    answerer, gen = twice(NO)  # the same searches would find the same: nothing is asked again
    [same] = run_setup(answerer.retriever, asked, out, answerer, judge)
    assert same.answer == new.answer and gen.prompts == [] and len(judge.calls) == 1

    answerer, gen = twice(NO, NO)
    answerer.wording.system = "Say it otherwise."
    [redone] = run_setup(answerer.retriever, asked, out, answerer, judge)
    assert redone.refused and len(gen.prompts) == 2


def test_a_second_look_counts_as_a_call_of_each_model(tmp_path):
    class Counted(Throttle):
        calls = 0

        def wait(self):
            self.calls += 1

    said, answers, judged = Rewords(*BY_RULEBOOK), Counted(None), Counted(None)
    answerer = Answerer(FindsByWords(), Scripted(NO, YES), context=Context(CORPUS), wording=said)
    out = tmp_path / "stub.jsonl"
    run_setup(
        answerer.retriever,
        [LONG_QUESTION],
        out,
        answerer,
        FakeJudge(),
        throttle=answers,
        judge_throttle=judged,
    )
    assert (answers.calls, judged.calls) == (2, 2)


def test_false_changes_are_counted(tmp_path):
    said = "Four drivers, and four in 2027 as well (Art. B1.7.1)."
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = ScriptedGenerator(llm(answer=said, citations=[(1, DRIVERS_QUOTE)]))
    records = run_setup(retriever, questions(), tmp_path / "s.jsonl", Answerer(retriever, gen))
    assert records[0].false_changes == ["2027"]
    assert compute_metrics("stub", records).false_changes == 2


def test_throttle_spaces_calls():
    now = [0.0]
    slept = []
    throttle = Throttle(rpm=30, clock=lambda: now[0], sleep=lambda s: slept.append(s))
    throttle.wait()
    now[0] = 0.5
    throttle.wait()
    assert slept == [pytest.approx(1.5)]


# --- judge + report -----------------------------------------------------------------


def test_judge_prompt_shows_passage_headers_including_future_status():
    from pitwall.retrieval.base import RetrievedChunk

    future = next(c for c in CORPUS if c.applies_from)
    prompt = build_judge_prompt(
        "Q?",
        "A.",
        [RetrievedChunk(chunk=CORPUS[0], score=1), RetrievedChunk(chunk=future, score=1)],
    )
    assert "PASSAGE 1: Article B1.7.1 (Changes Of Driver)" in prompt
    assert "PASSAGE 2: Article B5.2.2" in prompt and "approved for 2027" in prompt
    assert prompt.endswith("Answer to grade: A.")


def test_the_judge_is_told_the_facts_the_answer_was_written_with():
    from pitwall.retrieval.base import RetrievedChunk

    rule = make_chunk("B8.2.3", "B8.2.3 One more unit:\na. In the 2026 Championship.\nb. If new.")
    hit = RetrievedChunk(
        chunk=rule,
        score=1,
        abbreviations={"TTCS": "Total Time Session"},
        refers_to={"B8.2": "Power Unit Usage"},
    )
    prompt = build_judge_prompt("How many units?", "One more.", [hit])
    facts = prompt.split("Facts from the rulebook:\n")[1].split("\n\nQuestion")[0]
    assert facts == (
        "Abbreviations in the passages: TTCS: Total Time Session.\n"
        "What articles named in the passages are about: B8.2: Power Unit Usage.\n"
        "The conditions listed in Article B8.2.3 are alternatives: one is enough. It applies to "
        'every driver today, because "In the 2026 Championship" is met by itself.'
    )
    plain = RetrievedChunk(chunk=CORPUS[0], score=1)
    assert "Facts from" not in build_judge_prompt("Q?", "A.", [plain])


def test_the_judge_can_be_shown_only_a_passage_that_explains_a_term():
    from pitwall.retrieval.base import RetrievedChunk

    meaning = RetrievedChunk(chunk=CORPUS[0], score=1, added="meaning")
    prompt = build_judge_prompt("Q?", "A.", [meaning])  # the one with the term wasn't cited
    assert "PASSAGE 1: Article B1.7.1" in prompt and "says what a term" not in prompt


def test_stale_judge_is_rerun_without_regenerating_answer(tmp_path, monkeypatch):
    import pitwall.evals.runner as runner

    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    judge = FakeJudge()
    run_setup(retriever, questions(), out, Answerer(retriever, gen), judge)
    monkeypatch.setattr(runner, "JUDGE_VERSION", "next")
    [s1, _] = run_setup(retriever, questions(), out, Answerer(retriever, gen), judge)
    assert len(gen.prompts) == 2  # answers reused
    assert len(judge.calls) == 2  # s1 judged again
    assert s1.judge_version == "next"


def test_label_change_rescores_without_new_calls(tmp_path):
    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    qs = questions()
    qs[0].expected_article_ids = ["C9"]
    [s1, _] = run_setup(retriever, qs, out, Answerer(retriever, gen))
    assert (s1.hit_rank, s1.citation_correct) == (None, False)
    qs[0].expected_article_ids = ["B1.7.1"]
    [s1, _] = run_setup(retriever, qs, out, Answerer(retriever, gen))
    assert (s1.hit_rank, s1.citation_correct) == (1, True)
    assert len(gen.prompts) == 2


def test_report_has_table_definitions_and_misses():
    records = [rec("a"), rec("c", hit=None, correct=False), rec("o2", in_scope=False)]
    md = render(
        [compute_metrics("hybrid", records)],
        {"hybrid": records},
        dataset="test",
        model="m",
        judge_model="j",
        commit="abc123",
    )
    assert "| `hybrid` | 50.0% | 0.500 | 50.0% |" in md
    assert "from commit `abc123`" in md
    assert "**Citation accuracy**" in md
    assert "| `hybrid` | rulebook's words | 2 + 1 | 50.0% |" in md
    assert "Retrieval misses" in md and "Out-of-scope questions answered" in md


def test_daily_quota_stops_the_run_and_keeps_progress(tmp_path):
    from pitwall.evals.runner import QuotaExhaustedError

    class Quota(ScriptedGenerator):
        def generate(self, system, prompt):
            if len(self.prompts) >= 1:
                raise RuntimeError(
                    "429 RESOURCE_EXHAUSTED quotaId GenerateRequestsPerDayPerProjectPerModel"
                )
            return super().generate(system, prompt)

    out = tmp_path / "stub.jsonl"
    retriever = StubRetriever(["sporting:B1.7.1"])
    gen = Quota(llm(citations=[(1, DRIVERS_QUOTE)]))
    with pytest.raises(QuotaExhaustedError) as info:
        run_setup(retriever, questions(), out, Answerer(retriever, gen))
    assert [r.id for r in info.value.records] == ["s1"]
    assert set(load_cached(out)) == {"s1"}  # finished work saved for the next run


def test_quota_summary_names_quota_and_model():
    from pitwall.evals.runner import quota_summary

    exc = Exception(
        "429 RESOURCE_EXHAUSTED. {'error': {'details': [{'violations': [{'quotaId': "
        "'GenerateRequestsPerDayPerProjectPerModel-FreeTier', 'quotaDimensions': "
        "{'model': 'gemini-3.5-flash-lite'}}]}]}}"
    )
    assert quota_summary(exc) == (
        "daily quota exhausted: quota GenerateRequestsPerDayPerProjectPerModel-FreeTier, "
        "model gemini-3.5-flash-lite"
    )


def _metrics(**kw):
    from pitwall.evals.metrics import SetupMetrics

    base = dict(setup="hybrid_rerank", n_in_scope=15, n_out_of_scope=5, hit_at_5=1.0, mrr_at_5=1.0)
    return SetupMetrics(**{**base, **kw})


def test_thresholds_gate(tmp_path):
    from pitwall.evals.thresholds import check, load_thresholds

    path = tmp_path / "t.json"
    path.write_text(
        '{"_comment": "x", "setup": "hybrid_rerank", "min": {"citation_accuracy": 0.8}}'
    )
    t = load_thresholds(path)
    assert check(t, [_metrics(citation_accuracy=0.8)]) == []  # floor is inclusive
    assert check(t, [_metrics(citation_accuracy=0.73)]) == [
        "citation_accuracy 0.730 is below the floor 0.800"
    ]
    assert check(t, [_metrics()]) == ["citation_accuracy was not measured (floor 0.800)"]
    assert check(t, [_metrics(citation_accuracy=0.9, n_errors=1)]) == [
        "1 questions errored (max 0)"
    ]
    assert check(t, [_metrics(setup="bm25", citation_accuracy=1.0)]) == [
        "setup 'hybrid_rerank' was not run"
    ]


def test_a_single_false_change_fails_the_gate():
    from pitwall.evals.thresholds import Thresholds, check

    t = Thresholds(setup="hybrid", min={}, max={"false_changes": 0})
    assert check(t, [_metrics(setup="hybrid", false_changes=0)]) == []
    assert check(t, [_metrics(setup="hybrid", false_changes=1)]) == [
        "false_changes 1 is above the limit 0"
    ]
    assert "not measured" in check(t, [_metrics(setup="hybrid", false_changes=None)])[0]


def test_thresholds_reject_unknown_metric(tmp_path):
    from pitwall.evals.thresholds import load_thresholds

    path = tmp_path / "t.json"
    path.write_text('{"setup": "hybrid_rerank", "min": {"citation_acc": 0.8}}')
    with pytest.raises(ValueError, match="unknown metrics"):
        load_thresholds(path)


def test_repo_thresholds_file_is_valid():
    from pitwall.evals.thresholds import load_thresholds

    t = load_thresholds(Path("evals/thresholds.json"))
    assert "citation_accuracy" in t.min


def test_avg_cost_prices_answer_tokens_and_counts_gate_refusals_as_free():
    priced = Usage(model="gemini-3.5-flash-lite", input_tokens=1_000_000, output_tokens=0)
    records = [rec("a", usage=priced), rec("b", usage=None, refused=True)]
    assert compute_metrics("s", records).avg_cost_usd == pytest.approx(0.30 / 2)
