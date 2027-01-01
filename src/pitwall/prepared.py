"""Answers to the questions the web app suggests, written ahead of time.

    make answers      (after `make ingest index`; needs GEMINI_API_KEY)

The suggested questions are what most visitors click first. This answers each one once, with the
same search, model and quote checks as a live question, and saves the answers for the web app to
ship with. They then appear at once, also while the free API host sleeps, and cost no quota.

- `web/data/suggested.json`: the questions, for the web app and for this command
- `web/data/answers.json`: their answers, committed like the map (`pitwall.atlas`)

- `data/checked_answers.json`: the answers of the last full eval that were marked right, so that
  those questions (and others that mean the same, see `pitwall.rephrased`) cost no quota either.
  No calls: the eval made them.

An answer is kept until the model would be sent something else (a new issue of the regulations, a
new prompt, a better search), so running this again costs calls only for what changed. A new issue
that leaves the passages word for word as they were is no reason: see `pitwall.labels`. A test
checks every saved quote against the regulations, and so does the API before it serves one.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from pitwall.answer.models import AskResponse
from pitwall.answer.service import Answerer
from pitwall.answer.verify import where_quoted
from pitwall.ingest.models import Chunk
from pitwall.labels import SAME, Relabelling
from pitwall.retrieval.base import RetrievedChunk

if TYPE_CHECKING:
    from pitwall.evals.records import EvalRecord

logger = logging.getLogger("pitwall")

SUGGESTED_PATH = Path("web/data/suggested.json")
EVALS_PATH = Path("evals/runs/hybrid.jsonl")


class Suggested(BaseModel):
    slug: str  # the address of its answer: /answer/{slug}
    question: str
    note: str | None = None
    refused: bool = False  # not in the rules, on purpose


class Prepared(BaseModel):
    slug: str
    prompt_sha: str
    response: AskResponse


def load_suggested(path: Path = SUGGESTED_PATH) -> list[Suggested]:
    groups = json.loads(path.read_text())
    return [Suggested.model_validate(s) for group in groups.values() for s in group]


def load_saved(path: Path) -> list[Prepared]:
    if not path.exists():
        return []
    return [Prepared.model_validate(a) for a in json.loads(path.read_text())]


def quotes_hold(response: AskResponse, find_parts: Callable[[str], list[Chunk]]) -> bool:
    """Every quote is still in the article it is from, and that holds for the same seasons: what
    was the rule when the answer was written may have ended since."""
    return all(
        where_quoted(
            c.quote, [p for p in find_parts(c.entry_id) if p.applies_from == c.applies_from]
        )
        for c in response.citations
    )


def servable(path: Path, find_parts: Callable[[str], list[Chunk]]) -> list[AskResponse]:
    """The saved answers that are still true to the regulations as indexed now."""
    good = []
    for saved in load_saved(path):
        if quotes_hold(saved.response, find_parts):
            good.append(saved.response)
        else:
            logger.warning("prepared answer %r is out of date: run `make answers`", saved.slug)
    return good


def named(path: Path, slug: str) -> AskResponse | None:
    """A saved answer by the name that its page has on the web app: /answer/{slug}."""
    return next((a.response for a in load_saved(path) if a.slug == slug), None)


def problem(question: Suggested, response: AskResponse) -> str | None:
    """Why an answer isn't good enough to be shown to everyone, or None."""
    if response.refused != question.refused:
        return "refused" if response.refused else "answered, though the rules don't"
    if response.dropped_claims or response.dropped_quotes:
        return f"left out {response.dropped_claims + response.dropped_quotes}"
    return None


def same_words(
    question: str,
    prompt_sha: str,
    answerer: Answerer,
    passages: list[RetrievedChunk],
    labels: Relabelling,
) -> str | None:
    """What identifies the prompt now, if the model would be sent the same words as for a saved
    answer: only the number of the issue and the pages may be others."""
    now = answerer.fingerprint(question, passages)
    before = answerer.fingerprint(question, labels.as_before(passages))
    return now if prompt_sha in (now, before) else None


def prepare(
    questions: Sequence[Suggested],
    saved: Mapping[str, Prepared],
    answerer: Answerer,
    today: date,
    again: Sequence[str] = (),
    wait: Callable[[], None] = lambda: None,
    progress: Callable[[str], None] = lambda _: None,
    save: Callable[[list[Prepared]], None] = lambda _: None,
    labels: Relabelling = SAME,
) -> tuple[list[Prepared], list[str]]:
    """Answers for all questions, reusing the saved ones that are up to date, and what went
    wrong. A question that fails keeps its old answer, if it had one. `save` is called after
    each new answer, so a run cut short by a quota goes on where it stopped."""
    out, failed = [], []
    for i, q in enumerate(questions):
        old = saved.get(q.slug)
        hits = answerer.search(q.question)
        read = answerer.passages(q.question, hits)
        same = old and old.response.question == q.question and q.slug not in again
        if same and (sha := same_words(q.question, old.prompt_sha, answerer, read, labels)):
            old.prompt_sha = sha
            old.response.citations = [labels.on_its_page(c) for c in old.response.citations]
            answerer.explain(old.response, q.question, hits)  # searching again costs nothing
            out.append(old)
            continue
        wait()
        response = answerer.ask(q.question)
        if why := problem(q, response):
            failed.append(f"{q.slug}: {why}\n    {response.answer}")
            if old is not None:
                out.append(old)
            continue
        # how long it took and where it was traced say nothing to whoever reads it later
        response.latency_ms, response.trace_id, response.timings_ms = None, None, {}
        response.prepared_on = today
        response.citations = [labels.on_its_page(c) for c in response.citations]
        sha = answerer.fingerprint(q.question, read)
        out.append(Prepared(slug=q.slug, prompt_sha=sha, response=response))
        save(out + [saved[later.slug] for later in questions[i + 1 :] if later.slug in saved])
        progress(f"{q.slug} ({response.usage.model if response.usage else 'no model'})")
        progress(f"    {response.answer}")
    return out, failed


def checked(
    records: Iterable["EvalRecord"],
    saved: Mapping[str, Prepared],
    answerer: Answerer,
    today: date,
    labels: Relabelling = SAME,
) -> list[Prepared]:
    """The eval's answers that are right in every respect it checks, and that the model would be
    asked for in the same way today."""
    from pitwall.evals.publish import outcome

    out = []
    for r in records:
        if not (r.in_scope and r.judge and outcome(r) == "right") or r.dropped_claims:
            continue
        if r.second_look is not None:  # the searches for it are worded anew each time
            continue
        hits = answerer.search(r.question)
        read = answerer.passages(r.question, hits)
        old = saved.get(r.id)
        same = old and (old.response.question, old.response.answer) == (r.question, r.answer)
        # after an update, the saved answer has the identity of its prompt as it is now
        known = [r.prompt_sha, *([old.prompt_sha] if same else [])]
        shas = (same_words(r.question, k, answerer, read, labels) for k in known)
        sha = next(filter(None, shas), None)
        if not sha:
            continue
        again = {h.chunk.chunk_id: h.chunk.again_from for h in read}
        for c in r.citations:  # the eval's records can be older than this field
            c.again_from = again.get(c.chunk_id)
        response = AskResponse(
            question=r.question,
            answer=r.answer,
            refused=False,
            citations=[labels.on_its_page(c) for c in r.citations],
            cited_article_ids=r.cited_article_ids,
            dropped_quotes=r.dropped_quotes,
            retrieval_setup=r.setup,
            usage=r.usage,
            prepared_on=old.response.prepared_on if same else today,
        )
        answerer.explain(response, r.question, hits)
        out.append(Prepared(slug=r.id, prompt_sha=sha, response=response))
    return out


def write(path: Path, answers: Sequence[Prepared]) -> None:
    rows = [a.model_dump_json(exclude={"response": {"share"}}) for a in answers]
    path.write_text("[\n" + ",\n".join(rows) + "\n]\n")


def main() -> None:
    from pitwall.api import build_answerer
    from pitwall.config import get_settings
    from pitwall.evals.records import EvalRecord
    from pitwall.evals.runner import Throttle

    parser = argparse.ArgumentParser(prog="python -m pitwall.prepared")
    parser.add_argument("--again", default="", help="comma list of slugs to answer afresh")
    parser.add_argument("--evals", type=Path, default=EVALS_PATH, help="the last full eval")
    parser.add_argument("--rpm", type=float, default=12, help="max requests per minute")
    args = parser.parse_args()
    settings = get_settings()
    path = settings.prepared_answers_path
    answerer, today = build_answerer(settings), datetime.now(UTC).date()
    labels = Relabelling.load(settings.labels_path, settings.chunks_path)
    if args.evals.exists():
        records = [EvalRecord.model_validate_json(x) for x in args.evals.read_text().splitlines()]
        ready = settings.checked_answers_path
        right = checked(records, {a.slug: a for a in load_saved(ready)}, answerer, today, labels)
        write(ready, right)
        print(f"{ready}: {len(right)} of the eval's {len(records)} answers", flush=True)
    answers, failed = prepare(
        load_suggested(),
        {a.slug: a for a in load_saved(path)},
        answerer,
        today,
        again=[s for s in args.again.split(",") if s],
        wait=Throttle(args.rpm).wait,
        progress=lambda line: print(line, flush=True),
        save=lambda so_far: write(path, so_far),
        labels=labels,
    )
    write(path, answers)
    print(f"{path}: {len(answers)} answers")
    if failed:
        sys.exit("not good enough to show, so not saved:\n" + "\n".join(failed))


if __name__ == "__main__":
    main()
