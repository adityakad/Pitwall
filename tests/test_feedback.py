"""Was this right? A rating reaches the answer's trace, and becomes a draft of a test question."""

import json
import uuid
from datetime import UTC, date, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from fakes import CORPUS
from pitwall import api
from pitwall.answer import Answerer
from pitwall.config import Settings
from pitwall.evals import ratings
from pitwall.evals.dataset import EvalQuestion
from pitwall.feedback import rating_id
from pitwall.library import Library
from pitwall.limits import RateLimiter
from pitwall.prepared import Prepared, write
from pitwall.share import make_token
from pitwall.tracing import Tracer
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

SECRET = "a long random secret"
QUESTION = "How many drivers can a team use?"
client = TestClient(api.app)


def langfuse(handler=lambda request: httpx.Response(500)):
    """The real SDK. Spans stay in memory; what it asks of the server goes to `handler`."""
    exporter = InMemorySpanExporter()
    made = Langfuse(
        public_key=f"pk-lf-test-{uuid.uuid4()}",  # the SDK caches clients per public key
        secret_key="sk-lf-test",
        host="http://langfuse.test",
        span_exporter=exporter,
        tracer_provider=TracerProvider(),
        httpx_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return made, exporter


@pytest.fixture
def traced(monkeypatch):
    """The API with tracing on. Gives the scores and spans that Langfuse would get."""
    made, exporter = langfuse()
    scores = []
    monkeypatch.setattr(  # the answer's own "outcome" goes the same way
        made, "create_score", lambda **score: score["name"] == "right" and scores.append(score)
    )
    settings = Settings(_env_file=None, share_secret=SECRET)
    tracer = Tracer(made)
    answerer = Answerer(
        StubRetriever(["sporting:B1.7.1"]),
        ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)])),
        tracer=tracer,
    )
    monkeypatch.setattr(api, "get_settings", lambda: settings)
    monkeypatch.setattr(api, "get_tracer", lambda: tracer)
    monkeypatch.setattr(api, "prepared_answers", list)
    monkeypatch.setattr(api, "_chunks", lambda path: tuple(CORPUS))
    limiter = RateLimiter(3, 100, 100)
    monkeypatch.setattr(api, "get_rating_limiter", lambda: limiter)
    api.app.dependency_overrides |= {
        api.get_answerer: lambda: answerer,
        api.get_library: lambda: Library(CORPUS),
    }
    api.get_cache.cache_clear()
    api.get_limiter.cache_clear()
    yield scores, lambda: (made.flush(), exporter.get_finished_spans())[1]
    api.app.dependency_overrides.clear()
    api.get_cache.cache_clear()
    api.get_limiter.cache_clear()
    made.shutdown()


def rate(share, **rating):
    return client.post("/feedback", json={"share": share, **rating})


def test_a_rating_lands_on_the_trace_of_its_answer(traced):
    scores, spans = traced
    answer = client.post("/ask", json={"question": QUESTION}).json()
    sent = rate(answer["share"], right=False, reason="incomplete", note=" The fifth driver? ")
    assert (sent.status_code, sent.content) == (204, b"")
    [score] = scores
    [ask] = [s for s in spans() if s.name == "ask"]
    assert score["trace_id"] == answer["trace_id"] == format(ask.context.trace_id, "032x")
    assert (score["name"], score["value"], score["data_type"]) == ("right", 0, "BOOLEAN")
    assert score["comment"] == "The fifth driver?"
    assert score["metadata"] == {
        "question": QUESTION,
        "answer": answer["answer"],
        "refused": False,
        "cited": ["sporting:B1.7.1"],
        "reason": "incomplete",
    }


def test_a_second_thought_replaces_the_first(traced):
    scores, _ = traced
    share = client.post("/ask", json={"question": QUESTION}).json()["share"]
    rate(share, right=False)
    rate(share, right=True)
    assert [s["value"] for s in scores] == [0, 1]
    assert scores[0]["score_id"] == scores[1]["score_id"]
    # someone else's rating counts beside it, and neither shows an address
    assert rating_id(SECRET, "10.0.0.1", share) != rating_id(SECRET, "10.0.0.2", share)
    assert "testclient" not in json.dumps(scores)


@pytest.mark.parametrize("by_name", [True, False])
def test_an_answer_prepared_ahead_of_time_gets_a_trace_to_hang_it_on(
    traced, monkeypatch, tmp_path, by_name
):
    """The web app has it under a name; the API gives it out with a signed copy."""
    scores, spans = traced
    answer = client.post("/ask", json={"question": QUESTION}).json()
    today = date(2026, 12, 24)
    prepared = api.AskResponse(**answer | {"trace_id": None, "prepared_on": today})
    path = tmp_path / "answers.json"
    write(path, [Prepared(slug="drivers", prompt_sha="", response=prepared)])
    monkeypatch.setattr(api.get_settings(), "prepared_answers_path", path)
    share = "drivers" if by_name else make_token(prepared, SECRET, today)
    assert rate(share, right=True).status_code == 204
    assert rate(share, right=False).status_code == 204
    assert rate("pilots", right=True).status_code == 400
    made = [s for s in spans() if s.name == "prepared answer"]
    ids = {format(s.context.trace_id, "032x") for s in made}
    assert ids == {s["trace_id"] for s in scores}  # one trace, however often it is rated
    assert len(ids) == 1 and answer["trace_id"] not in ids
    assert made[0].attributes["langfuse.observation.input"] == QUESTION


def test_only_real_answers_can_be_rated(traced):
    scores, _ = traced
    share = client.post("/ask", json={"question": QUESTION}).json()["share"]
    assert rate(share[:-2] + "xx", right=False).status_code == 400
    assert rate("nonsense", right=False).status_code == 400
    assert rate(share, right=True, note="great").status_code == 422
    assert rate(share, right=False, reason="spam").status_code == 422
    assert rate(share, right=False, note="x" * 301).status_code == 422
    assert scores == []


def test_ratings_are_limited(traced):
    scores, _ = traced
    share = client.post("/ask", json={"question": QUESTION}).json()["share"]
    assert [rate(share, right=True).status_code for _ in range(4)] == [204, 204, 204, 429]
    assert len(scores) == 3


def test_without_tracing_nothing_is_kept_and_it_says_so(traced, monkeypatch):
    share = client.post("/ask", json={"question": QUESTION}).json()["share"]
    monkeypatch.setattr(api, "get_tracer", Tracer)
    assert rate(share, right=True).status_code == 404


def test_a_failing_langfuse_is_an_error_not_a_crash(traced, monkeypatch):
    share = client.post("/ask", json={"question": QUESTION}).json()["share"]

    class Down:
        def create_score(self, **_):
            raise ConnectionError("langfuse down")

    monkeypatch.setattr(api, "get_tracer", lambda: Tracer(Down()))
    assert rate(share, right=True).status_code == 502


# --- from a rating to a test question -----------------------------------------------------


def score(n, question, day, comment=None, **about):
    metadata = {"question": question, "answer": f"Answer {n}", "refused": False, "cited": []}
    when = datetime(2026, 12, day, tzinfo=UTC).isoformat()
    return {
        **{"id": f"s{n}", "projectId": "p", "name": "right", "value": False, "source": "API"},
        **{"dataType": "BOOLEAN", "environment": "default", "comment": comment},
        **{"timestamp": when, "createdAt": when, "updatedAt": when},
        "metadata": metadata | about,
        "subject": {"kind": "trace", "id": f"t{n}"},
    }


def test_wrong_answers_become_drafts_of_questions():
    pages = {
        None: [
            score(1, "How heavy is the car?", 1, reason="incomplete", cited=["technical:C4.1"]),
            score(2, "Who pays for tyres?", 2, reason="should_answer", refused=True),
        ],
        "next": [
            score(3, "how heavy is the  car?", 3, "Not with tyres", cited=["technical:C4.1"]),
            score(4, "What is DRS?", 4),
            {**score(5, "x", 5), "metadata": None},  # set by hand in Langfuse
        ],
    }
    asked = []

    def server(request):
        asked.append(dict(request.url.params))
        cursor = request.url.params.get("cursor")
        meta = {"limit": 100} | ({"cursor": "next"} if cursor is None else {})
        return httpx.Response(200, json={"data": pages[cursor], "meta": meta})

    made, _ = langfuse(server)
    wrong = ratings.wrong_answers(made)
    made.shutdown()
    assert asked[0]["name"] == "right" and asked[0]["value"] == "false"
    assert [(w.question, w.times) for w in wrong] == [
        ("How heavy is the car?", 2),
        ("What is DRS?", 1),
        ("Who pays for tyres?", 1),
    ]
    assert (wrong[0].answer, wrong[0].trace_ids) == ("Answer 3", ["t1", "t3"])

    tested = EvalQuestion(id="s1", question="What is DRS?", in_scope=False, expected_article_ids=[])
    heavy, tyres = ratings.drafts(wrong, [tested])
    assert heavy["visitors"] == {
        "said_wrong": 2,
        "why": ["incomplete"],
        "notes": ["Not with tyres"],
    }
    assert (heavy["expected_article_ids"], heavy["reviewed"]) == (["C4.1"], False)
    assert tyres["in_scope"] is True  # it refused, and the visitor says the rules do answer it


def test_an_answer_called_wrong_is_not_given_to_the_next_visitor(traced):
    def ask():
        return client.post("/ask", json={"question": QUESTION}).json()

    share = ask()["share"]
    rate(share, right=True)
    assert ask()["cached"] is True
    rate(share, right=False)
    assert ask()["cached"] is False
