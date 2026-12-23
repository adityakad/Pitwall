"""CLI: `python -m pitwall.ingest download|build`."""

import argparse
import json
from collections import Counter
from pathlib import Path

from pitwall.config import get_settings
from pitwall.ingest.changes import mark_changes
from pitwall.ingest.chunker import chunk_pages
from pitwall.ingest.deleted import deleted_rules, save_deleted
from pitwall.ingest.download import download_sources
from pitwall.ingest.pdf import detect_document, read_pages


def build(raw_dir: Path, out: Path, max_chars: int, sources: Path) -> None:
    pdfs = sorted(raw_dir.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"No PDFs in {raw_dir}. Run `make download` first.")
    out.parent.mkdir(parents=True, exist_ok=True)
    urls = {d["filename"]: d["url"] for d in json.loads(sources.read_text())["documents"]}
    total, deleted = 0, []
    with out.open("w") as fh:
        for pdf in pdfs:
            pages = read_pages(pdf)
            doc = detect_document(pages, pdf.name)
            chunks = mark_changes(chunk_pages(pages, doc, max_chars=max_chars))
            for chunk in chunks:
                fh.write(chunk.model_dump_json() + "\n")
            kinds = Counter(
                "future"
                if c.applies_from
                else "appendix"
                if c.article_id.startswith("Appendix")
                else "article"
                for c in chunks
            )
            print(
                f"{doc.title} {doc.issue}: {len(pages)} pages -> {len(chunks)} chunks", dict(kinds)
            )
            total += len(chunks)
            deleted += deleted_rules(pages, doc, chunks, urls.get(pdf.name))
    save_deleted(out.with_name("deleted.json"), deleted)
    print(f"wrote {total} chunks to {out}")
    print("rules crossed out:", ", ".join(f"{r.article_id} {r.title}" for r in deleted) or "none")


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m pitwall.ingest")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download", help="fetch pinned PDFs from data/sources.json")
    b = sub.add_parser("build", help="parse PDFs in data/raw into chunks.jsonl")
    b.add_argument("--max-chars", type=int, default=2000)
    b.add_argument("--out", type=Path, default=settings.processed_dir / "chunks.jsonl")
    args = parser.parse_args()

    if args.command == "download":
        download_sources(settings.data_dir / "sources.json", settings.raw_dir)
    else:
        build(settings.raw_dir, args.out, args.max_chars, settings.sources_path)


if __name__ == "__main__":
    main()
