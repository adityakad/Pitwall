"""A question is answered from the rules of the season it asks about."""

import pytest

from fakes import HashEmbedder, OverlapReranker, make_chunk
from pitwall.config import Settings
from pitwall.ingest.editions import add_edition
from pitwall.retrieval.bm25 import BM25Retriever
from pitwall.retrieval.factory import RetrievalComponents
from pitwall.retrieval.numbers import articles_named
from pitwall.retrieval.seasons import Seasons, without_years, years_asked
from pitwall.retrieval.vector import QdrantIndex

NEXT = "2027 F1 Regulations - Section B [Sporting]"
SEALS = "The FIA attaches {} seals to each element of the Power Unit before its first use."
RIMS = "Wheel rims are limited to {} sets for each Competitor in the Championship."


def chunks():
    now = [
        make_chunk("B8.2.1", f"B8.2.1 {SEALS.format('four')}"),
        make_chunk("B8.2.2", "B8.2.2 A team may swap Power Unit elements between its two cars."),
        make_chunk("B8.2.3", "B8.2.3 Each driver has one gearbox for four Competitions."),
        make_chunk("B9.1.1", "B9.1.1 Work on the cars stops during the Restricted Period."),
    ]
    then = [
        make_chunk("B8.2.1", f"B8.2.1 {SEALS.format('five')}"),
        make_chunk("B8.2.2", "B8.2.2 Each driver has one gearbox for four Competitions."),
        make_chunk("B8.3.1", f"B8.3.1 {RIMS.format('ten')}"),
        make_chunk("B9.1.1", "B9.1.1 Work on the cars stops during the Restricted Period."),
    ]
    for chunk in then:
        chunk.document_title = NEXT
    return add_edition(now, then)[0]


@pytest.fixture(scope="module")
def components():
    from qdrant_client import QdrantClient

    index = QdrantIndex(QdrantClient(":memory:"), "test")
    searchable = RetrievalComponents(Settings(), chunks=chunks()).searchable
    index.build(searchable, HashEmbedder())
    return RetrievalComponents(
        Settings(),
        chunks=chunks(),
        embedder=HashEmbedder(),
        reranker=OverlapReranker(),
        index=index,
    )


def ids(hits):
    return [h.chunk.chunk_id.removeprefix("sporting:") for h in hits]


@pytest.mark.parametrize(
    ("question", "years"),
    [
        ("How long is the Race?", []),
        ("What changes in 2027 and 2028?", [2027, 2028]),
        ("What is new next season?", [2027]),
        ("Is it 2026 or 1998?", [2026]),
    ],
)
def test_years_asked(question, years):
    assert years_asked(question, 2026) == years


def test_the_season_asked_about():
    seasons = Seasons(chunks())
    assert seasons.asked("How many seals?") == 2026
    assert seasons.asked("How many seals in 2027?") == 2027
    assert seasons.asked("How many seals in 2031?") == 2027  # the latest there is
    assert seasons.asked("How many seals in 2020?") == 2026
    assert Seasons([]).asked("anything") == 0


@pytest.mark.parametrize("setup", ["bm25", "vector", "hybrid", "hybrid_rerank"])
def test_only_the_version_of_that_season_is_found(components, setup):
    search = components.build(setup).search
    now = ids(search("seals on each element of the Power Unit", k=5))
    then = ids(search("seals on each element of the Power Unit in 2027", k=5))
    assert now[0] == "B8.2.1" and "B8.2.1@2027" not in now
    assert then[0] == "B8.2.1@2027" and "B8.2.1" not in then


def test_repeated_rules_are_found_for_both_seasons(components):
    search = components.build("hybrid").search
    assert ids(search("work during the Restricted Period", k=1)) == ["B9.1.1"]
    assert ids(search("work during the Restricted Period in 2027", k=1)) == ["B9.1.1"]


def test_a_rule_that_only_one_season_has_is_found_from_the_other(components):
    """ "Is there a limit on wheel rims?" Not in 2026, but saying nothing would mislead."""
    search = components.build("hybrid").search
    assert ids(search("How many wheel rims?", k=1)) == ["B8.3.1@2027"]
    assert ids(search("swap elements between cars in 2027", k=1)) == ["B8.2.2"]


def test_other_seasons_do_not_change_the_scores():
    """A word that all versions repeat must not count as less rare."""
    changed = ("sporting:B8.2.1@2027", "sporting:B8.2.2@2027")
    now = [c for c in chunks() if c.chunk_id not in changed]
    alone = BM25Retriever(now).search("seals gearbox", k=5)
    together = BM25Retriever(chunks()).search("seals gearbox", k=5)
    assert len(together) == 2
    assert {h.chunk.chunk_id: h.score for h in together} == {
        h.chunk.chunk_id: h.score for h in alone
    }


@pytest.mark.parametrize(
    ("question", "searched"),
    [
        ("How long will races be in 2027?", "How long will races be?"),
        ("Will the 2027 race distance be longer?", "Will race distance be longer?"),
        ("Fuel flow limit next season", "Fuel flow limit"),
        ("What changes in 2027?", "What changes in 2027?"),
        ("2027", "2027"),
    ],
)
def test_the_year_picks_the_rules_and_is_not_searched_for(question, searched):
    assert without_years(question) == searched


# --- articles named in the question ---------------------------------------------------


def test_articles_named():
    assert articles_named("Compare B8.2.1 with Art. c5.2.7 and B8.2.1.") == ["B8.2.1", "C5.2.7"]
    assert articles_named("What do A2.2.1, D4.1.2, E2.3.1 and F3.1.1 say about F1?") == [
        "A2.2.1",
        "D4.1.2",
        "E2.3.1",
        "F3.1.1",
    ]
    assert articles_named("What does Article B8.2.7.a say?") == ["B8.2.7"]
    assert articles_named("What is in B8, or 5.2.7, or section C?") == []


@pytest.mark.parametrize("setup", ["bm25", "vector", "hybrid", "hybrid_rerank"])
def test_a_named_article_comes_first(components, setup):
    hits = components.build(setup).search("What does Article B9.1.1 say?", k=3)
    assert ids(hits)[0] == "B9.1.1" and len(ids(hits)) == len(set(ids(hits))) <= 3
    assert hits[0].added == "named" and all(h.added is None for h in hits[1:])


def test_a_number_means_that_seasons_rule_then_the_one_that_has_it_now(components):
    search = components.build("hybrid").search
    assert ids(search("What does B8.2.2 say?", k=4))[0] == "B8.2.2"
    assert ids(search("What does B8.2.2 say in 2027?", k=4))[:2] == ["B8.2.2@2027", "B8.2.2"]


def test_a_heading_stands_for_its_clauses(components):
    hits = components.build("hybrid").search("Explain B8.2", k=6)
    assert ids(hits)[:3] == ["B8.2.1", "B8.2.2", "B8.2.3"]


def test_an_unknown_number_changes_nothing(components):
    search = components.build("bm25").search
    assert all(h.added is None for h in search("seals in B99.1.1", k=3))
