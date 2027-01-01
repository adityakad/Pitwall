"""The rulebook log: every issue of the regulations that the FIA lists, and what it changed.

    make log                     adds the issues that aren't in it yet
    make log AGAIN=2026-sporting works the latest issue of that rulebook out once more

The FIA keeps the earlier issues on its page, back to October 2024. Each one is compared with the
one before it, article by article (`pitwall.ingest.review`), and the first rulebook of a new season
with the one it was written from. The web app shows the result without asking the API:
`web/data/log.json` has a line for each issue, `web/data/log/` a file with its changes, and
`web/data/history.json` says for each rule of today in which issues it changed.

.github/workflows/rulebooks.yml adds a new issue in the same pull request that puts it in use.
After a change to how the PDFs are read or compared, delete log.json: then all are worked out anew.
"""

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from pitwall.config import get_settings
from pitwall.excerpts import Words
from pitwall.ingest.build import Rulebook, read_rulebooks
from pitwall.ingest.download import fetch
from pitwall.ingest.review import Difference, compare
from pitwall.ingest.sections import SECTIONS
from pitwall.ingest.updates import LISTING, Issue, published
from pitwall.library import entry_id

LOG = Path("web/data/log.json")
PAGES = Path("web/data/log")
HISTORY = Path("web/data/history.json")
MOST = 900  # characters shown of one rule's changes; the FIA's document has the rest

# Their articles are numbered "5.1 (k)", and from the next issue on "D5.1.1": nothing to match.
OTHER_NUMBERS = {(2026, "financial", 1), (2026, "financial", 2), (2026, "pu-financial", 1)}

_DATE = re.compile(r"_(\d{4}-\d\d-\d\d)[^/]*$")
_ORDER = {section.key: n for n, section in enumerate(SECTIONS.values())}


class Logged(BaseModel):
    """One issue of a rulebook."""

    slug: str  # "2026-sporting-09"
    season: int
    document: str
    number: int
    date: str  # "2026-10-01", from the FIA's file name
    url: str
    pages: int | None = None
    rules: int | None = None
    before: str | None = None  # the issue it is compared with
    why: Literal["first", "numbers"] | None = None  # why it isn't compared with any
    amended: int = 0
    new: int = 0
    removed: int = 0
    moved: int = 0


class Changed(BaseModel):
    """What an issue did to one rule."""

    kind: Literal["amended", "new", "removed", "moved"]
    entry: str  # its id in that issue; in the one before, if it is gone
    before: str | None = None  # its id in the one before, if that was another
    article: str
    was: str | None = None
    title: str | None = None
    chapter: str
    page: int
    season: int | None = None  # announced for that season
    words: list[Words] = []
    more: int = 0  # edits left out


def slug_of(issue: Issue) -> str:
    return f"{issue.season}-{issue.key}-{issue.number:02d}"


def date_of(issue: Issue) -> str:
    if not (found := _DATE.search(issue.url)):
        raise ValueError(f"{issue.url}: no date in the file's name")
    return found[1]


def before(issue: Issue, issues: Iterable[Issue]) -> Issue | None:
    """The issue it is an edit of. A new season's first one starts from the rulebook of the season
    before, as that was on the day."""
    older = [i for i in issues if i.key == issue.key and i[:3] < issue[:3]]
    same = [i for i in older if i.season == issue.season]
    earlier = [i for i in older if i.season < issue.season and date_of(i) <= date_of(issue)]
    return max(same or earlier, key=lambda i: i[:3], default=None)


def shorten(words: Sequence[Words]) -> tuple[list[Words], int]:
    """The first edits, and how many are left out. An edit is never cut from its other half."""
    out: list[Words] = []
    length = 0
    for n, piece in enumerate(words):
        starts = piece.change and not (out and out[-1].change)
        if starts and out and length > MOST:
            rest = words[n:]
            left = sum(1 for i, w in enumerate(rest) if w.change and not (i and rest[i - 1].change))
            return out, left
        out.append(piece)
        length += len(piece.text)
    return out, 0


def changed(difference: Difference) -> Changed:
    words, more = shorten(difference.words)
    return Changed(
        kind=difference.kind,
        entry=difference.entry_id,
        before=difference.before_id,
        article=difference.article_id,
        was=difference.was,
        title=difference.title,
        chapter=difference.chapter,
        page=difference.page,
        season=difference.season,
        words=words,
        more=more,
    )


def compared(old: Rulebook | None, new: Rulebook | None) -> list[Changed]:
    if not old or not new:
        return []
    chunks = [old.chunks, new.chunks]
    if old.doc.season != new.doc.season:
        # What a rulebook announces for later is in the next season's as a rule like any other
        chunks = [[c for c in book if not c.applies_from] for book in chunks]
    return [changed(d) for d in compare(*chunks)]


def logged(issue: Issue, older: Issue | None, book: Rulebook | None, found: list[Changed]):
    kinds = Counter(c.kind for c in found)
    compared_with = older and not {issue[:3], older[:3]} & OTHER_NUMBERS
    return Logged(
        slug=slug_of(issue),
        season=issue.season,
        document=issue.key,
        number=issue.number,
        date=date_of(issue),
        url=issue.url,
        pages=book.pages if book else None,
        rules=len({entry_id(c) for c in book.chunks if not c.applies_from}) if book else None,
        before=slug_of(older) if compared_with else None,
        why=None if compared_with else "numbers" if older else "first",
        **kinds,
    )


# --- the files ----------------------------------------------------------------------


def load(path: Path = LOG) -> list[Logged]:
    if not path.exists():
        return []
    return [Logged.model_validate(e) for e in json.loads(path.read_text(encoding="utf-8"))]


def _lines(items: Iterable[BaseModel]) -> str:
    """JSON with a line for each: a new issue is one line more, and easy to look at."""
    lines = [i.model_dump_json(exclude_none=True, exclude_defaults=True) for i in items]
    return "[\n" + ",\n".join(lines) + "\n]\n"


def save(log: Iterable[Logged], path: Path = LOG) -> None:
    order = sorted(log, key=lambda e: (e.date, _ORDER[e.document], e.season))
    path.write_text(_lines(order), encoding="utf-8")


def page(slug: str) -> Path:
    return PAGES / f"{slug}.json"


def missing(log: Iterable[Logged], listed: Sequence[Issue]) -> list[Issue]:
    """Those the log doesn't have, or has from a file that the FIA has put another in place of."""
    have, urls = {e.slug: e.url for e in log}, {i.url for i in listed}
    once = {slug_of(i): i for i in reversed(listed)}  # the page links some files more than once
    return sorted(i for slug, i in once.items() if have.get(slug) not in urls)


def history(log: Iterable[Logged], changes: Mapping[str, Sequence[Changed]]) -> dict:
    """{"2027": {"sporting:B5.1.1": [["2026-sporting-05", "amended"], ...]}}: the issues that
    changed a rule, newest first, for the rules in each season's latest rulebooks. A rule keeps its
    story when its number changes, and when the next season's rulebook takes it over. An issue that
    has it under another id is followed by that id."""
    of = {e.slug: e for e in log}

    def stories(issue: Logged) -> dict[str, list]:
        earlier = {}
        if older := of.get(issue.before):
            earlier = stories(older)
            if older.season != issue.season:  # what it announced for later isn't compared with this
                earlier = {entry: story for entry, story in earlier.items() if "@" not in entry}
        found = changes.get(issue.slug, [])
        # what is gone, or comes back below: with one line more, and maybe another number
        left = {c.before or c.entry for c in found if c.kind != "new"}
        out = {entry: story for entry, story in earlier.items() if entry not in left}
        for c in found:
            if c.kind != "removed":
                told = [] if c.kind == "new" else earlier.get(c.before or c.entry, [])
                out[c.entry] = [(issue.slug, c.kind, c.entry), *told]
        return out

    latest = {(e.season, e.document): e for e in sorted(of.values(), key=lambda e: e.number)}
    out: dict[str, dict[str, list]] = defaultdict(dict)
    for issue in sorted(latest.values(), key=lambda e: (e.season, _ORDER[e.document])):
        out[str(issue.season)] |= {
            today: [
                [slug, kind, *([entry] if entry != today else [])] for slug, kind, entry in told
            ]
            for today, told in stories(issue).items()
        }
    return out


def write_history(log: Iterable[Logged]) -> None:
    log = list(log)
    changes = {
        e.slug: [Changed.model_validate(c) for c in json.loads(page(e.slug).read_text("utf-8"))]
        for e in log
        if e.before
    }
    rules = history(log, changes)
    lines = [
        f"{json.dumps(season)}: {{\n"
        + ",\n".join(f"{json.dumps(i)}: {json.dumps(story)}" for i, story in found.items())
        + "\n}"
        for season, found in rules.items()
    ]
    HISTORY.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def add(issues: Sequence[Issue], listed: Iterable[Issue], raw_dir: Path) -> list[Logged]:
    """Reads these issues and the ones they are compared with, and writes a file for each."""
    pairs = [(i, before(i, listed)) for i in issues]
    needed = sorted({i for pair in pairs for i in pair if i and i[:3] not in OTHER_NUMBERS})
    files = {i: raw_dir / i.url.rsplit("/", 1)[1] for i in needed}
    raw_dir.mkdir(parents=True, exist_ok=True)
    for issue, path in files.items():
        if not path.exists():
            fetch(issue.url, path)
            time.sleep(1)
    urls = {path.name: i.url for i, path in files.items()}
    books = dict(zip(needed, read_rulebooks(list(files.values()), urls), strict=True))
    PAGES.mkdir(parents=True, exist_ok=True)
    out = []
    with ProcessPoolExecutor() as pool:
        old, new = ([books.get(pair[n]) for pair in pairs] for n in (1, 0))
        results = list(pool.map(compared, old, new))
    for (issue, older), book, found in zip(pairs, new, results, strict=True):
        out.append(logged(issue, older, book, found))
        if out[-1].before:
            page(out[-1].slug).write_text(_lines(found), encoding="utf-8")
        print(out[-1].slug, dict(Counter(c.kind for c in found)))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m pitwall.rulelog")
    parser.add_argument("--again", metavar="2026-sporting", help="its latest issue once more")
    args = parser.parse_args()
    log = load()
    if args.again:
        latest = max(
            (e for e in log if e.slug.startswith(f"{args.again}-")), key=lambda e: e.number
        )
        log.remove(latest)
    listed = published()
    if not listed:
        raise LookupError(f"{LISTING} lists no issues: has the page changed?")
    issues = missing(log, listed)
    if not issues:
        print("Nothing new.")
        return
    found = add(issues, listed, get_settings().raw_dir)
    renewed = {e.slug for e in found}
    log = [*(e for e in log if e.slug not in renewed), *found]
    save(log)
    write_history(log)


if __name__ == "__main__":
    main()
