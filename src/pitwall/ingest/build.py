"""The pinned PDFs -> the rules as PitWall uses them: chunks.jsonl, editions.json, deleted.json."""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

from pitwall.ingest.changes import family_of
from pitwall.ingest.chunker import chunk_pages
from pitwall.ingest.deleted import deleted_rules, from_before, not_seen_before, save_deleted
from pitwall.ingest.editions import Edition, combine, save_editions
from pitwall.ingest.models import Chunk, DeletedRule, DocumentInfo
from pitwall.ingest.pdf import detect_document, read_pages

MAX_CHARS = 2000


class Rulebook(NamedTuple):
    """One PDF, as it is printed: not yet compared with another season's."""

    doc: DocumentInfo
    pages: int
    chunks: list[Chunk]
    deleted: list[DeletedRule]


class Rules(NamedTuple):
    """All the rulebooks together, for the season whose rules are in force."""

    chunks: list[Chunk]
    editions: list[Edition]
    deleted: list[DeletedRule]


def read_rulebooks(
    pdfs: Sequence[Path], urls: Mapping[str, str], max_chars: int = MAX_CHARS
) -> list[Rulebook]:
    """`urls`: file name -> where the FIA has it."""
    with ProcessPoolExecutor() as pool:
        read = list(pool.map(read_pages, pdfs))
    out = []
    for pdf, pages in zip(pdfs, read, strict=True):
        doc = detect_document(pages, pdf.name)
        chunks = chunk_pages(pages, doc, max_chars=max_chars)
        struck = deleted_rules(pages, doc, chunks, urls.get(pdf.name))
        out.append(Rulebook(doc, len(pages), chunks, struck))
    return out


def put_together(rulebooks: Iterable[Rulebook], season: int | None = None) -> Rules:
    """`season`: the one whose rules are in force. The first, if it isn't given."""
    documents: dict[str, list[Rulebook]] = defaultdict(list)
    for book in rulebooks:
        documents[book.doc.key].append(book)
    out = Rules([], [], [])
    for books in documents.values():
        books.sort(key=lambda b: b.doc.season)
        # combining writes on them, and they may be needed again as they are printed
        own = [[c.model_copy(deep=True) for c in b.chunks] for b in books]
        chunks, later = combine(own, season)
        for book in books:
            if book.doc.season == (season or books[0].doc.season):
                out.deleted.extend(not_seen_before(book.deleted, chunks))
            elif season and book.doc.season < season:
                out.deleted.extend(from_before(book.deleted, chunks, book.doc.season))
        out.chunks.extend(chunks)
        out.editions.extend(later)
    return out


def save(rules: Rules, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        fh.writelines(chunk.model_dump_json() + "\n" for chunk in rules.chunks)
    save_deleted(out.with_name("deleted.json"), rules.deleted)
    save_editions(out.with_name("editions.json"), rules.editions)


def pinned_files(manifest: Mapping, raw_dir: Path) -> list[Path]:
    """Those of data/sources.json and no others: an older issue may still be in the folder."""
    pdfs = sorted(raw_dir / d["filename"] for d in manifest["documents"])
    if missing := [p.name for p in pdfs if not p.exists()]:
        raise SystemExit(f"Not in {raw_dir}: {', '.join(missing)}. Run `make download` first.")
    return pdfs


def build(
    raw_dir: Path, out: Path, max_chars: int, sources: Path, season: int | None = None
) -> None:
    """`season`: set in data/sources.json, unless it is given."""
    manifest = json.loads(sources.read_text())
    urls = {d["filename"]: d["url"] for d in manifest["documents"]}
    books = read_rulebooks(pinned_files(manifest, raw_dir), urls, max_chars)
    for book in books:
        print(f"{book.doc.title} {book.doc.issue}: {book.pages} pages -> {len(book.chunks)} chunks")
    rules = put_together(books, season or manifest.get("season"))
    save(rules, out)
    for key in dict.fromkeys(c.document for c in rules.chunks):
        chunks = [c for c in rules.chunks if c.document == key]
        print(f"{key}: {len(chunks)} chunks;", "; ".join(_changes(chunks)) or "no changes")
    print(f"wrote {len(rules.chunks)} chunks to {out}")
    crossed_out = ", ".join(f"{r.article_id} {r.title}" for r in rules.deleted)
    print("rules crossed out:", crossed_out or "none")


def _changes(chunks: list[Chunk]) -> list[str]:
    """What the build found for each later season: "2027: 159 amended, 29 new"."""
    found = {(ch.year, ch.kind, ch.entry_id, family_of(c)) for c in chunks for ch in c.changes}
    kinds = Counter((year, kind) for year, kind, _, _ in found)
    return [
        f"{year}: "
        + ", ".join(f"{n} {kind}" for (y, kind), n in sorted(kinds.items()) if y == year)
        for year in sorted({y for y, _ in kinds})
    ]
