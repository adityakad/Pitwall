import hashlib
import json
import re
from pathlib import Path

import pytest

from pitwall.ingest.changes import mark_changes
from pitwall.ingest.chunker import chunk_pages, strip_page_header
from pitwall.ingest.deleted import asked_about, deleted_rules
from pitwall.ingest.download import download_sources
from pitwall.ingest.models import Page
from pitwall.ingest.pdf import detect_document, read_pages
from pitwall.library import entry_id
from pitwall.prepared import load_saved, quotes_hold

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
QUESTIONS = RAW.parents[1] / "evals" / "questions.jsonl"
SOURCES = json.loads((RAW.parent / "sources.json").read_text())["documents"]

COVER = """SECTION B: SPORTING REGULATIONS
2026 Formula 1 Regulations - Section B [Sporting]
SECTION B: SPORTING REGULATIONS
Version:   Issue 09
Status:    PUBLISHED
Date:    01/10/2026
"""


def test_detect_document_from_cover():
    doc = detect_document([Page(number=1, text=COVER)], "b.pdf")
    assert doc.key == "sporting"
    assert doc.section == "B"
    assert doc.title == "2026 F1 Regulations - Section B [Sporting]"
    assert doc.issue == "Issue 09"
    assert doc.date == "01/10/2026"


def test_detect_document_rejects_other_pdfs():
    with pytest.raises(ValueError, match="does not look like"):
        detect_document([Page(number=1, text="Some unrelated PDF")], "x.pdf")


def _manifest(tmp_path: Path, payload: bytes, sha: str) -> Path:
    src = tmp_path / "remote.pdf"
    src.write_bytes(payload)
    manifest = tmp_path / "sources.json"
    doc = {"key": "k", "filename": "doc.pdf", "url": src.as_uri(), "sha256": sha}
    manifest.write_text(json.dumps({"documents": [doc]}))
    return manifest


def test_download_verifies_hash(tmp_path):
    payload = b"%PDF-1.7 fake"
    manifest = _manifest(tmp_path, payload, hashlib.sha256(payload).hexdigest())
    [path] = download_sources(manifest, tmp_path / "raw")
    assert path.read_bytes() == payload


def test_download_rejects_hash_mismatch(tmp_path):
    manifest = _manifest(tmp_path, b"tampered", "0" * 64)
    with pytest.raises(RuntimeError, match="sha256 mismatch"):
        download_sources(manifest, tmp_path / "raw")
    assert not (tmp_path / "raw" / "doc.pdf").exists()


# --- against the real PDFs (run `make download` first; skipped otherwise) ----------

PDFS = {d["key"]: RAW / d["filename"] for d in SOURCES}
needs_pdfs = pytest.mark.skipif(
    not all(p.exists() for p in PDFS.values()), reason="regulation PDFs not downloaded"
)


@pytest.fixture(scope="module")
def parsed():
    out = {}
    for key, path in PDFS.items():
        pages = read_pages(path)
        out[key] = (pages, chunk_pages(pages, detect_document(pages, path.name)))
    return out


@needs_pdfs
@pytest.mark.parametrize("key", ["sporting", "technical"])
def test_every_contents_entry_is_chunked(parsed, key):
    pages, chunks = parsed[key]
    toc = {
        m[1]
        for p in pages[:8]
        for line in strip_page_header(p.text)
        if (m := re.match(r"^([A-F]\d+\.\d+) .* \d+$", line))
    }
    assert len(toc) > 50
    current = [c for c in chunks if c.applies_from is None]
    covered = {".".join(c.article_id.split(".")[:2]) for c in current}
    covered |= {h.split()[0] for c in current for h in c.heading_path}
    assert toc - covered == set()


@needs_pdfs
@pytest.mark.parametrize("key", ["sporting", "technical"])
def test_chunk_ids_unique_and_texts_bounded(parsed, key):
    _, chunks = parsed[key]
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(0 < len(c.text) <= 2000 for c in chunks)


@needs_pdfs
@pytest.mark.parametrize("key", ["sporting", "technical"])
def test_no_page_furniture_in_the_rules(parsed, key):
    furniture = re.compile(
        r"©|Formula 1 Regulations - Section|Fédération Internationale de l.Automobile\s*$"
        r"|^Issue \d+$|^[BC]\d{1,3}$|^Changes for \d{4}$",
        re.MULTILINE,
    )
    _, chunks = parsed[key]
    assert [c.chunk_id for c in chunks if furniture.search(c.text)] == []


@needs_pdfs
def test_struck_out_rules_are_gone(parsed):
    """The PDFs show deleted text with a line through it. It must never be quoted as a rule."""
    chunks = parsed["sporting"][1]
    assert not any("Rain Hazard" in c.text or c.title == "Rain Hazard" for c in chunks)
    assert not any("~" in c.chunk_id for c in chunks if c.article_id.startswith("B1.5"))


@needs_pdfs
def test_the_one_whole_rule_crossed_out_is_known(parsed):
    """Most crossed-out text is a word or a clause. Two articles are cut for 2027 and 2028 only."""
    found = []
    for key, path in PDFS.items():
        pages, chunks = parsed[key]
        found += deleted_rules(pages, detect_document(pages, path.name), chunks)
    assert [(r.article_id, r.title, r.page) for r in found] == [("B1.5.11", "Rain Hazard", 8)]
    assert found[0].text.startswith("If the Official Weather Service predicts that")
    assert found[0].text.endswith("a “Rain Hazard” may be declared.")
    assert found[0].number_now == "Normal & Low Grip Condition(s)"
    questions = [json.loads(line) for line in QUESTIONS.read_text().splitlines()]
    named = [q["id"] for q in questions if asked_about(q["question"], found)]
    assert named == ["e029"]  # and no other question in the evals


@needs_pdfs
def test_tables_keep_row_and_column_names(parsed):
    sporting = {c.chunk_id: c for c in parsed["sporting"][1]}
    tyres = sporting["sporting:B6.2.4"].text.split("\n")
    heading = tyres.index(next(line for line in tyres if line.startswith("|")))
    assert "Alternative Format Competition" in tyres[heading]
    assert "| Intermediate Tyres | 5 | 6 | 5 |" in tyres
    technical = "\n".join(c.text for c in parsed["technical"][1])
    assert "| RON | | 95.0(1) | 102.0(1) |" in re.sub(r"\|\s+\|", "| |", technical)


@needs_pdfs
def test_approved_changes_are_the_real_differences(parsed):
    changes = {c.article_id: c.changes for c in mark_changes(parsed["sporting"][1]) if c.changes}
    articles = {a for a in changes if a.startswith("B") and not a.startswith("Appendix")}
    assert articles == {
        *("B2.5.2", "B2.5.3", "B5.2.2", "B5.14.2", "B8.2.2", "B8.2.3"),
        *("B8.3.1", "B8.3.2", "B9.5.3", "B11.2.7", "B11.3.5"),
    }
    distance = changes["B2.5.2"]
    assert [(c.year, c.until, c.kind) for c in distance] == [
        (2027, 2027, "amended"),
        (2028, None, "restored"),
    ]
    assert "305km" in distance[0].summary and "290km" in distance[0].summary
    assert not any(c.changes for c in parsed["technical"][1])  # none approved in Section C


@needs_pdfs
def test_known_articles(parsed):
    sporting = {c.chunk_id: c for c in parsed["sporting"][1]}
    technical = {c.chunk_id: c for c in parsed["technical"][1]}
    b174 = sporting["sporting:B1.7.4"]
    assert (b174.page_start, b174.title) == (12, "Changes Of Driver")
    assert "additional drivers during FP1 and FP2" in b174.text
    assert sporting["sporting:B2.5.2@2027"].applies_from == 2027
    wheelbase = technical["technical:C2.3.3"]
    assert "3400mm" in wheelbase.text
    assert wheelbase.page_start == 11


@needs_pdfs
def test_prepared_answers_quote_the_current_issue(parsed):
    """Fails when the PDFs moved on and `make answers` wasn't run."""
    parts: dict[str, list] = {}
    for _, chunks in parsed.values():
        for chunk in chunks:
            parts.setdefault(entry_id(chunk), []).append(chunk)
    for saved in load_saved(RAW.parents[1] / "web/data/answers.json"):
        assert quotes_hold(saved.response, lambda eid: parts.get(eid, [])), saved.slug
