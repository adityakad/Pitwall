"""A newer issue of the regulations, prepared so that a person only has to approve it.

    make update        (then `make index atlas answers verdicts update-report`)

1. `look`: is there a newer issue on the FIA's page than in `data/sources.json`? Prints
   `update=` and a title, and `by_hand=` for the rulebooks of a season PitWall doesn't have.
2. `prepare`: reads it, puts it in the place of the old one and compares the two, article by
   article. The rules, as PitWall uses them, are then those of the new issue.
3. `report`: what changed, word by word, and what that means for PitWall: which answers, test
   questions and numbers it touches. One page for each rulebook in `docs/updates/`, and the text of
   the pull request.

.github/workflows/rulebooks.yml does this every day and opens the pull request. It never merges it.
With `--rehearse 2026-sporting` the current issue is treated as the new one: the result has to be
exactly what is in the repository already.
"""

import argparse
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, Field

from pitwall import prepared
from pitwall.answer.verify import quote_in_text
from pitwall.config import Settings, get_settings
from pitwall.headlines import Headline, headlines
from pitwall.ingest.build import Rulebook, Rules, put_together, read_rulebooks, save
from pitwall.ingest.download import download_sources, fetch
from pitwall.ingest.review import Difference, compare, unknown_words
from pitwall.ingest.updates import (
    Issue,
    newer,
    one_before,
    pin,
    pinned,
    published,
    with_edition,
    with_issue,
)
from pitwall.labels import labels_of, save_labels
from pitwall.library import Library, entry_id
from pitwall.stewards import prepared as verdicts

EDITION_PATH = Path("web/lib/regulations.ts")
DAILY_PATH = Path("web/data/daily.json")
README = Path("README.md")
_NUMBER = re.compile(r"\d+")
_UNREAD = re.compile("[\ue000-\uf8ff\N{REPLACEMENT CHARACTER}]")  # a character with no meaning


class Renewed(BaseModel):
    """A rulebook with a new issue."""

    season: int
    key: str
    name: str  # "2026 Sporting Regulations, Issue 09"
    was: str  # the same for the one before
    url: str
    rules: int
    pages: int
    differences: list[Difference]
    new_words: list[str] = Field(description="That no rulebook had until now.")
    warnings: list[str] = Field(default_factory=list, description="Signs of a misread file.")


class Update(BaseModel):
    rulebooks: list[Renewed]
    by_hand: list[str] = Field(description="Rulebooks of a season PitWall doesn't have yet.")
    rehearsal: bool = False
    headlines: list[Headline] = Field(description="As they were.")
    answers: dict[str, str] = Field(description="The prepared answers and verdicts as they were.")
    taken_out: list[str] = Field(default=[], description="Daily questions on a rule that is gone.")


def state_path(settings: Settings) -> Path:
    return settings.processed_dir / "update.json"


def load(settings: Settings) -> Update | None:
    path = state_path(settings)
    return Update.model_validate_json(path.read_text()) if path.exists() else None


def find(sources: dict, listed: Sequence[Issue]) -> tuple[list[Issue], list[Issue]]:
    """The newer issues of rulebooks that PitWall has, and those of a season it doesn't."""
    known = {(d["season"], d["key"]) for d in sources["documents"]}
    found = newer(pinned(sources), listed)
    return [i for i in found if i[:2] in known], [i for i in found if i[:2] not in known]


def title(issues: Iterable[Issue]) -> str:
    return "New from the FIA: " + "; ".join(i.name for i in issues)


def pretend(sources: dict, rulebook: str, listed: Sequence[Issue]) -> tuple[dict, Issue]:
    """`sources` with the issue before the current one of a rulebook ("2026-sporting")."""
    current = {f"{i.season}-{i.key}": i for i in pinned(sources)}
    if rulebook not in current:
        raise SystemExit(f"{rulebook}: not one of {', '.join(current)}")
    before = one_before(current[rulebook], listed)
    return pin(sources, before, ""), before


def warnings(issue: Issue, old: Rulebook, new: Rulebook) -> list[str]:
    """Signs that the file isn't what its name says, or wasn't read well."""
    out = []
    printed = _NUMBER.search(new.doc.issue)
    if (new.doc.season, new.doc.key) != (issue.season, issue.key):
        out.append(f"Its cover says {new.doc.title}.")
    if not printed or int(printed[0]) != issue.number:
        out.append(f"Its cover says {new.doc.issue}.")
    if len(new.chunks) < 0.9 * len(old.chunks):
        out.append(f"It has {len(new.chunks)} texts, and the issue before had {len(old.chunks)}.")
    if unread := sum(len(_UNREAD.findall(c.text)) for c in new.chunks):
        out.append(f"{unread} characters could not be read.")
    return out


def renewed(issue: Issue, was: Issue, old: Rulebook, new: Rulebook, known: str) -> Renewed:
    return Renewed(
        season=issue.season,
        key=issue.key,
        name=issue.name,
        was=was.name,
        url=issue.url,
        rules=len({entry_id(c) for c in new.chunks}),
        pages=new.pages,
        differences=compare(old.chunks, new.chunks),
        new_words=unknown_words(old.chunks, new.chunks, known),
        warnings=warnings(issue, old, new),
    )


def _library(rules: Rules) -> Library:
    return Library(rules.chunks, editions=rules.editions)


def stored_answers(settings: Settings) -> dict[str, str]:
    """The answers and verdicts that the site shows without asking the model."""
    answers = prepared.load_saved(settings.prepared_answers_path)
    judged = verdicts.load_saved(settings.prepared_verdicts_path)
    return {a.response.question: a.response.answer for a in answers} | {
        v.verdict.incident: v.verdict.reason for v in judged
    }


def holds(library: Library, entry: str, quote: str) -> bool:
    """Is it still the rule, in every season that the text claims: the current one and later?"""
    name, _, season = entry.partition("@")
    years = [int(season)] if season else range(library.now, library.latest + 1)
    try:
        return all(
            quote_in_text(quote, library.text(library.in_force(entry if season else name, year)))
            for year in years
        )
    except KeyError:  # there is no such rule any more
        return False


def settle(library: Library, moved: Mapping[str, str], path: Path = DAILY_PATH) -> list[str]:
    """Keeps the questions of the day true: one whose article only has a new number gets that,
    and one whose quote no longer stands is taken out. Returns the questions taken out."""
    text = path.read_text(encoding="utf-8")
    daily = json.loads(text)
    kept, gone = [], []
    for q in daily["questions"]:
        homes = (q["entry"], moved.get(q["entry"], ""))
        if home := next((e for e in homes if holds(library, e, q["quote"])), None):
            kept.append(q | {"entry": home})
        else:
            gone.append(q["question"])
    if kept != daily["questions"]:
        daily["questions"] = kept
        path.write_text(json.dumps(daily, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return gone


def prepare(settings: Settings, rehearse: str | None = None) -> Update | None:
    """Changes data/sources.json, data/processed, the README's table of issues, and of the web app
    the edition and the daily questions. None if the issues are the latest."""
    manifest = settings.sources_path
    sources = json.loads(manifest.read_text())
    listed = published()
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    before = sources
    if rehearse:
        before, issue = pretend(sources, rehearse, listed)
        fetch(issue.url, settings.raw_dir / issue.url.rsplit("/", 1)[1])
    issues, by_hand = find(before, listed)
    if not issues:
        return None
    download_sources(manifest, settings.raw_dir)  # to compare with, and the ones that stay
    after = before
    for issue in issues:
        sha256 = fetch(issue.url, settings.raw_dir / issue.url.rsplit("/", 1)[1])
        after = pin(after, issue, sha256)

    files = {d["filename"]: d["url"] for s in (before, after) for d in s["documents"]}
    paths = sorted(settings.raw_dir / name for name in files)
    books = {b.doc.filename: b for b in read_rulebooks(paths, files)}

    def of(sources: dict) -> list[Rulebook]:
        return [books[name] for name in sorted(d["filename"] for d in sources["documents"])]

    def one(sources: dict, issue: Issue) -> tuple[Issue, Rulebook]:
        found = next(i for i in pinned(sources) if i[:2] == issue[:2])
        return found, books[found.url.rsplit("/", 1)[1]]

    season = sources.get("season")
    was, rules = put_together(of(before), season), put_together(of(after), season)
    known = " ".join(c.text for b in of(before) for c in b.chunks)
    update = Update(
        rulebooks=[renewed(i, *one(before, i), one(after, i)[1], known) for i in issues],
        by_hand=[i.name for i in by_hand],
        rehearsal=bool(rehearse),
        headlines=headlines(_library(was)),
        answers=stored_answers(settings),
    )
    moved = {
        f"{b.key}:{d.was}{year}": f"{b.key}:{d.article_id}{year}"
        for b in update.rulebooks
        for d in b.differences
        if d.was
        for year in ("", f"@{b.season}")
    }
    update.taken_out = settle(_library(rules), moved)
    save(rules, settings.chunks_path)
    save_labels(settings.labels_path, labels_of(was.chunks))
    manifest.write_text(json.dumps(after, indent=2) + "\n")
    text = EDITION_PATH.read_text(encoding="utf-8")
    EDITION_PATH.write_text(with_edition(text, after), encoding="utf-8")
    if README.exists():
        readme = README.read_text(encoding="utf-8")
        for issue in issues:
            readme = with_issue(readme, issue)
        README.write_text(readme, encoding="utf-8")
    state_path(settings).write_text(update.model_dump_json(indent=1))
    return update


def main() -> None:
    from pitwall.update_report import write_report

    parser = argparse.ArgumentParser(prog="python -m pitwall.update")
    parser.add_argument("step", choices=["look", "prepare", "report"])
    parser.add_argument("--rehearse", metavar="2026-sporting", help="treat its issue as new")
    args = parser.parse_args()
    settings = get_settings()
    if args.step == "look":
        found = find(json.loads(settings.sources_path.read_text()), published())
        for name, issues in zip(("update", "by_hand"), found, strict=True):
            if issues:
                print(f"{name}={title(issues)}")
    elif args.step == "prepare":
        update = prepare(settings, args.rehearse)
        print("\n".join(b.name for b in update.rulebooks) if update else "Nothing new.")
    else:
        print(write_report(settings))


if __name__ == "__main__":
    main()
