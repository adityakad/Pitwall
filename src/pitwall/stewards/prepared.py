"""Verdicts on the web app's example incidents, judged ahead of time.

    make verdicts      (after `make ingest index`; needs GEMINI_API_KEY)

- `web/data/incidents.json`: the examples, for the web app and for this command
- `web/data/verdicts.json`: their verdicts, committed

They are shown at once, also while the free API host sleeps, and cost no quota. As with the
suggested questions (`pitwall.prepared`), a verdict is kept until the model would be sent something
else, and a test checks every quote against the regulations.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import BaseModel

from pitwall.answer.verify import where_quoted
from pitwall.ingest.models import Chunk
from pitwall.labels import SAME, Relabelling
from pitwall.stewards.models import Outcome, Verdict
from pitwall.stewards.service import Stewards

logger = logging.getLogger("pitwall")

EXAMPLES_PATH = Path("web/data/incidents.json")


class Example(BaseModel):
    slug: str  # the address of its verdict: /was-that-legal/{slug}
    label: str
    incident: str
    outcome: Outcome  # what it has to be, to be shown
    article: str | None = None  # the rule that has to be quoted for it


class PreparedVerdict(BaseModel):
    slug: str
    prompt_sha: str
    verdict: Verdict


def load_examples(path: Path = EXAMPLES_PATH) -> list[Example]:
    return [Example.model_validate(e) for e in json.loads(path.read_text())]


def load_saved(path: Path) -> list[PreparedVerdict]:
    if not path.exists():
        return []
    return [PreparedVerdict.model_validate(v) for v in json.loads(path.read_text())]


def as_expected(verdict: Verdict, example: Example) -> bool:
    """The right outcome for another reason would be a bad example."""
    quoted = {c.article_id for c in verdict.rules}
    return verdict.outcome == example.outcome and (
        example.article is None or example.article in quoted
    )


def quotes_hold(verdict: Verdict, find_parts: Callable[[str], list[Chunk]]) -> bool:
    quotes = [
        *verdict.rules,
        *(p.citation for p in verdict.penalties),
        *(g.citation for g in verdict.general),
        *filter(None, [verdict.discretion]),
    ]
    return all(
        where_quoted(
            c.quote, [p for p in find_parts(c.entry_id) if p.applies_from == c.applies_from]
        )
        for c in quotes
    )


def put_on_its_pages(verdict: Verdict, labels: Relabelling) -> None:
    """Where each of its quotes is printed."""
    verdict.rules = [labels.on_its_page(c) for c in verdict.rules]
    if verdict.discretion:
        verdict.discretion = labels.on_its_page(verdict.discretion)
    for shown in (*verdict.penalties, *verdict.general):
        shown.citation = labels.on_its_page(shown.citation)


def servable(path: Path, find_parts: Callable[[str], list[Chunk]]) -> list[Verdict]:
    """The saved verdicts that are still true to the regulations as indexed now."""
    good = []
    for saved in load_saved(path):
        if quotes_hold(saved.verdict, find_parts):
            good.append(saved.verdict)
        else:
            logger.warning("prepared verdict %r is out of date: run `make verdicts`", saved.slug)
    return good


def prepare(
    examples: Sequence[Example],
    saved: Mapping[str, PreparedVerdict],
    stewards: Stewards,
    today: date,
    again: Sequence[str] = (),
    wait: Callable[[], None] = lambda: None,
    progress: Callable[[str], None] = lambda _: None,
    labels: Relabelling = SAME,
) -> tuple[list[PreparedVerdict], list[str]]:
    """A verdict for each example, reusing those that are up to date, and what went wrong. One
    that comes out differently than it should isn't saved."""
    out, failed = [], []
    for example in examples:
        old = saved.get(example.slug)
        passages = stewards.passages(example.incident, stewards.search(example.incident))
        sha = stewards.fingerprint(example.incident, passages)
        before = stewards.fingerprint(example.incident, labels.as_before(passages))
        same = old and old.verdict.incident == example.incident
        if same and old.prompt_sha in (sha, before) and example.slug not in again:
            old.prompt_sha = sha
            put_on_its_pages(old.verdict, labels)
            out.append(old)
            continue
        wait()
        verdict = stewards.judge(example.incident)
        progress(f"{example.slug}: {verdict.outcome}\n    {verdict.reason}")
        if not as_expected(verdict, example) or verdict.dropped_quotes:
            rules = [c.article_id for c in verdict.rules]
            failed.append(
                f"{example.slug}: {verdict.outcome} by {rules}, left out {verdict.dropped_quotes}"
            )
            out += [old] if old else []
            continue
        # how long it took and where it was traced say nothing to whoever reads it later
        verdict.latency_ms, verdict.trace_id, verdict.timings_ms = None, None, {}
        verdict.prepared_on = today
        put_on_its_pages(verdict, labels)
        out.append(PreparedVerdict(slug=example.slug, prompt_sha=sha, verdict=verdict))
    return out, failed


def write(path: Path, verdicts: Sequence[PreparedVerdict]) -> None:
    rows = [v.model_dump_json(exclude={"verdict": {"share"}}) for v in verdicts]
    path.write_text("[\n" + ",\n".join(rows) + "\n]\n")


def main() -> None:
    from pitwall.api import build_answerer, build_stewards
    from pitwall.config import get_settings
    from pitwall.evals.runner import Throttle

    parser = argparse.ArgumentParser(prog="python -m pitwall.stewards.prepared")
    parser.add_argument("--again", default="", help="comma list of slugs to judge afresh")
    parser.add_argument("--rpm", type=float, default=12, help="max requests per minute")
    args = parser.parse_args()
    settings = get_settings()
    path = settings.prepared_verdicts_path
    verdicts, failed = prepare(
        load_examples(),
        {v.slug: v for v in load_saved(path)},
        build_stewards(settings, build_answerer(settings)),
        datetime.now(UTC).date(),
        again=[s for s in args.again.split(",") if s],
        wait=Throttle(args.rpm).wait,
        progress=lambda line: print(line, flush=True),
        labels=Relabelling.load(settings.labels_path, settings.chunks_path),
    )
    write(path, verdicts)
    print(f"{path}: {len(verdicts)} verdicts")
    if failed:
        sys.exit("not good enough to show, so not saved:\n" + "\n".join(failed))


if __name__ == "__main__":
    main()
