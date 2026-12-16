"""End-to-end against the real index and Gemini. Needs GEMINI_API_KEY and `make index`."""

import pytest

from pitwall.api import build_answerer
from pitwall.config import Settings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def answerer():
    settings = Settings()
    if settings.gemini_api_key is None:
        pytest.skip("GEMINI_API_KEY not set")
    return build_answerer(settings)


def test_answers_with_the_right_article(answerer):
    resp = answerer.ask("How many drivers may a team use in races during a championship?")
    assert not resp.refused, resp.answer
    assert "B1.7.1" in resp.cited_article_ids


def test_refuses_out_of_scope(answerer):
    resp = answerer.ask("Who won the 2023 Monaco Grand Prix?")
    assert resp.refused
