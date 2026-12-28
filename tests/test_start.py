"""The start of the API: a free host stops it when nobody visits, so a visitor may wait for it."""

import gc
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from pitwall import memory, serve
from pitwall.answer.condense import GeminiCondenser
from pitwall.answer.generator import GeminiGenerator
from pitwall.config import Settings
from pitwall.retrieval import RetrievalComponents
from pitwall.retrieval.bm25 import tokenize

LATER = ("mcp", "google.genai", "fastembed.rerank")


def test_libraries_the_first_page_doesnt_need_are_loaded_later():
    """Each second of work at the start is about ten for a visitor, on a tenth of a processor."""
    code = f"import sys, pitwall.api; print([m for m in {LATER} if m in sys.modules])"
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert found.stdout.strip() == "[]"


def test_a_generator_costs_nothing_until_it_is_asked(monkeypatch):
    monkeypatch.setitem(sys.modules, "google.genai", None)  # importing it would fail
    assert GeminiGenerator("key", "some-model").model == "some-model"


def test_first_questions_at_once_share_one_client(monkeypatch):
    """Google's client closes its connections when Python drops it: with a client for each, an
    answer failed in the middle."""
    made = []

    class Client:
        def __init__(self, **_):
            time.sleep(0.05)
            made.append(self)
            self.models = self

        def generate_content(self, **_):
            text = '{"question": "How long is the race?"}'
            return SimpleNamespace(parsed=None, text=text, usage_metadata=None)

    monkeypatch.setattr("google.genai.Client", Client)
    condenser = GeminiCondenser("key", "some-model")
    with ThreadPoolExecutor(4) as pool:
        asked = list(pool.map(lambda _: condenser.condense([], "How long?"), range(4)))
    assert {question for question, _ in asked} == {"How long is the race?"} and len(made) == 1


@pytest.fixture
def collector():
    yield
    gc.unfreeze()
    gc.enable()


def test_the_garbage_collector_rests_while_the_app_loads(collector, monkeypatch):
    import uvicorn

    seen = {}
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setattr(
        uvicorn, "run", lambda app, **kw: seen.update(app=app, collects=gc.isenabled(), **kw)
    )
    serve.main()
    assert seen["app"] == "pitwall.api:app" and seen["port"] == 8123
    assert seen["collects"] is False
    memory.finish_loading()
    assert gc.isenabled() and gc.get_freeze_count() > 0


def test_the_model_uses_as_many_threads_as_the_settings_say(monkeypatch):
    asked = []

    class Model:
        def __init__(self, name, cache_dir=None, threads=None):
            asked.append((name, cache_dir, threads))

    monkeypatch.setattr("pitwall.retrieval.factory.FastEmbedEmbedder", Model)
    settings = Settings(_env_file=None, model_threads=1, embedding_model="m", model_cache_dir="c")
    assert RetrievalComponents(settings, chunks=[]).embedder and asked == [("m", "c", 1)]


def test_a_word_is_worked_out_once():
    first, again = tokenize("Overtaking tyres of B6.3.2"), tokenize("overtaking TYRES in B6.3.2")
    assert first == again == ["overtak", "tyre", "b6.3.2"]
    assert all(a is b for a, b in zip(first, again, strict=True))  # one copy in memory
