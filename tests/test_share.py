"""Links that carry an answer: they survive the trip, and can't be made up."""

import json
import zlib
from base64 import urlsafe_b64encode
from datetime import date

import pytest

from fakes import CORPUS, make_chunk
from pitwall.answer.models import AskResponse, Citation
from pitwall.ingest.models import DeletedRule
from pitwall.share import MAX_TOKEN_CHARS, make_token, read_token

SECRET = "a long random secret"
DAY = date(2026, 12, 22)
QUOTE = "each Competitor may use a maximum of four (4) drivers in Races"
CHUNKS = {c.chunk_id: c for c in CORPUS}


def parts_from(chunks):
    """An article's chunks by its id, as the library gives them."""
    return lambda eid: [c for c in chunks.values() if c.chunk_id.split("#")[0] == eid]


PARTS = parts_from(CHUNKS)


def answer(quote=QUOTE, chunk_id="sporting:B1.7.1", **kw) -> AskResponse:
    chunk = CHUNKS[chunk_id]
    citation = Citation(
        article_id=chunk.article_id,
        chunk_id=chunk_id,
        document=chunk.document,
        document_title=chunk.document_title,
        title=chunk.title,
        page=chunk.page_start,
        applies_from=chunk.applies_from,
        quote=quote,
    )
    fields = {
        "question": "How many drivers?",
        "answer": "Four “drivers” at most (Art. B1.7.1).",
        "refused": False,
        "citations": [citation],
        "retrieval_setup": "hybrid",
    }
    return AskResponse(**(fields | kw))


def test_link_carries_the_whole_answer():
    response = answer()
    shared = read_token(make_token(response, SECRET, DAY), SECRET, PARTS)
    assert (shared.question, shared.answer) == (response.question, response.answer)
    assert shared.citations == response.citations
    assert (shared.answered_on, shared.refused, shared.outdated) == (DAY, False, False)


def test_follow_up_is_shared_as_the_question_it_stood_for():
    response = answer(question="And in 2027?", standalone_question="How many drivers in 2027?")
    shared = read_token(make_token(response, SECRET), SECRET, PARTS)
    assert shared.question == "How many drivers in 2027?"


def test_refusal_keeps_its_reason():
    response = answer(refused=True, refusal_reason="not_supported", citations=[])
    shared = read_token(make_token(response, SECRET), SECRET, PARTS)
    assert (shared.refused, shared.refusal_reason) == (True, "not_supported")
    assert shared.deleted is None


def test_link_shows_the_deleted_rule_the_question_named():
    rule = DeletedRule(
        article_id="B1.5.11",
        title="Rain Hazard",
        text="A “Rain Hazard” may be declared.",
        document="sporting",
        issue="Issue 09",
        page=8,
    )
    response = answer(refused=True, refusal_reason="deleted_rule", citations=[], deleted=rule)
    shared = read_token(make_token(response, SECRET), SECRET, PARTS)
    assert (shared.refusal_reason, shared.deleted) == ("deleted_rule", rule)


def test_token_is_safe_in_a_url():
    token = make_token(answer(), SECRET)
    assert token.replace("-", "").replace("_", "").replace(".", "").isalnum()


def forge(**changes) -> str:
    content = {"q": "Q", "a": "Ferrari may use ten engines.", "d": "2026-12-22", "c": []} | changes
    body = urlsafe_b64encode(zlib.compress(json.dumps(content).encode(), wbits=-15)).rstrip(b"=")
    return body.decode()


@pytest.mark.parametrize(
    "tamper",
    [
        lambda token: forge() + "." + token.split(".")[1],  # another answer's signature
        lambda token: forge() + ".",
        lambda token: forge(),
        lambda token: "x" + token,
        lambda token: token[:-1],
        lambda token: "é" + token,
        lambda token: "a" * (MAX_TOKEN_CHARS + 1),
        lambda token: "",
    ],
)
def test_a_link_pitwall_did_not_sign_is_refused(tamper):
    assert read_token(tamper(make_token(answer(), SECRET)), SECRET, PARTS) is None


def test_another_secret_does_not_open_it():
    assert read_token(make_token(answer(), SECRET), "other", PARTS) is None


def test_nothing_is_unpacked_before_the_signature_is_checked(monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("unpacked an unsigned link")

    token = forge(a="x" * 5_000_000) + ".AAAA"  # small link, big content
    monkeypatch.setattr("pitwall.share.zlib.decompress", explode)
    assert read_token(token, SECRET, PARTS) is None


def test_says_so_when_the_rules_have_changed_since():
    token = make_token(answer(), SECRET)
    amended = make_chunk("B1.7.1", "Each Competitor may use five (5) drivers.", "Changes Of Driver")
    shared = read_token(token, SECRET, parts_from({"sporting:B1.7.1": amended}))
    assert shared.outdated and shared.citations[0].quote == QUOTE
    gone = read_token(token, SECRET, parts_from({}))
    assert gone.outdated
    assert (gone.citations[0].article_id, gone.citations[0].document) == ("B1.7.1", "sporting")


def test_link_outlives_a_new_way_of_splitting_the_article():
    token = make_token(answer(), SECRET)
    parts = [make_chunk("B1.7.1", "Drivers.", part=1), make_chunk("B1.7.1", QUOTE, part=2)]
    shared = read_token(token, SECRET, lambda eid: parts)
    assert not shared.outdated


def test_a_quote_may_run_from_one_part_of_a_long_article_into_the_next():
    first, second = "each Competitor may use a", "maximum of four (4) drivers in Races"
    assert f"{first} {second}" == QUOTE
    parts = [make_chunk("B1.7.1", first, part=1), make_chunk("B1.7.1", second, part=2)]
    shared = read_token(make_token(answer(), SECRET), SECRET, lambda eid: parts)
    assert not shared.outdated
    assert read_token(make_token(answer(), SECRET), SECRET, lambda eid: parts[:1]).outdated


def test_quoted_table_row_keeps_its_column_names():
    row = "| Soft | 8 | 6 |"
    table = make_chunk("B6.2.4", f"| Tyre | Standard | Sprint |\n|---|---|---|\n{row}")
    CHUNKS_WITH_TABLE = CHUNKS | {table.chunk_id: table}
    response = answer()
    response.citations[0].chunk_id, response.citations[0].quote = table.chunk_id, row
    shared = read_token(make_token(response, SECRET), SECRET, parts_from(CHUNKS_WITH_TABLE))
    assert shared.citations[0].table_heading == ["Tyre", "Standard", "Sprint"]
    assert not shared.outdated


def test_an_answer_too_long_for_a_link_has_none():
    import random

    noise = "".join(chr(random.Random(1).randrange(0x4E00, 0x9000)) for _ in range(6000))
    long = "".join(chr(0x4E00 + (i * 7919) % 20000) for i in range(6000))
    assert make_token(answer(answer=long + noise), SECRET) is None
