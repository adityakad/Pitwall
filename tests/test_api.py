import pytest
from fastapi.testclient import TestClient

from pitwall import __version__, api
from pitwall.answer import Answerer
from pitwall.config import Settings
from pitwall.limits import RateLimiter
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

client = TestClient(api.app)


@pytest.fixture(autouse=True)
def fresh_limits():
    """Each test gets its own answer cache and rate limiter."""
    api.get_cache.cache_clear()
    api.get_limiter.cache_clear()
    yield
    api.get_cache.cache_clear()
    api.get_limiter.cache_clear()


@pytest.fixture
def with_answerer(monkeypatch):
    def use(answerer):
        api.app.dependency_overrides[api.get_answerer] = lambda: answerer
        monkeypatch.setattr(api, "_answerer", lambda: answerer)

    yield use
    api.app.dependency_overrides.clear()


def test_health_ok_names_the_setup(with_answerer):
    with_answerer(Answerer(StubRetriever([]), ScriptedGenerator(llm())))
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "retrieval_setup": "stub",
        "detail": None,
    }


def test_health_is_503_when_not_configured(monkeypatch):
    monkeypatch.setattr(api, "get_settings", lambda: Settings(_env_file=None, gemini_api_key=None))
    api._answerer.cache_clear()
    try:
        response = client.get("/health")
    finally:
        api._answerer.cache_clear()
    assert response.status_code == 503  # Render then marks the deploy as failed
    assert response.json()["status"] == "unavailable"
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_index_page_and_assets_are_served():
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert 'id="ask-form"' in page.text
    for asset in ("/static/app.js", "/static/style.css"):
        assert client.get(asset).status_code == 200


def test_ask_returns_answer_citations_and_snippets(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    response = client.post("/ask", json={"question": "How many drivers can a team use?"})
    assert response.status_code == 200
    body = response.json()
    assert body["refused"] is False
    assert body["cited_article_ids"] == ["B1.7.1"]
    assert body["citations"][0]["quote"] == DRIVERS_QUOTE
    assert body["citations"][0]["page"] == 1


def test_ask_refusal_is_a_200_with_refused_flag(with_answerer):
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(llm(False))))
    body = client.post("/ask", json={"question": "Who won Monaco in 2023?"}).json()
    assert body["refused"] is True
    assert body["citations"] == []


def test_ask_validates_question(with_answerer):
    with_answerer(Answerer(StubRetriever([]), ScriptedGenerator(llm())))
    assert client.post("/ask", json={"question": ""}).status_code == 422
    assert client.post("/ask", json={}).status_code == 422


def test_ask_llm_failure_is_502(with_answerer):
    class Broken(ScriptedGenerator):
        def generate(self, system, prompt):
            raise ConnectionError("upstream down")

    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), Broken(llm())))
    response = client.post("/ask", json={"question": "How many drivers?"})
    assert response.status_code == 502
    assert "upstream" not in response.text


def test_ask_without_gemini_key_is_503(monkeypatch):
    monkeypatch.setattr(api, "get_settings", lambda: Settings(_env_file=None, gemini_api_key=None))
    api._answerer.cache_clear()
    try:
        response = client.post("/ask", json={"question": "How many drivers?"})
    finally:
        api._answerer.cache_clear()
    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]


def test_repeat_question_is_served_from_cache(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    first = client.post("/ask", json={"question": "How many drivers can a team use?"}).json()
    again = client.post("/ask", json={"question": "  how many drivers can a team use "}).json()
    assert len(gen.prompts) == 1  # one LLM call
    assert (first["cached"], again["cached"]) == (False, True)
    assert again["answer"] == first["answer"]


def test_rate_limit_is_429_with_a_message(with_answerer, monkeypatch):
    limiter = RateLimiter(per_minute=2, per_day=100, daily_cap=100)
    monkeypatch.setattr(api, "get_limiter", lambda: limiter)
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(llm())))
    codes = [client.post("/ask", json={"question": f"Question {i}?"}).status_code for i in range(3)]
    assert codes == [200, 200, 429]
    response = client.post("/ask", json={"question": "Question 9?"})
    assert "wait a minute" in response.json()["detail"]


def test_gemini_quota_error_is_503_with_a_message(with_answerer):
    class OutOfQuota(ScriptedGenerator):
        def generate(self, system, prompt):
            raise RuntimeError("429 RESOURCE_EXHAUSTED. quota exceeded")

    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), OutOfQuota(llm())))
    response = client.post("/ask", json={"question": "How many drivers?"})
    assert response.status_code == 503
    assert "quota" in response.json()["detail"]
