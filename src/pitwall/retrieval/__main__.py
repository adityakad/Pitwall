"""CLI: `python -m pitwall.retrieval index` and `python -m pitwall.retrieval search "question"`."""

import argparse
import time

from pitwall.config import get_settings
from pitwall.retrieval.factory import SETUPS, RetrievalComponents


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m pitwall.retrieval")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="embed chunks.jsonl into Qdrant (recreates the collection)")
    s = sub.add_parser("search", help="compare setups on one question")
    s.add_argument("query")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--setup", choices=[*SETUPS, "all"], default="all")
    args = parser.parse_args()

    components = RetrievalComponents(get_settings())
    if args.command == "index":
        start = time.perf_counter()
        n = components.index.build(components.searchable, components.embedder)
        took = time.perf_counter() - start
        print(
            f"indexed {n} chunks into '{components.index.collection}' with "
            f"{components.embedder.name} in {took:.1f}s"
        )
        return

    for setup in SETUPS if args.setup == "all" else [args.setup]:
        retriever = components.build(setup)
        start = time.perf_counter()
        hits = retriever.search(args.query, k=args.k)
        ms = (time.perf_counter() - start) * 1000
        print(f"\n[{setup}] {ms:.0f} ms")
        for rank, hit in enumerate(hits, start=1):
            c = hit.chunk
            when = f" (from {c.applies_from})" if c.applies_from else ""
            print(f"  {rank}. {c.article_id:<14} {hit.score:8.3f}  {(c.title or '')[:50]}{when}")


if __name__ == "__main__":
    main()
