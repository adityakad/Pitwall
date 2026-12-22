import json
import logging
import uuid

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from qdrant_client import QdrantClient

from fakes import CORPUS, HashEmbedder, OverlapReranker
from pitwall.answer import Answerer
from pitwall.config import Settings
from pitwall.pricing import estimate_cost
from pitwall.retrieval import RetrievalComponents
from pitwall.retrieval.vector import QdrantIndex
from pitwall.tracing import Tracer, make_tracer, span
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

IDS = [c.chunk_id for c in CORPUS]
QUESTION = "How many drivers may a competitor use in races?"


# --- cost -------------------------------------------------------------------------


def test_cost_uses_per_million_prices():
    cost = estimate_cost("gemini-3.5-flash-lite", 2_000_000, 1_000_000)
    assert cost.input == pytest.approx(0.60)
    assert cost.output == pytest.approx(2.50)
    assert cost.total == pytest.approx(3.10)


def test_cost_override_and_unknown_model():
    assert estimate_cost("my-model", 1_000_000, 0, {"my-model": (1.0, 2.0)}).total == 1.0
    assert estimate_cost("unpriced-model", 100, 100) is None  # no number beats a wrong one


# --- timings without Langfuse ---------------------------------------------------------


def test_span_outside_a_trace_is_harmless():
    with span("rerank") as obs:
        obs.update(output="ignored")


def test_ask_reports_timings_cost_and_one_log_line(caplog):
    gen = ScriptedGenerator(llm())
    answerer = Answerer(StubRetriever(IDS), gen, prices={"fake-llm": (1.0, 10.0)})
    with caplog.at_level(logging.INFO, logger="pitwall.answer"):
        resp = answerer.ask(QUESTION)

    assert {"retrieval", "generation"} <= resp.timings_ms.keys()
    assert resp.latency_ms >= resp.timings_ms["generation"]
    assert resp.trace_id is None  # tracing off
    # 900 input, 60 output tokens at $1 / $10 per 1M
    assert resp.usage.cost_usd == pytest.approx(900e-6 + 600e-6)

    [record] = [r for r in caplog.records if r.name == "pitwall.answer"]
    line = json.loads(record.getMessage())
    assert line["event"] == "ask"
    assert line["cost_usd"] == pytest.approx(resp.usage.cost_usd)
    assert line["input_tokens"] == 900
    assert QUESTION not in record.getMessage()  # no user text in logs


def test_gate_refusal_has_no_generation_or_cost():
    answerer = Answerer(StubRetriever([]), ScriptedGenerator(llm()))
    resp = answerer.ask(QUESTION)
    assert resp.refused
    assert "generation" not in resp.timings_ms
    assert resp.usage is None


def test_tracer_is_off_without_both_keys():
    assert not make_tracer(Settings(_env_file=None)).enabled
    assert not make_tracer(
        Settings(_env_file=None, langfuse_public_key="pk", langfuse_secret_key="")
    ).enabled


# --- real Langfuse SDK, spans captured in memory ---------------------------------------


@pytest.fixture
def langfuse():
    """A real Langfuse client that exports to memory: no network, no keys."""
    from langfuse import Langfuse

    exporter = InMemorySpanExporter()
    client = Langfuse(
        public_key=f"pk-lf-test-{uuid.uuid4()}",  # the SDK caches clients per public key
        secret_key="sk-lf-test",
        host="http://127.0.0.1:9",
        span_exporter=exporter,
        tracer_provider=TracerProvider(),
        environment="test",
    )
    yield client, exporter
    client.shutdown()


def _hybrid_rerank():
    index = QdrantIndex(QdrantClient(":memory:"), "test")
    index.build(CORPUS, HashEmbedder())
    settings = Settings(_env_file=None, retrieval_candidates=4)
    components = RetrievalComponents(
        settings, chunks=CORPUS, embedder=HashEmbedder(), reranker=OverlapReranker(), index=index
    )
    return components.build("hybrid_rerank")


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        (llm(citations=[(1, DRIVERS_QUOTE)]), "answered"),
        (llm(supported=False), "not_supported"),
        (llm(citations=[(1, "made up")]), "unverified_citations"),
    ],
)
def test_traces_say_how_they_ended(langfuse, monkeypatch, answer, outcome):
    client, _ = langfuse
    scores = []
    monkeypatch.setattr(client, "score_current_trace", lambda **kw: scores.append(kw))
    retriever = StubRetriever(["sporting:B1.7.1"])
    Answerer(retriever, ScriptedGenerator(answer), tracer=Tracer(client)).ask(QUESTION)
    assert scores == [{"name": "outcome", "value": outcome, "data_type": "CATEGORICAL"}]


def test_langfuse_trace_has_retrieval_rerank_and_generation_spans(langfuse):
    client, exporter = langfuse
    gen = ScriptedGenerator(llm())
    answerer = Answerer(
        _hybrid_rerank(), gen, tracer=Tracer(client), prices={"fake-llm": (1.0, 10.0)}
    )
    resp = answerer.ask(QUESTION)
    client.flush()

    spans = {s.name: s for s in exporter.get_finished_spans()}
    parent = {name: s.parent.span_id if s.parent else None for name, s in spans.items()}
    sid = {name: s.context.span_id for name, s in spans.items()}

    # ask > retrieval > hybrid > (bm25, vector); retrieval > rerank; ask > generation, verify
    assert parent["ask"] is None
    assert parent["retrieval"] == sid["ask"]
    assert parent["hybrid"] == sid["retrieval"]
    assert parent["bm25"] == parent["vector"] == sid["hybrid"]
    assert parent["rerank"] == sid["retrieval"]
    assert parent["generation"] == sid["ask"]

    attrs = spans["generation"].attributes
    assert attrs["langfuse.observation.type"] == "generation"
    assert attrs["langfuse.observation.model.name"] == "fake-llm"
    assert json.loads(attrs["langfuse.observation.usage_details"]) == {"input": 900, "output": 60}
    assert json.loads(attrs["langfuse.observation.cost_details"])["total"] == pytest.approx(
        resp.usage.cost_usd
    )
    assert spans["retrieval"].attributes["langfuse.observation.type"] == "retriever"
    assert resp.trace_id == format(spans["ask"].context.trace_id, "032x")
    assert {"bm25", "vector", "rerank"} <= resp.timings_ms.keys()


def test_langfuse_errors_never_fail_a_request():
    class BrokenClient:
        def start_as_current_observation(self, **_):
            raise ConnectionError("langfuse down")

        def get_current_trace_id(self):
            raise ConnectionError("langfuse down")

    answerer = Answerer(StubRetriever(IDS), ScriptedGenerator(llm()), tracer=Tracer(BrokenClient()))
    resp = answerer.ask(QUESTION)
    assert resp.answer
    assert "generation" in resp.timings_ms
