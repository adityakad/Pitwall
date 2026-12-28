"""CLI: `python -m pitwall.ingest download|build|check`."""

import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

from pitwall.config import get_settings
from pitwall.ingest.changes import family_of
from pitwall.ingest.chunker import chunk_pages
from pitwall.ingest.deleted import deleted_rules, from_before, not_seen_before, save_deleted
from pitwall.ingest.download import download_sources
from pitwall.ingest.editions import combine, save_editions
from pitwall.ingest.models import Chunk, DeletedRule
from pitwall.ingest.pdf import detect_document, read_pages
from pitwall.ingest.updates import check


def build(
    raw_dir: Path, out: Path, max_chars: int, sources: Path, season: int | None = None
) -> None:
    """`season`: the one whose rules are in force. Set in data/sources.json, unless it is given."""
    pdfs = sorted(raw_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDFs in {raw_dir}. Run `make download` first.")
    out.parent.mkdir(parents=True, exist_ok=True)
    pinned = json.loads(sources.read_text())
    season = season or pinned.get("season")
    urls = {d["filename"]: d["url"] for d in pinned["documents"]}

    with ProcessPoolExecutor() as pool:
        read = list(pool.map(read_pages, pdfs))
    rulebooks: dict[str, list[_Rulebook]] = defaultdict(list)
    for pdf, pages in zip(pdfs, read, strict=True):
        doc = detect_document(pages, pdf.name)
        chunks = chunk_pages(pages, doc, max_chars=max_chars)
        print(f"{doc.title} {doc.issue}: {len(pages)} pages -> {len(chunks)} chunks")
        struck = deleted_rules(pages, doc, chunks, urls.get(pdf.name))
        rulebooks[doc.key].append(_Rulebook(doc.season, chunks, struck))

    total, deleted, editions = 0, [], []
    with out.open("w") as fh:
        for key, seasons in rulebooks.items():
            seasons.sort(key=lambda r: r.season)
            chunks, later = combine([r.chunks for r in seasons], season)
            editions += later
            for book in seasons:
                if book.season == (season or seasons[0].season):
                    deleted += not_seen_before(book.deleted, chunks)
                elif season and book.season < season:
                    deleted += from_before(book.deleted, chunks, book.season)
            for chunk in chunks:
                fh.write(chunk.model_dump_json() + "\n")
            total += len(chunks)
            print(f"{key}: {len(chunks)} chunks;", "; ".join(_changes(chunks)) or "no changes")
    save_deleted(out.with_name("deleted.json"), deleted)
    save_editions(out.with_name("editions.json"), editions)
    print(f"wrote {total} chunks to {out}")
    print("rules crossed out:", ", ".join(f"{r.article_id} {r.title}" for r in deleted) or "none")


class _Rulebook(NamedTuple):
    season: int
    chunks: list[Chunk]
    deleted: list[DeletedRule]


def _changes(chunks: list[Chunk]) -> list[str]:
    """What the build found for each later season: "2027: 159 amended, 29 new"."""
    found = {(ch.year, ch.kind, ch.entry_id, family_of(c)) for c in chunks for ch in c.changes}
    kinds = Counter((year, kind) for year, kind, _, _ in found)
    return [
        f"{year}: "
        + ", ".join(f"{n} {kind}" for (y, kind), n in sorted(kinds.items()) if y == year)
        for year in sorted({y for y, _ in kinds})
    ]


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m pitwall.ingest")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download", help="fetch pinned PDFs from data/sources.json")
    b = sub.add_parser("build", help="parse PDFs in data/raw into chunks.jsonl")
    b.add_argument("--max-chars", type=int, default=2000)
    b.add_argument("--season", type=int, help="show the rules as of this season")
    b.add_argument("--out", type=Path, default=settings.processed_dir / "chunks.jsonl")
    sub.add_parser("check", help="print what the FIA has published since data/sources.json")
    args = parser.parse_args()

    if args.command == "download":
        download_sources(settings.data_dir / "sources.json", settings.raw_dir)
    elif args.command == "check":
        if found := check(settings.sources_path):
            print(found)
    else:
        build(settings.raw_dir, args.out, args.max_chars, settings.sources_path, args.season)


if __name__ == "__main__":
    main()
