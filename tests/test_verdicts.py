"""Around the verdicts: the API, share links, the prepared examples and the test incidents."""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pitwall import api
from pitwall.config import Settings
from pitwall.evals import incidents as evals
from pitwall.evals.runner import QuotaExhaustedError
from pitwall.ingest.models import Chunk
from pitwall.labels import Label, Relabelling
from pitwall.library import Library, entry_id
from pitwall.limits import RateLimiter, VerdictCache
from pitwall.share import make_token as answer_token
from pitwall.share import read_token as read_answer
from pitwall.stewards import Stewards, share
from pitwall.stewards.models import Verdict
from pitwall.stewards.prepared import (
    EXAMPLES_PATH,
    Example,
    as_expected,
    load_examples,
    load_saved,
    prepare,
    quotes_hold,
    servable,
    write,
)
from pitwall.tracing import Tracer
from test_api import fresh_limits, parse_sse  # noqa: F401
from test_feedback import langfuse
from test_share import answer
from test_stewards import (
    RELEASE,
    RULES,
    STOP_AND_GO,
    UNSAFE,
    Found,
    ScriptedDrafter,
    proposal,
)

ROOT = Path(__file__).resolve().parents[1]
SECRET = "a long random secret"
DAY = date(2026, 12, 29)
LOOSE = "A car leaves its pit stop in the race with a loose wheel."
GOOD = proposal(rules=[(1, UNSAFE)], penalties=[("in the race", 1, STOP_AND_GO)])
client = TestClient(api.app)


def parts(eid):
    return [c for c in RULES if entry_id(c) == eid]


def stewards(*proposals):
    return Stewards(Found(RELEASE), ScriptedDrafter(*(proposals or [GOOD])), RULES)


@pytest.fixture
def judging(monkeypatch):
    """The API with these stewards, without prepared verdicts, and links signed with SECRET."""
    settings = Settings(_env_file=None, gemini_api_key="x", share_secret=SECRET)
    monkeypatch.setattr(api, "get_settings", lambda: settings)
    monkeypatch.setattr(api, "prepared_verdicts", list)
    monkeypatch.setattr(api, "_chunks", lambda path: tuple(RULES))
    api.get_verdict_cache.cache_clear()
    api.app.dependency_overrides[api.get_library] = lambda: Library(RULES, {})

    def use(*proposals):
        used = stewards(*proposals)
        api.app.dependency_overrides[api.get_stewards] = lambda: used
        return used.drafter

    yield use
    api.app.dependency_overrides.clear()
    api.get_verdict_cache.cache_clear()


# --- the API --------------------------------------------------------------------------------


def test_a_verdict_with_its_rule_and_penalty(judging):
    judging()
    response = client.post("/verdicts", json={"incident": LOOSE})
    assert response.status_code == 200
    body = response.json()
    assert (body["outcome"], body["season"], body["cached"]) == ("against", 2026, False)
    assert body["rules"][0]["article_id"] == "B1.6.2"
    assert body["penalties"][0]["kinds"] == ["stop_and_go"]
    assert body["read"][0]["entry_id"] == "sporting:B1.6.2"


@pytest.mark.parametrize("incident", ["", "Too short", "x" * 601, None])
def test_an_incident_needs_a_description(judging, incident):
    judging()
    assert client.post("/verdicts", json={"incident": incident}).status_code == 422


def test_the_same_words_get_the_same_verdict_but_not_others(judging):
    drafter = judging()
    client.post("/verdicts", json={"incident": LOOSE})
    assert client.post("/verdicts", json={"incident": LOOSE.lower()}).json()["cached"] is True
    assert len(drafter.prompts) == 1
    client.post("/verdicts", json={"incident": LOOSE.replace("loose", "tight")})
    assert len(drafter.prompts) == 2


def test_a_verdict_without_a_rule_to_show_is_not_kept(judging):
    drafter = judging(proposal(rules=[(1, "Loose wheels are forbidden at all times")]))
    for _ in range(2):
        body = client.post("/verdicts", json={"incident": LOOSE}).json()
        assert body["outcome"] == "not_covered" and body["cached"] is False
    assert len(drafter.prompts) == 4


def test_questions_and_incidents_share_one_limit(judging, monkeypatch):
    judging()
    limiter = RateLimiter(per_minute=1, per_day=100, daily_cap=100)
    monkeypatch.setattr(api, "get_limiter", lambda: limiter)
    assert client.post("/verdicts", json={"incident": LOOSE}).status_code == 200
    assert client.post("/verdicts", json={"incident": LOOSE}).status_code == 200  # known already
    for path in ("/verdicts", "/verdicts/stream"):
        assert client.post(path, json={"incident": f"{LOOSE} Again."}).status_code == 429


def test_stream(judging):
    judging()
    events = parse_sse(client.post("/verdicts/stream", json={"incident": LOOSE}).text)
    names = [d["stage"] if e == "stage" else e for e, d in events]
    assert names == ["retrieving", "sources", "generating", "verifying", "verdict"]
    assert events[-1][1]["penalties"][0]["kinds"] == ["stop_and_go"]
    again = parse_sse(client.post("/verdicts/stream", json={"incident": LOOSE}).text)
    assert [e for e, _ in again] == ["verdict"] and again[0][1]["cached"] is True


def test_no_quota_left(judging):
    drafter = judging()

    def spent(system, prompt):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    drafter.generate = spent
    response = client.post("/verdicts", json={"incident": LOOSE})
    assert response.status_code == 503 and response.json()["detail"] == api.QUOTA_MESSAGE


def test_a_shared_verdict_can_be_opened(judging):
    judging()
    token = client.post("/verdicts", json={"incident": LOOSE}).json()["share"]
    response = client.get(f"/verdicts/{token}")
    assert response.status_code == 200 and "max-age" in response.headers["cache-control"]
    assert response.json()["verdict"]["incident"] == LOOSE
    assert client.get(f"/verdicts/{token[:-1]}x").status_code == 404
    assert client.get(f"/shared/{token}").status_code == 404  # it isn't an answer


def test_a_verdict_can_be_rated_and_a_wrong_one_is_not_repeated(judging, monkeypatch):
    made, _ = langfuse()
    kept = []
    monkeypatch.setattr(made, "create_score", lambda **score: kept.append(score))
    monkeypatch.setattr(api, "get_tracer", lambda: Tracer(made))
    drafter = judging()
    token = client.post("/verdicts", json={"incident": LOOSE}).json()["share"]
    rating = {"share": token, "right": False, "reason": "wrong_rule"}
    assert client.post("/feedback", json=rating).status_code == 204
    assert kept[-1]["metadata"]["question"] == f"Was this legal? {LOOSE}"
    assert kept[-1]["metadata"]["cited"] == ["sporting:B1.6.2"]
    client.post("/verdicts", json={"incident": LOOSE})
    assert len(drafter.prompts) == 2


# --- links ----------------------------------------------------------------------------------


def judged(*proposals, incident=LOOSE) -> Verdict:
    return stewards(*proposals).judge(incident)


def test_a_link_carries_the_verdict():
    verdict = judged()
    found = share.read_token(share.make_token(verdict, SECRET, DAY), SECRET, parts, RULES)
    assert found.judged_on == DAY and found.outdated is False
    for field in ("incident", "season", "outcome", "reason", "when", "discretion"):
        assert getattr(found.verdict, field) == getattr(verdict, field)
    assert [c.quote for c in found.verdict.rules] == [c.quote for c in verdict.rules]
    assert found.verdict.penalties[0].kinds == ["stop_and_go"]
    assert found.verdict.general == []


def test_a_link_reads_the_general_list_from_the_rules_again():
    verdict = judged(proposal(rules=[(1, UNSAFE)]))
    found = share.read_token(share.make_token(verdict, SECRET), SECRET, parts, RULES)
    assert found.verdict.general == verdict.general != []


def test_a_long_rule_kept_in_parts_has_not_changed():
    text = RELEASE.text
    # parts end at the end of a line, here in the middle of the quote
    cut = text.index(
        "\n", text.index("released from a garage or Designated Pit Stop Position in an")
    )
    halves = [
        RELEASE.model_copy(update={"chunk_id": f"{RELEASE.chunk_id}#{n}", "text": part})
        for n, part in enumerate([text[:cut], text[cut:]], start=1)
    ]
    token = share.make_token(judged(), SECRET, DAY)
    assert share.read_token(token, SECRET, lambda eid: halves, RULES).outdated is False


def test_a_link_says_if_the_rule_changed_since():
    token = share.make_token(judged(), SECRET, DAY)
    changed = RELEASE.model_copy(update={"text": "B1.6.2 Release\nCars may leave as they like."})
    found = share.read_token(token, SECRET, lambda eid: [changed], RULES)
    assert found.outdated is True


def test_an_answer_and_a_verdict_cannot_be_passed_off_as_each_other():
    verdict = share.make_token(judged(), SECRET)
    assert read_answer(verdict, SECRET, parts) is None
    assert share.read_token(answer_token(answer(), SECRET), SECRET, parts, RULES) is None
    assert share.read_token(verdict, "another secret", parts, RULES) is None


# --- the examples on the page -----------------------------------------------------------------

WHEEL = Example(slug="loose-wheel", label="Loose wheel", incident=LOOSE, outcome="against")


def test_examples_are_judged_once(tmp_path):
    used = stewards()
    verdicts, failed = prepare([WHEEL], {}, used, DAY)
    assert failed == [] and verdicts[0].verdict.prepared_on == DAY
    write(tmp_path / "verdicts.json", verdicts)
    saved = {v.slug: v for v in load_saved(tmp_path / "verdicts.json")}
    assert prepare([WHEEL], saved, used, DAY) == (verdicts, [])
    assert len(used.drafter.prompts) == 1
    prepare([WHEEL], saved, used, DAY, again=["loose-wheel"])
    assert len(used.drafter.prompts) == 2


def test_an_example_is_kept_when_only_the_issue_and_the_pages_are_others():
    [old], _ = prepare([WHEEL], {}, stewards(), DAY)
    used = stewards()
    now = used.passages(LOOSE, used.search(LOOSE))
    # as if every page had been another one before an update
    before = {h.chunk.chunk_id: Label(issue="Issue 08", page=500) for h in now}
    sha = used.fingerprint(LOOSE, Relabelling(before).as_before(now))
    assert sha != old.prompt_sha
    saved = old.model_copy(update={"prompt_sha": sha}, deep=True)
    saved.verdict.rules[0].page = 500
    labels = Relabelling(before, {entry_id(h.chunk): [h.chunk] for h in now})
    assert prepare([WHEEL], {"loose-wheel": saved}, used, DAY, labels=labels) == ([old], [])
    assert used.drafter.prompts == []


def test_an_example_with_another_outcome_is_not_saved():
    verdicts, failed = prepare([WHEEL], {}, stewards(proposal("allowed", rules=[(1, UNSAFE)])), DAY)
    assert verdicts == [] and "loose-wheel: allowed" in failed[0]


def test_an_example_by_another_rule_is_not_saved():
    another = WHEEL.model_copy(update={"article": "B4.1.1"})
    verdicts, failed = prepare([another], {}, stewards(), DAY)
    assert verdicts == [] and "loose-wheel: against by ['B1.6.2']" in failed[0]
    right = WHEEL.model_copy(update={"article": "B1.6.2"})
    assert prepare([right], {}, stewards(), DAY)[1] == []


def test_examples_are_only_served_while_their_quotes_hold(tmp_path):
    verdicts, _ = prepare([WHEEL], {}, stewards(), DAY)
    write(tmp_path / "verdicts.json", verdicts)
    assert [v.incident for v in servable(tmp_path / "verdicts.json", parts)] == [LOOSE]
    changed = RELEASE.model_copy(update={"text": "B1.6.2 Something else"})
    assert servable(tmp_path / "verdicts.json", lambda eid: [changed]) == []


def test_a_prepared_verdict_is_never_dropped():
    cache = VerdictCache(1, [judged()])
    for n in range(3):
        cache.put(judged(incident=f"{LOOSE} {n}"))
    assert cache.get(LOOSE) and cache.get(f"{LOOSE} 2") and not cache.get(f"{LOOSE} 1")


def test_the_committed_examples_still_hold():
    chunks_path = ROOT / "data/processed/chunks.jsonl"
    saved = load_saved(ROOT / "web/data/verdicts.json")
    if not chunks_path.exists():
        pytest.skip("chunks.jsonl not built")
    by_id: dict[str, list[Chunk]] = {}
    for line in chunks_path.read_text().splitlines():
        chunk = Chunk.model_validate_json(line)
        by_id.setdefault(entry_id(chunk), []).append(chunk)
    examples = load_examples(ROOT / EXAMPLES_PATH)
    assert [v.slug for v in saved] == [e.slug for e in examples]
    for verdict, example in zip(saved, examples, strict=True):
        assert verdict.verdict.incident == example.incident
        assert as_expected(verdict.verdict, example), example.slug
        assert quotes_hold(verdict.verdict, lambda eid: by_id.get(eid, [])), example.slug


# --- the test incidents -------------------------------------------------------------------------


def incident(iid="t01", **kw):
    given = {
        "incident": LOOSE,
        "outcomes": ["against"],
        "articles": ["B1.6.2"],
        "penalties": ["stop_and_go"],
        "may_show": [],
        "general": None,
        "never_say": [],
        "why": "",
        "held_out": False,
        "ci": False,
    }
    return evals.Incident(id=iid, **{**given, **kw})


def scored(verdict, **kw):
    found = incident(**kw)
    return evals.score(evals.IncidentRecord(id="t01", held_out=False, verdict=verdict), found)


def test_a_right_verdict():
    record = scored(judged())
    assert (record.outcome_right, record.rule_right, record.penalty_right) == (True, True, True)
    assert record.wrong_penalties == []


def test_the_wrong_outcome_rule_or_penalty():
    record = scored(judged(), outcomes=["allowed"], articles=["B4.1.1"], penalties=["fine"])
    assert (record.outcome_right, record.rule_right, record.penalty_right) == (False, False, False)
    assert record.wrong_penalties == ["stop_and_go"]


def test_a_rule_without_a_penalty_needs_the_general_list_of_its_session():
    verdict = judged(proposal(rules=[(1, UNSAFE)]))
    assert scored(verdict, penalties=[], general=["B1.9.5"]).penalty_right is True
    assert scored(verdict, penalties=[], general=["B1.9.4"]).penalty_right is False


def test_a_missed_rule_counts_as_wrong():
    missed = judged(proposal("not_covered", reason=""))
    record = scored(missed)
    assert (record.outcome_right, record.rule_right, record.penalty_right) == (False, False, False)
    either = scored(missed, outcomes=["not_covered", "depends"], penalties=[])
    assert (either.outcome_right, either.rule_right, either.penalty_right) == (True, None, None)


def test_a_run_keeps_what_it_has_and_judges_only_what_changed(tmp_path):
    used, path = stewards(), tmp_path / "incidents.jsonl"
    cases = [incident(), incident("t02", incident=f"{LOOSE} Twice.")]
    first = evals.run(used, cases, path, workers=2)
    assert [r.id for r in first] == ["t01", "t02"] and len(used.drafter.prompts) == 2
    assert evals.run(used, cases, path) == first and len(used.drafter.prompts) == 2
    changed = [incident(incident=f"{LOOSE} Again."), cases[1]]
    evals.run(used, changed, path)
    assert len(used.drafter.prompts) == 3
    found = evals.scores(first)
    assert (found.outcome, found.rule, found.penalty, found.errors) == (1.0, 1.0, 1.0, 0)


def test_a_run_stops_when_the_quota_is_spent(tmp_path):
    used = stewards()
    judge = used.drafter.generate

    def limited(system, prompt):
        if used.drafter.prompts:
            raise RuntimeError("429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProject")
        return judge(system, prompt)

    used.drafter.generate = limited
    cases = [incident(), incident("t02", incident=f"{LOOSE} Twice.")]
    with pytest.raises(QuotaExhaustedError):
        evals.run(used, cases, tmp_path / "incidents.jsonl")
    assert list(evals.load_records(tmp_path / "incidents.jsonl")) == ["t01"]


def test_the_gate():
    limits = {"min": {"outcome": 0.9}, "max": {"wrong_penalties": 0}}
    good = evals.scores([scored(judged())])
    assert evals.failures(good, limits) == []
    bad = evals.scores([scored(judged(), outcomes=["allowed"], penalties=["fine"])])
    assert [line.split()[0] for line in evals.failures(bad, limits)] == [
        "outcome",
        "wrong_penalties",
    ]


def test_the_website_gets_the_count_and_every_miss():
    seen, unseen = incident(), incident("n01", held_out=True, outcomes=["allowed"], penalties=[])
    records = [
        evals.score(evals.IncidentRecord(id=i.id, held_out=i.held_out, verdict=judged()), i)
        for i in (seen, unseen)
    ]
    found = evals.for_the_web(records, [seen, unseen])
    assert (found["seen"]["n"], found["seen"]["right"], found["seen"]["wrong"]) == (1, 1, [])
    assert found["season"] == str(records[0].verdict.season)
    assert (found["unseen"]["n"], found["unseen"]["right"]) == (1, 0)
    [wrong] = found["unseen"]["wrong"]
    assert (wrong["outcome"], wrong["expected"], wrong["penalty"]) == (
        "against",
        ["allowed"],
        False,
    )
    failed = evals.IncidentRecord(id="t01", held_out=False, error="503")
    assert not evals.fully_right(failed)


def test_the_test_incidents_are_well_formed():
    cases = evals.load_incidents(ROOT / evals.INCIDENTS)
    assert len(cases) == 123 and sum(c.held_out for c in cases) == 30
    for case in cases:
        assert 10 <= len(case.incident) <= 600 and case.outcomes
        if "against" in case.outcomes:
            assert case.articles, case.id
        for name in case.never_say:
            assert name in case.incident
    path = ROOT / "data/processed/chunks.jsonl"
    if path.exists():
        known = {json.loads(line)["article_id"] for line in path.read_text().splitlines()}
        for article in {a for c in cases for a in c.articles}:  # D3.1 stands for D3.1.1 too
            assert any(k == article or k.startswith(f"{article}.") for k in known), article
