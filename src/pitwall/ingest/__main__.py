"""CLI: `python -m pitwall.ingest download|build`. For a newer issue, see `pitwall.update`."""

import argparse
from pathlib import Path

from pitwall.config import get_settings
from pitwall.ingest.build import MAX_CHARS, build
from pitwall.ingest.download import download_sources


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(prog="python -m pitwall.ingest")
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("download", help="fetch pinned PDFs into data/raw")
    d.add_argument("--manifest", type=Path, default=settings.sources_path)
    b = sub.add_parser("build", help="parse the pinned PDFs in data/raw into chunks.jsonl")
    b.add_argument("--max-chars", type=int, default=MAX_CHARS)
    b.add_argument("--season", type=int, help="show the rules as of this season")
    b.add_argument("--out", type=Path, default=settings.processed_dir / "chunks.jsonl")
    args = parser.parse_args()

    if args.command == "download":
        download_sources(args.manifest, settings.raw_dir)
    else:
        build(settings.raw_dir, args.out, args.max_chars, settings.sources_path, args.season)


if __name__ == "__main__":
    main()
