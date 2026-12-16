import hashlib
import json
import re
from pathlib import Path

import pytest

from pitwall.ingest.chunker import chunk_pages, strip_page_header
from pitwall.ingest.download import download_sources
from pitwall.ingest.models import Page
from pitwall.ingest.pdf import detect_document, read_pages

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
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
