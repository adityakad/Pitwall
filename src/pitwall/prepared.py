"""Answers to the questions the web app suggests, written ahead of time.

    make answers      (after `make ingest index`; needs GEMINI_API_KEY)

The suggested questions are what most visitors click first. This answers each one once, with the
same search, model and quote checks as a live question, and saves the answers for the web app to
ship with. They then appear at once, also while the free API host sleeps, and cost no quota.

- `web/data/suggested.json`: the questions, for the web app and for this command
- `web/data/answers.json`: their answers, committed like the map (`pitwall.atlas`)

An answer is kept until the model would be sent something else (a new issue of the regulations, a
new prompt, a better search), so running this again costs calls only for what changed. A test
checks every saved quote against the regulations, and so does the API before it serves one.
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from pydantic import BaseModel

from pitwall.answer.models import AskResponse
from pitwall.answer.prompt import prompt_sha
from pitwall.answer.service import Answerer
from pitwall.answer.verify import quote_in_text, table_row
from pitwall.ingest.models import Chunk

logger = logging.getLogger("pitwall")

SUGGESTED_PATH = Path("web/data/suggested.json")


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
    """Every quote is still in the article it is from."""
    return all(
        any(
            quote_in_text(c.quote, part.text) or table_row(c.quote, part.text)
            for part in find_parts(c.entry_id)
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


def prepare(
    questions: Sequence[Suggested],
    saved: Mapping[str, Prepared],
    answerer: Answerer,
    today: date,
    again: Sequence[str] = (),
    wait: Callable[[], None] = lambda: None,
    progress: Callable[[str], None] = lambda _: None,
    save: Callable[[list[Prepared]], None] = lambda _: None,
) -> tuple[list[Prepared], list[str]]:
    """Answers for all questions, reusing the saved ones that are up to date, and what went
    wrong. A question that fails keeps its old answer, if it had one. `save` is called after
    each new answer, so a run cut short by a quota goes on where it stopped."""
    out, failed = [], []
    for i, q in enumerate(questions):
        old = saved.get(q.slug)
        hits = answerer.retriever.search(q.question, k=answerer.k)
        sha = prompt_sha(q.question, answerer.passages(hits))
        same = old is not None and old.response.question == q.question and old.prompt_sha == sha
        if same and q.slug not in again:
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
        out.append(Prepared(slug=q.slug, prompt_sha=sha, response=response))
        save(out + [saved[later.slug] for later in questions[i + 1 :] if later.slug in saved])
        progress(f"{q.slug} ({response.usage.model if response.usage else 'no model'})")
        progress(f"    {response.answer}")
    return out, failed


def write(path: Path, answers: Sequence[Prepared]) -> None:
    rows = [a.model_dump_json(exclude={"response": {"share"}}) for a in answers]
    path.write_text("[\n" + ",\n".join(rows) + "\n]\n")


def main() -> None:
    from pitwall.api import build_answerer
    from pitwall.config import get_settings
    from pitwall.evals.runner import Throttle

    parser = argparse.ArgumentParser(prog="python -m pitwall.prepared")
    parser.add_argument("--again", default="", help="comma list of slugs to answer afresh")
    parser.add_argument("--rpm", type=float, default=12, help="max requests per minute")
    args = parser.parse_args()
    settings = get_settings()
    path = settings.prepared_answers_path
    answers, failed = prepare(
        load_suggested(),
        {a.slug: a for a in load_saved(path)},
        build_answerer(settings),
        datetime.now(UTC).date(),
        again=[s for s in args.again.split(",") if s],
        wait=Throttle(args.rpm).wait,
        progress=lambda line: print(line, flush=True),
        save=lambda so_far: write(path, so_far),
    )
    write(path, answers)
    print(f"{path}: {len(answers)} answers")
    if failed:
        sys.exit("not good enough to show, so not saved:\n" + "\n".join(failed))


if __name__ == "__main__":
    main()
