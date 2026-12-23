from qdrant_client import QdrantClient

from fakes import HashEmbedder, make_chunk
from pitwall.retrieval.items import list_items
from pitwall.retrieval.vector import QdrantIndex, VectorRetriever

LIMITS = make_chunk(
    "B8.2.2",
    "Each driver may use no more than:\na. 3 engines (ICE)\nb. 3 turbochargers (TC)\n"
    "used one at a time.\nc. 2 MGU-K units",
    "Power Unit Limits",
)
TABLE = make_chunk(
    "B6.2.4",
    "Sets per driver:\n| Tyre | Normal | Sprint |\n|---|---|---|\n"
    "| Hard | 2 | 2 |\n| Medium | 3 | 4 |\n| Soft | 8 | 6 |",
    "Tyre Allocation",
)


def test_each_lettered_item_carries_the_articles_opening():
    items = list_items(LIMITS)
    assert len(items) == 3
    assert items[1] == (
        "B8.2.2 Power Unit Limits\nEach driver may use no more than:\n"
        "b. 3 turbochargers (TC)\nused one at a time."
    )


def test_each_table_row_carries_its_headings():
    items = list_items(TABLE)
    assert len(items) == 3
    assert items[2].endswith("| Tyre | Normal | Sprint |\n| Soft | 8 | 6 |")


def test_short_lists_and_prose_have_no_items():
    assert list_items(make_chunk("B1", "Either:\na. this\nb. that")) == []
    assert list_items(make_chunk("B1", "The car must be safe.")) == []


def test_a_match_on_an_item_counts_for_its_article_once():
    index = QdrantIndex(QdrantClient(":memory:"), "items")
    passing = make_chunk("B1.1.1", "MGU-K is mentioned in passing here.")
    chunks = [LIMITS, TABLE, passing]
    index.build(chunks, HashEmbedder())
    hits = VectorRetriever(index, HashEmbedder(), chunks).search("2 MGU-K units", k=3)
    ids = [h.chunk.article_id for h in hits]
    assert len(ids) == len(set(ids)) == 3
