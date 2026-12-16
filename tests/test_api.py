import pytest
from fastapi.testclient import TestClient

from pitwall import __version__, api
from pitwall.answer import Answerer
from pitwall.config import Settings
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

client = TestClient(api.app)


@pytest.fixture
def with_answerer():
    def use(answerer):
        api.app.dependency_overrides[api.get_answerer] = lambda: answerer

    yield use
    api.app.dependency_overrides.clear()


def test_health_returns_ok_and_version():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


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
