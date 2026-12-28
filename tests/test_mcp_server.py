"""The rules for other AI assistants: what the tools say, and that real clients can call them."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anyio
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from starlette.routing import Route

from fakes import make_chunk
from pitwall import api
from pitwall.answer import Answerer
from pitwall.assistants import Assistants
from pitwall.atlas import source_hashes
from pitwall.config import Settings
from pitwall.ingest.editions import combine
from pitwall.library import Library
from pitwall.mcp_server import EXAMPLES, MAX_CHARS, Rulebook, make_server
from pitwall.retrieval.base import RetrievedChunk
from test_answer import ScriptedGenerator, StubRetriever, llm

SITE = "https://pitwall.example"
ROOT = Path(__file__).parents[1]
TWO_BOOKS = {
    2026: {
        "B2.5.2": "The race is at least 305 km long.",
        "B8.2.1": "Seals are described in Article B8.2.4.",
        "B8.2.2": "Each driver may use no more than three engines in a Championship.",
        "B8.2.3": "In 2026 a driver may use one more engine than Article B8.2.2 allows.",
        "B8.2.4": "The FIA attaches four seals to every engine before it is first used.",
        "B8.2.5": "Spare gearboxes are kept in a locked room next to the garage.",
    },
    2027: {
        "B2.5.2": "The race is at least 290 km long.",
        "B8.2.1": "Seals are described in Article B8.2.4.",
        "B8.2.2": "Each driver may use no more than three engines in a Championship.",
        "B8.2.3": "The FIA attaches four seals to every engine before it is first used.",
        "B8.2.6": "Fans that cool the brakes must be off once the signal is given.",
    },
}


def _book(season: int) -> list:
    headings = {"B2": ["ARTICLE B2: FORMAT"], "B8": ["ARTICLE B8: LIMITS", "B8.2 Units"]}
    return [
        make_chunk(
            number,
            f"{number} {text}",
            "Units" if number.startswith("B8") else "Distance",
            heading_path=headings[number[:2]],
            document_title=f"{season} F1 Regulations - Section B [Sporting]",
            page_start=page,
            page_end=page,
        )
        for page, (number, text) in enumerate(TWO_BOOKS[season].items(), start=10)
    ]


class Closest:
    """Every rule, the one with the most words of the question first."""

    def __init__(self, chunks) -> None:
        self.chunks, self.asked = chunks, []

    def __call__(self, query: str, k: int) -> list[RetrievedChunk]:
        self.asked.append(query)
        words = set(query.lower().split())
        ranked = sorted(self.chunks, key=lambda c: -len(words & set(c.text.lower().split())))
        return [RetrievedChunk(chunk=c, score=1.0) for c in ranked[:k]]


@pytest.fixture
def rules() -> Rulebook:
    chunks, editions = combine([_book(2026), _book(2027)])
    urls = {("sporting", y): f"https://www.fia.com/{y}.pdf" for y in (2026, 2027)}
    return Rulebook(Library(chunks, urls, editions), Closest(chunks), SITE)


# --- what the tools say -------------------------------------------------------------------


def test_a_rule_comes_word_for_word_with_its_season_and_its_links(rules):
    text = rules.read_rule("Art. B8.2.2")
    assert "# Art. B8.2.2: Units (Section B, Sporting)" in text
    assert "B8.2.2 Each driver may use no more than three engines in a Championship." in text
    assert "Holds for 2026 on; the 2027 rulebook repeats it word for word." in text
    assert "The FIA's PDF: https://www.fia.com/2026.pdf#page=12" in text
    assert f"On PitWall: {SITE}/regulations/sporting/B8.2.2" in text


def test_the_rule_that_makes_an_exception_is_named(rules):
    """Art. B8.2.2 doesn't say that B8.2.3 allows one more."""
    assert "## Rules that name it (an exception may be there)\nArt. B8.2.3" in rules.read_rule(
        "B8.2.2"
    )
    assert "Rules that name it" not in rules.read_rule("B8.2.2", 2027)  # gone by then


def test_a_number_means_the_rule_that_has_it_in_the_season_asked_about(rules):
    now, then = rules.read_rule("B8.2.3"), rules.read_rule("B8.2.3", 2027)
    assert "one more engine" in now and "isn't in the rules after that" in now
    assert "four seals" in then
    assert "- 2026 only: Art. B8.2.4\n- 2027 on: the same words, as Art. B8.2.3" in then


def test_a_removed_rule_says_so(rules):
    text = rules.read_rule("sporting:B8.2.5", 2027)
    assert "Not in the rules any more from 2027 on. This is its last text." in text
    assert "- 2027 on: no longer in the rules" in text


def test_a_heading_lists_its_rules(rules):
    text = rules.read_rule("B8", 2027)
    assert text.startswith("# B8 in 2027: 4 rules.")
    assert "- B8.2.6 Units: Fans that cool the brakes" in text
    assert rules.compare_seasons("B8.2").startswith("# B8.2 in 2026: 5 rules.")


@pytest.mark.parametrize(
    ("call", "said"),
    [
        (lambda r: r.read_rule("B99.1"), "search_rules finds rules by topic"),
        (lambda r: r.read_rule("B8.2.6"), "use 'sporting:B8.2.6@2027'"),
        (lambda r: r.read_rule("B8.2.2", 2024), "Only the rules from 2026 on"),
        (lambda r: r.list_changes(2031), "There are some for: [2027]"),
        (lambda r: r.list_changes(2027, "C3"), "Nothing in 'C3' changes in 2027"),
    ],
)
def test_a_mistake_is_explained_so_that_the_model_can_put_it_right(rules, call, said):
    with pytest.raises(ToolError, match=said.replace("[", r"\[").replace("]", r"\]")):
        call(rules)


def test_comparing_gives_the_edit_and_both_texts(rules):
    text = rules.compare_seasons("B2.5.2")
    assert "“The race is at least 305 km long.” becomes “The race is at least 290 km long.”" in text
    assert "## The text for 2026 only (Art. B2.5.2)\nB2.5.2 The race is at least 305 km" in text
    assert "## The text for 2027 on (Art. B2.5.2)\nB2.5.2 The race is at least 290 km" in text
    assert "No change: the 2027 rulebook (Issue 09) repeats it" in rules.compare_seasons("B8.2.2")


def test_changes_are_counted_by_chapter_then_listed(rules):
    overview = rules.list_changes()
    assert overview.startswith("# 5 rules change in 2027")
    assert "### Section B, Sporting: 5\n- B2 FORMAT: 1\n- B8 LIMITS: 4" in overview
    listed = rules.list_changes(2027, "B8")
    assert "- B8.2.3 (was B8.2.4) Units: the same words" in listed
    assert "- B8.2.5 Units: gone: Spare gearboxes" in listed
    assert "- B8.2.6 Units: new: Fans" in listed
    assert "B2.5.2" not in listed and "B2.5.2" in rules.list_changes(2027, "Section B")


def test_search_asks_about_the_season_given(rules):
    text = rules.search_rules("how many engines may a driver use in 2026", 2027, 1)
    assert rules._search.asked == ["how many engines may a driver use in 2027"]
    assert text.count("## Art.") == 1
    assert "three engines" in text and "id: sporting:B8.2.2" in text


def test_only_very_long_texts_are_cut():
    long = make_chunk("Appendix C2", "word " * MAX_CHARS, "Drawings")
    text = Rulebook(Library([long]), Closest([long])).read_rule("Appendix C2")
    assert len(text) < MAX_CHARS + 600
    assert "characters left out. search_rules finds passages" in text


# --- the protocol -------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_an_assistant_can_connect_and_call_a_tool(rules, mode):
    """`legacy` is the protocol of assistants that haven't moved to the 2026-07-28 version."""

    async def talk():
        async with Client(make_server(lambda: rules), mode=mode) as assistant:
            tools = {t.name: t for t in (await assistant.list_tools()).tools}
            found = await assistant.call_tool("read_rule", {"article": "B8.2.2"})
            wrong = await assistant.call_tool("read_rule", {"article": "B99"})
            return assistant.instructions, tools, found, wrong

    instructions, tools, found, wrong = anyio.run(talk)
    assert "Look a rule up before you state it" in instructions
    assert set(tools) == {"search_rules", "read_rule", "compare_seasons", "list_changes"}
    assert all(t.annotations.read_only_hint and t.description for t in tools.values())
    assert not found.is_error and "three engines" in found.content[0].text
    assert wrong.is_error and "There is no 'B99' in the rules" in wrong.content[0].text


CALL = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/call",
    "params": {"name": "read_rule", "arguments": {"article": "B8.2.2"}},
}
HEADERS = {"accept": "application/json, text/event-stream"}


@pytest.fixture
def served(rules):
    settings = Settings(
        _env_file=None,
        cors_origins="https://pitwall.example",
        cors_origin_regex=r"https://pitwall-[a-z]+\.example",
        web_app_url=SITE,
    )
    started = []

    def load():
        started.append(1)
        return make_server(lambda: rules)

    assistants = Assistants(load, settings.trusts_origin, settings.connect_page)
    app = FastAPI(lifespan=lambda _: assistants.run())
    app.router.routes.append(Route("/mcp", endpoint=assistants))
    with TestClient(app) as client:
        client.started = started
        yield client


def test_a_single_request_is_enough(served):
    """No session to keep: the free host may stop between two requests."""
    answer = served.post("/mcp", json=CALL, headers=HEADERS)
    assert answer.status_code == 200
    assert "three engines" in answer.json()["result"]["content"][0]["text"]
    assert "mcp-session-id" not in answer.headers


def test_the_server_starts_at_the_first_call_and_once(served):
    """Its library takes long to load, and most visitors never need it."""
    served.get("/mcp", headers={"accept": "text/html"}, follow_redirects=False)
    served.post("/mcp", json=CALL, headers={**HEADERS, "origin": "https://evil.com"})
    assert served.started == []
    with ThreadPoolExecutor(4) as pool:
        answers = pool.map(lambda _: served.post("/mcp", json=CALL, headers=HEADERS), range(4))
    assert [a.status_code for a in answers] == [200] * 4
    assert served.started == [1]


def test_a_failed_start_is_tried_again(rules):
    tries = []

    def load():
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("no memory")
        return make_server(lambda: rules)

    assistants = Assistants(load, lambda _: True, None)
    app = FastAPI(lifespan=lambda _: assistants.run())
    app.router.routes.append(Route("/mcp", endpoint=assistants))
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.post("/mcp", json=CALL, headers=HEADERS).status_code == 500
        assert client.post("/mcp", json=CALL, headers=HEADERS).status_code == 200


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("https://pitwall.example", 200),
        ("https://pitwall-preview.example", 200),
        ("https://pitwall-preview.example.evil.com", 403),
        ("https://evil.com", 403),
    ],
)
def test_other_websites_may_not_call_it(served, origin, status):
    answer = served.post("/mcp", json=CALL, headers={**HEADERS, "origin": origin})
    assert answer.status_code == status


def test_a_person_who_opens_the_address_gets_the_page_about_it(served):
    answer = served.get("/mcp", headers={"accept": "text/html"}, follow_redirects=False)
    assert (answer.status_code, answer.headers["location"]) == (307, f"{SITE}/connect")
    assert served.get("/mcp").status_code == 405


def test_a_huge_request_is_refused(served):
    big = {**CALL, "params": {"name": "read_rule", "arguments": {"article": "x" * 100_000}}}
    assert served.post("/mcp", json=big, headers=HEADERS).status_code == 413


@pytest.fixture
def clean_api():
    kept = (api._rulebook, api.get_cache)
    for cached in kept:
        cached.cache_clear()
    yield
    for cached in kept:
        cached.cache_clear()


def test_the_api_serves_it_with_its_own_rules(clean_api, monkeypatch, rules):
    """The whole app, started the way the server starts it. Then without its rules."""
    answerer = Answerer(StubRetriever(["sporting:B1.7.1"]), ScriptedGenerator(llm()))
    monkeypatch.setattr(api, "_library", lambda: rules.library)
    monkeypatch.setattr(api, "_answerer", lambda: answerer)
    with TestClient(api.app) as client:
        answer = client.post("/mcp", json=CALL, headers=HEADERS).json()
        assert "three engines" in answer["result"]["content"][0]["text"]

        def not_loaded():
            raise api.NotConfiguredError("no index")

        monkeypatch.setattr(api, "_rulebook", not_loaded)
        answer = client.post("/mcp", json=CALL, headers=HEADERS).json()["result"]
        assert answer["isError"] and "aren't loaded" in answer["content"][0]["text"]


def test_the_web_apps_examples_are_from_the_pinned_documents():
    """A build output: `make atlas` again after changing data/sources.json."""
    kept = json.loads((ROOT / "web/data/connect.json").read_text())
    assert kept["sources"] == source_hashes(ROOT / "data/sources.json")
    assert [(c["tool"], c["arguments"]) for c in kept["calls"]] == list(EXAMPLES)
    assert all(len(c["text"]) > 500 for c in kept["calls"])
