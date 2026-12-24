import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

from fakes import CORPUS
from pitwall import __version__, api
from pitwall.answer import Answerer
from pitwall.config import Settings
from pitwall.library import Library
from pitwall.limits import RateLimiter
from pitwall.prepared import Suggested, prepare, write
from pitwall.tracing import Tracer
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm
from test_followups import FakeCondenser

client = TestClient(api.app)
PREPARED_ANSWERS = api.prepared_answers


@pytest.fixture(autouse=True)
def fresh_limits():
    """Each test gets its own answer cache, without prepared answers, and rate limiter."""
    api.get_cache.cache_clear()
    api.get_limiter.cache_clear()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(api, "prepared_answers", list)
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
        "records_questions": False,
    }


def test_health_says_when_questions_are_recorded(with_answerer, monkeypatch):
    with_answerer(Answerer(StubRetriever([]), ScriptedGenerator(llm())))
    monkeypatch.setattr(api, "get_tracer", lambda: Tracer(client=object()))
    assert client.get("/health").json()["records_questions"] is True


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


def test_the_same_question_in_other_words_gets_the_same_answer(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    asked = "How many drivers can a team use in a season?"
    first = client.post("/ask", json={"question": asked}).json()
    other = {"question": "What is the maximum number of drivers per team in a championship?"}
    again = client.post("/ask", json=other).json()
    assert len(gen.prompts) == 1
    assert (again["question"], again["same_as"]) == (other["question"], asked)
    assert (again["answer"], again["cached"]) == (first["answer"], True)
    events = client.post("/ask/stream", json=other).text
    assert events.startswith("event: answer") and asked in events

    fresh = client.post("/ask", json=other | {"fresh": True}).json()  # "answer mine instead"
    assert (fresh["same_as"], fresh["cached"], len(gen.prompts)) == (None, False, 2)
    assert client.post("/ask", json=other).json()["same_as"] is None  # it has its own now


def test_the_search_has_to_agree_that_it_is_the_same_question(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    retriever = StubRetriever(["sporting:B1.7.1"])
    with_answerer(Answerer(retriever, gen))
    client.post("/ask", json={"question": "How many drivers can a team use in a season?"})
    retriever.hits = StubRetriever(["technical:C2.3.3"]).hits  # finds another rule
    client.post("/ask", json={"question": "How many drivers may a team use?"})
    assert len(gen.prompts) == 2


def test_a_refusal_is_not_passed_on_to_another_wording(with_answerer):
    gen = ScriptedGenerator(llm(False))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    for question in ("How many drivers can a team use?", "How many drivers may a team use?"):
        assert client.post("/ask", json={"question": question}).json()["same_as"] is None
    assert len(gen.prompts) == 2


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


# --- follow-ups and streaming -------------------------------------------------------

HISTORY = [
    {"role": "user", "content": "How many drivers can a team use?"},
    {"role": "assistant", "content": "Four (Art. B1.7.1)."},
]


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_follow_up_returns_standalone_question_and_skips_cache(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen, condenser=FakeCondenser()))
    for _ in range(2):
        body = client.post("/ask", json={"question": "and in 2027?", "history": HISTORY}).json()
        assert body["cached"] is False
    assert len(gen.prompts) == 2  # follow-ups depend on the conversation: never cached
    assert body["question"] == "and in 2027?"
    assert body["standalone_question"] == "How many drivers can a team use in 2027?"


def test_history_is_validated(with_answerer):
    with_answerer(Answerer(StubRetriever([]), ScriptedGenerator(llm())))
    bad_role = {"question": "and then?", "history": [{"role": "system", "content": "x"}]}
    assert client.post("/ask", json=bad_role).status_code == 422
    too_long = {"question": "and then?", "history": [HISTORY[0]] * 21}
    assert client.post("/ask", json=too_long).status_code == 422


def test_stream_sends_progress_then_the_answer(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen, condenser=FakeCondenser()))
    response = client.post("/ask/stream", json={"question": "and in 2027?", "history": HISTORY})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [d["stage"] if e == "stage" else e for e, d in events]
    assert names == [
        "condensing",
        "rewritten",
        "retrieving",
        "sources",
        "generating",
        "verifying",
        "answer",
    ]
    answer = events[-1][1]
    assert answer["cited_article_ids"] == ["B1.7.1"]
    assert answer["citations"][0]["entry_id"] == "sporting:B1.7.1"
    assert events[3][1]["passages"][0]["article_id"] == "B1.7.1"
    assert answer["read_entry_ids"] == ["sporting:B1.7.1"]


def test_stream_serves_cached_answer_as_one_event(with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    question = {"question": "How many drivers can a team use?"}
    client.post("/ask", json=question)
    events = parse_sse(client.post("/ask/stream", json=question).text)
    assert [e for e, _ in events] == ["answer"]
    assert events[0][1]["cached"] is True
    assert events[0][1]["read_entry_ids"] == ["sporting:B1.7.1"]  # no `sources` event to say so
    assert len(gen.prompts) == 1


def test_stream_failure_is_an_error_event(with_answerer):
    class OutOfQuota(ScriptedGenerator):
        def generate(self, system, prompt):
            raise RuntimeError("429 RESOURCE_EXHAUSTED")

    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), OutOfQuota(llm())))
    events = parse_sse(client.post("/ask/stream", json={"question": "How many drivers?"}).text)
    assert events[-1] == ("error", {"status": 503, "detail": api.QUOTA_MESSAGE})


def test_stream_rate_limit_is_429_before_streaming(with_answerer, monkeypatch):
    limiter = RateLimiter(per_minute=1, per_day=100, daily_cap=100)
    monkeypatch.setattr(api, "get_limiter", lambda: limiter)
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(llm())))
    assert client.post("/ask/stream", json={"question": "Question 1?"}).status_code == 200
    response = client.post("/ask/stream", json={"question": "Question 2?"})
    assert response.status_code == 429
    assert "wait a minute" in response.json()["detail"]


# --- regulations browser ---------------------------------------------------------------


@pytest.fixture
def with_library():
    from test_library import CHUNKS, URL

    api.app.dependency_overrides[api.get_library] = lambda: Library(CHUNKS, {"sporting": URL})
    yield
    api.app.dependency_overrides.pop(api.get_library, None)


def test_regulations_lists_documents_with_cache_header(with_library):
    response = client.get("/regulations")
    assert response.status_code == 200
    assert response.json()[0]["key"] == "sporting"
    assert response.headers["cache-control"] == api.BROWSE_CACHE


def test_text_of_another_edition_is_refused(with_library):
    """The web app is deployed first, and would keep the old text for an hour."""
    from test_library import CHUNKS

    url = "https://fia.com/fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf"
    library = Library(CHUNKS, {("sporting", 2026): url})
    api.app.dependency_overrides[api.get_library] = lambda: library
    assert client.get("/regulations?edition=2026-09").status_code == 200
    assert client.get("/regulations").status_code == 200
    refused = client.get("/regulations?edition=2026-10")
    assert refused.status_code == 409 and "2026-09" in refused.json()["detail"]
    assert "cache-control" not in refused.headers


def test_contents_and_unknown_document(with_library):
    toc = client.get("/regulations/sporting/contents").json()
    assert toc["chapters"][0]["heading"] == "ARTICLE B1: ORGANISATION"
    assert client.get("/regulations/financial/contents").status_code == 404


def test_entry_by_id_including_ids_with_spaces_and_colons(with_library):
    entry = client.get("/regulations/entries/sporting:B5.2.2").json()
    assert entry["versions"][0]["id"] == "sporting:B5.2.2@2027"
    definition = client.get("/regulations/entries/sporting:Appendix%20B1:current-car")
    assert definition.json()["title"] == "Current Car"
    assert client.get("/regulations/entries/sporting:Z9").status_code == 404


def test_search_puts_exact_article_first_then_retrieval(with_library, with_answerer):
    retriever = StubRetriever(["sporting:B5.2.2", "sporting:B1.7.1", "sporting:B1.6.4"])
    with_answerer(Answerer(retriever, ScriptedGenerator(llm())))
    hits = client.get("/regulations/search", params={"q": "B5.2.2"}).json()
    # exact matches (current rule, 2027 change); B5.2.2 again from retrieval is not repeated;
    # B1.7.1 and B1.6.4 are not in this small library, so they are skipped
    assert [(h["entry"]["id"], h["exact"]) for h in hits] == [
        ("sporting:B5.2.2", True),
        ("sporting:B5.2.2@2027", True),
    ]
    assert hits[0]["snippet"].startswith("B5.2.2 The Pit Lane exit")


def test_search_validates_query(with_library, with_answerer):
    with_answerer(Answerer(StubRetriever([]), ScriptedGenerator(llm())))
    assert client.get("/regulations/search", params={"q": "x"}).status_code == 422
    assert client.get("/regulations/search").status_code == 422


# --- CORS ------------------------------------------------------------------------------


def test_cors_origins_parse():
    s = Settings(_env_file=None, cors_origins=" https://a.vercel.app/, http://localhost:3000 ,")
    assert s.cors_origin_list == ["https://a.vercel.app", "http://localhost:3000"]
    assert Settings(_env_file=None).cors_origin_list == []


def test_cors_allows_listed_origins_and_preview_regex():
    from fastapi import FastAPI

    demo = FastAPI()
    demo.get("/ping")(lambda: {"ok": True})
    api.add_cors(
        demo,
        Settings(
            _env_file=None,
            cors_origins="https://pitwall.vercel.app",
            cors_origin_regex=r"https://pitwall-[a-z0-9-]+\.vercel\.app",
        ),
    )
    c = TestClient(demo)
    for origin in ("https://pitwall.vercel.app", "https://pitwall-git-main-x.vercel.app"):
        r = c.get("/ping", headers={"Origin": origin})
        assert r.headers["access-control-allow-origin"] == origin
    r = c.get("/ping", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    preflight = c.options(
        "/ping",
        headers={
            "Origin": "https://pitwall.vercel.app",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code == 200


def test_index_redirects_to_the_web_app_when_configured(monkeypatch):
    monkeypatch.setattr(
        api,
        "get_settings",
        lambda: Settings(_env_file=None, web_app_url="https://pitwall.vercel.app"),
    )
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "https://pitwall.vercel.app"


def test_render_cors_regex_allows_the_vercel_project_only():
    """The pattern in render.yaml: the project's production, generated and preview addresses."""
    import re
    from pathlib import Path

    from fastapi import FastAPI

    render = Path(__file__).parents[1] / "render.yaml"
    pattern = re.search(r"CORS_ORIGIN_REGEX\s+value: (\S+)", render.read_text()).group(1)
    demo = FastAPI()
    demo.get("/ping")(lambda: {"ok": True})
    api.add_cors(demo, Settings(_env_file=None, cors_origin_regex=pattern))
    c = TestClient(demo)

    def allowed(origin: str) -> bool:
        r = c.get("/ping", headers={"Origin": origin})
        return r.headers.get("access-control-allow-origin") == origin

    for origin in (
        "https://pitwall.vercel.app",
        "https://pitwall-r64n.vercel.app",
        "https://pitwall-git-main-adityakad.vercel.app",
    ):
        assert allowed(origin), origin
    for origin in (
        "https://evilpitwall.vercel.app",
        "https://pitwall.vercel.app.evil.com",
        "http://pitwall.vercel.app",
        "https://pitwall.vercel.app:8443",
    ):
        assert not allowed(origin), origin


# --- share links and approved changes ---------------------------------------------------


@pytest.fixture
def share_secret(monkeypatch):
    settings = Settings(_env_file=None, share_secret="secret")
    monkeypatch.setattr(api, "get_settings", lambda: settings)


def ask_for_share(with_answerer) -> str | None:
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    with_answerer(Answerer(StubRetriever(["sporting:B1.7.1"]), gen))
    return client.post("/ask", json={"question": "How many drivers?"}).json()["share"]


def test_answer_can_be_opened_from_its_share_link(share_secret, with_answerer):
    token = ask_for_share(with_answerer)
    api.app.dependency_overrides[api.get_library] = lambda: Library(CORPUS)
    response = client.get(f"/shared/{token}")
    assert response.status_code == 200
    body = response.json()
    assert body["question"] == "How many drivers?"
    assert body["citations"][0]["quote"] == DRIVERS_QUOTE
    assert body["outdated"] is False


def test_altered_share_link_is_404(share_secret, with_answerer):
    token = ask_for_share(with_answerer)
    api.app.dependency_overrides[api.get_library] = lambda: Library(CORPUS)
    assert client.get(f"/shared/A{token}").status_code == 404
    assert client.get("/shared/nonsense").status_code == 404


def test_without_a_secret_nothing_can_be_shared(monkeypatch, with_answerer):
    monkeypatch.setattr(api, "get_settings", lambda: Settings(_env_file=None))
    assert ask_for_share(with_answerer) is None
    api.app.dependency_overrides[api.get_library] = lambda: Library(CORPUS)
    assert client.get("/shared/anything").status_code == 404


def test_suggested_question_is_answered_without_gemini(monkeypatch, tmp_path, with_answerer):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), gen)
    path = tmp_path / "answers.json"
    question = Suggested(slug="drivers", question="How many drivers?")
    write(path, prepare([question], {}, answerer, date(2026, 12, 22))[0])
    settings = Settings(
        _env_file=None, prepared_answers_path=path, share_secret="secret", daily_request_cap=0
    )
    monkeypatch.setattr(api, "prepared_answers", PREPARED_ANSWERS)
    monkeypatch.setattr(api, "get_settings", lambda: settings)
    monkeypatch.setattr(api, "_library", lambda: Library(CORPUS))
    with_answerer(answerer)
    gen.prompts.clear()

    body = client.post("/ask", json={"question": "how many drivers"}).json()  # no 429: not counted
    assert (body["prepared_on"], body["cached"], gen.prompts) == ("2026-12-22", True, [])
    api.app.dependency_overrides[api.get_library] = lambda: Library(CORPUS)
    shared = client.get(f"/shared/{body['share']}").json()
    assert (shared["answered_on"], shared["answer"]) == ("2026-12-22", body["answer"])


def test_changes_endpoint(with_library):
    assert client.get("/regulations/changes/numbers").json() == []
    response = client.get("/regulations/changes")
    assert response.status_code == 200
    assert "max-age" in response.headers["cache-control"]
