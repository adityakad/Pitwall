import pytest
from qdrant_client import QdrantClient

from fakes import CORPUS, HashEmbedder, OverlapReranker, make_chunk
from pitwall.abbreviations import Abbreviations
from pitwall.config import Settings
from pitwall.retrieval import SETUPS, RetrievalComponents, RetrievedChunk
from pitwall.retrieval.base import index_text, load_chunks
from pitwall.retrieval.bm25 import BM25Retriever, tokenize
from pitwall.retrieval.hybrid import HybridRetriever, RerankRetriever, reciprocal_rank_fusion
from pitwall.retrieval.vector import QdrantIndex, VectorRetriever, open_index, point_id


@pytest.fixture
def index():
    idx = QdrantIndex(QdrantClient(":memory:"), "test")
    idx.build(CORPUS, HashEmbedder())
    return idx


@pytest.fixture
def components(index):
    settings = Settings(_env_file=None, retrieval_candidates=4)
    return RetrievalComponents(
        settings, chunks=CORPUS, embedder=HashEmbedder(), reranker=OverlapReranker(), index=index
    )


def ids(hits: list[RetrievedChunk]) -> list[str]:
    return [h.chunk.chunk_id for h in hits]


# --- shared pieces ---------------------------------------------------------------


def test_tokenize_keeps_article_ids_and_stems_words():
    assert tokenize("What do Articles B6.3.2 and C3 say about Tyres?") == [
        "articl",
        "b6.3.2",
        "c3",
        "say",
        "about",
        "tyre",
    ]


def test_index_text_adds_headings_and_future_marker():
    chunk = make_chunk(
        "B5.2.2", "Body.", "Recon", heading_path=["ARTICLE B5: TTCS"], applies_from=2027
    )
    assert index_text(chunk) == (
        "ARTICLE B5: TTCS\nB5.2.2 Recon\n(Approved change applying from 2027)\nBody."
    )


def test_what_a_season_brought_is_still_marked_once_it_is_in_force():
    """So that "What changed in 2027?" finds it, but not the text it replaced."""
    now = make_chunk("B5.2.2", "New.", document_title="2027 F1 Regulations - Section B [Sporting]")
    before = now.model_copy(update={"past": True, "applies_from": 2026, "applies_until": 2026})
    assert "(Approved change applying from 2027)" in index_text(now)
    assert "applying from" not in index_text(before)


def test_an_announced_text_is_indexed_under_its_own_chapter():
    path = ["APPENDIX C7: APPROVED CHANGES", "Changes for 2028", "ARTICLE C5: POWER UNIT"]
    chunk = make_chunk("C5.5.2", "At least 187 kg.", heading_path=path, applies_from=2028)
    assert index_text(chunk).startswith("ARTICLE C5: POWER UNIT\nC5.5.2")


def test_load_chunks_roundtrip_and_missing_file(tmp_path):
    path = tmp_path / "chunks.jsonl"
    path.write_text("".join(c.model_dump_json() + "\n" for c in CORPUS))
    assert load_chunks(path) == CORPUS
    with pytest.raises(FileNotFoundError, match="make download ingest"):
        load_chunks(tmp_path / "missing.jsonl")


# --- the common interface: every setup answers the same call -----------------------


@pytest.mark.parametrize("setup", SETUPS)
def test_every_setup_finds_the_obvious_article(components, setup):
    retriever = components.build(setup)
    hits = retriever.search("maximum number of drivers a Competitor may use in a Championship", 3)
    assert retriever.name == setup
    assert 0 < len(hits) <= 3
    assert hits[0].chunk.article_id == "B1.7.1"
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)


@pytest.mark.parametrize("setup", SETUPS)
def test_every_setup_handles_empty_query(components, setup):
    assert components.build(setup).search("   ", 5) == []


def test_plain_setups_search_without_the_glossary(components):
    from pitwall.retrieval.glossary import GlossaryRetriever

    assert isinstance(components.build("hybrid"), GlossaryRetriever)
    plain = components.build("hybrid_plain")
    assert plain.name == "hybrid_plain" and not isinstance(plain, GlossaryRetriever)
    assert ids(plain.search("maximum of four drivers", k=1)) == ["sporting:B1.7.1"]


def test_versions_that_repeat_another_are_not_searched(components):
    repeat = CORPUS[-1].model_copy(update={"same_as": "sporting:B5.2.2"})
    comps = RetrievalComponents(components.settings, chunks=[*CORPUS[:-1], repeat])
    assert repeat not in comps.searchable and len(comps.searchable) == len(CORPUS) - 1


def test_unknown_setup_is_rejected(components):
    with pytest.raises(ValueError, match="unknown retrieval setup"):
        components.build("magic")


# --- individual setups -----------------------------------------------------------


def test_bm25_matches_article_id_tokens():
    hits = BM25Retriever(CORPUS).search("What does C2.3.3 require?", 1)
    assert ids(hits) == ["technical:C2.3.3"]
    assert hits[0].scores == {"bm25": hits[0].score}


def test_bm25_looks_for_the_short_form_where_the_rules_use_it():
    defined = [
        make_chunk("Appendix 1", "“Demonstration Event” (or “DE”) means an event with one car."),
        make_chunk("Appendix 2", "“Power Unit” (or “PU”) means the engine and its systems."),
    ]
    rules = [
        make_chunk("B11.7.1", "Each Competitor may carry out two (2) DE's."),
        make_chunk("B11.7.2", "No DE may exceed 15km."),
        make_chunk("B8.2.1", "Each Power Unit is sealed."),
        make_chunk("B8.2.2", "No Power Unit may be changed."),
        make_chunk("B8.2.9", "The PU mass is 185kg."),
    ]
    abbreviations = Abbreviations([*defined, *rules])
    assert abbreviations.short_for("How many demonstration events are allowed?") == ["DE"]
    assert abbreviations.short_for("Is the Power Unit sealed?") == []  # mostly written in full
    assert abbreviations.short_for("How many redemonstration eventualities?") == []

    found = BM25Retriever([*defined, *rules]).search("How many demonstration events?", 5)
    assert {"B11.7.1", "B11.7.2"} <= {h.chunk.article_id for h in found}


def test_bm25_returns_nothing_without_overlap():
    assert BM25Retriever(CORPUS).search("helicopter", 5) == []


def test_vector_finds_the_closest_chunk(index):
    hits = VectorRetriever(index, HashEmbedder(), CORPUS).search("wheelbase planes XF 3400mm", 1)
    assert hits[0].chunk == CORPUS[3]
    assert "vector" in hits[0].scores


def test_the_index_holds_ids_and_no_text(index):
    """The embedded store keeps all of it in memory, next to the texts the app has already: with
    all six sections that was too much for a 512 MB host."""
    points, _ = index.client.scroll(index.collection)
    assert {tuple(sorted(p.payload)) for p in points} == {("chunk_id", "item")}
    everything = {c.chunk_id for c in CORPUS}
    vector = HashEmbedder().embed_query("maximum of four drivers")
    assert len(index.search(vector, 2, among=everything)) == 2
    assert index.search(vector, 2, among=set()) == []


def test_without_a_server_the_vectors_are_kept_in_a_file(tmp_path):
    settings = Settings(_env_file=None, qdrant_url=None, qdrant_path=tmp_path / "index")
    built = open_index(settings)
    assert built.count() == 0
    built.build(CORPUS, HashEmbedder())
    opened = open_index(settings)  # the first is still in use: nothing is locked
    assert opened.count() == built.count() == len(CORPUS)
    query = "wheelbase planes XF XR 3400mm"
    assert [
        (h.chunk.chunk_id, pytest.approx(h.score, abs=1e-6))
        for h in VectorRetriever(built, HashEmbedder(), CORPUS).search(query)
    ] == [
        (h.chunk.chunk_id, h.score)
        for h in VectorRetriever(opened, HashEmbedder(), CORPUS).search(query)
    ]
    assert opened.vectors().keys() == {c.chunk_id for c in CORPUS}


def test_an_index_older_than_the_chunks_is_no_error(index):
    """After `make ingest` without `make index`, it knows chunks that are gone."""
    hits = VectorRetriever(index, HashEmbedder(), CORPUS[:2]).search("wheelbase", 5)
    assert {h.chunk.chunk_id for h in hits} <= {c.chunk_id for c in CORPUS[:2]}


def test_vector_refuses_empty_collection():
    empty = QdrantIndex(QdrantClient(":memory:"), "empty")
    with pytest.raises(RuntimeError, match="make index"):
        VectorRetriever(empty, HashEmbedder(), CORPUS)


def test_index_build_is_idempotent(index):
    assert index.build(CORPUS, HashEmbedder()) == len(CORPUS)
    assert point_id("sporting:B1.7.1") == point_id("sporting:B1.7.1")


# --- fusion and rerank -----------------------------------------------------------


class Fixed:
    def __init__(self, name, chunk_ids):
        self.name = name
        self.chunk_ids = chunk_ids

    def search(self, query, k=5):
        by_id = {c.chunk_id: c for c in CORPUS}
        return [
            RetrievedChunk(chunk=by_id[c], score=10 - i, scores={self.name: 10 - i})
            for i, c in enumerate(self.chunk_ids[:k])
        ]


def test_rrf_rewards_agreement_and_keeps_stage_scores():
    a = Fixed("bm25", ["sporting:B1.7.1", "sporting:B1.6.4", "sporting:B6.1.1"]).search("")
    b = Fixed("vector", ["sporting:B1.6.4", "technical:C2.3.3"]).search("")
    fused = reciprocal_rank_fusion([a, b], rrf_k=60)
    assert ids(fused)[0] == "sporting:B1.6.4"  # ranked by both
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert fused[0].scores.keys() == {"bm25", "vector", "rrf"}
    assert fused[0].ranks == {"bm25": 2, "vector": 1, "rrf": 1}
    assert fused[1].ranks == {"bm25": 1, "rrf": 2}  # the other search didn't list it
    assert len(fused) == 4  # deduplicated union


def test_weights_favour_one_ranking():
    a = Fixed("bm25", ["sporting:B1.7.1"]).search("")
    b = Fixed("vector", ["technical:C2.3.3"]).search("")
    assert ids(reciprocal_rank_fusion([a, b], weights=[1.0, 1.5]))[0] == "technical:C2.3.3"
    assert ids(reciprocal_rank_fusion([a, b], weights=[1.5, 1.0]))[0] == "sporting:B1.7.1"


def test_hybrid_asks_each_retriever_for_candidates_and_truncates():
    hybrid = HybridRetriever(
        [
            Fixed("bm25", ["sporting:B1.7.1", "sporting:B1.6.4"]),
            Fixed("vector", ["technical:C2.3.3", "sporting:B1.7.1"]),
        ],
        candidates=10,
    )
    hits = hybrid.search("q", k=2)
    assert ids(hits) == ["sporting:B1.7.1", "technical:C2.3.3"]


def test_rerank_reorders_by_cross_encoder_and_limits_candidates():
    reranker = OverlapReranker()
    base = Fixed("bm25", ["sporting:B6.1.1", "sporting:B1.6.4", "sporting:B1.7.1"])
    rerank = RerankRetriever(base, reranker, candidates=3)
    hits = rerank.search("Stop-and-Go Penalty closed Pit Lane", k=1)
    assert ids(hits) == ["sporting:B1.6.4"]
    assert reranker.calls == [3]
    assert hits[0].score == hits[0].scores["rerank"]
    assert hits[0].ranks == {"rerank": 1}
    assert rerank.name == "bm25_rerank"


def test_future_versions_are_labelled_and_found_for_their_season(components):
    search = components.build("bm25").search
    found = {h.chunk.chunk_id for h in search("Pit Lane exit opened reconnaissance laps", 5)}
    assert "sporting:B5.2.2" in found and "sporting:B5.2.2@2027" not in found
    hits = search("Pit Lane exit opened reconnaissance laps in 2027", 5)
    found = {h.chunk.chunk_id: h.chunk.applies_from for h in hits}
    assert found["sporting:B5.2.2@2027"] == 2027


# --- real models (downloads ~150 MB on first run) ---------------------------------


@pytest.mark.integration
def test_real_models_rank_the_relevant_clause_first():
    from pitwall.retrieval.models import FastEmbedEmbedder, FastEmbedReranker

    settings = Settings(_env_file=None)
    cache = str(settings.model_cache_dir)
    idx = QdrantIndex(QdrantClient(":memory:"), "it")
    idx.build(CORPUS, FastEmbedEmbedder(settings.embedding_model, cache))
    components = RetrievalComponents(
        settings,
        chunks=CORPUS,
        index=idx,
        embedder=FastEmbedEmbedder(settings.embedding_model, cache),
        reranker=FastEmbedReranker(settings.reranker_model, cache),
    )
    question = "What penalty does a driver get for entering the pit lane when it is closed?"
    for setup in SETUPS:
        assert components.build(setup).search(question, 1)[0].chunk.article_id == "B1.6.4", setup
