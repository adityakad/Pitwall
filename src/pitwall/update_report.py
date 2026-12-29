"""What an update of the regulations changes, in words: for the person who approves it.

Written after everything that is built from the rules has been built again, so that it can say
what is left to look at: see `pitwall.update`.
"""

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from pitwall import prepared
from pitwall.config import Settings
from pitwall.headlines import Headline, headlines
from pitwall.ingest.review import Difference, plain
from pitwall.library import Library
from pitwall.stewards import prepared as verdicts
from pitwall.update import Renewed, Update, holds, load, stored_answers

PAGES = Path("docs/updates")  # one for each issue, kept in the repository
BODY = "update.md"  # in data/processed: a title, an empty line and the pull request's text
MOST = 60_000  # characters: GitHub takes 65,536 in a pull request
KINDS = {"amended": "reworded", "new": "new", "removed": "gone", "moved": "only renumbered"}

# Where article numbers are written by hand
_CODE = ("src/pitwall/**/*.py", "web/lib/**/*.ts", "web/components/**/*.tsx", "web/app/**/*.tsx")
_EXAMPLE = re.compile(r'^\s*(#|//)|; //|"""|description=|"entry":')
_TEXTS = ("web/data/daily.json", "web/data/start.json", "web/data/incidents.json")


def _name(d: Difference) -> str:
    was = f" (was {d.was})" if d.was else ""
    season = f", from {d.season}" if d.season else ""
    return f"**{d.article_id}**{was} {plain(d.title or '')}, page {d.page}{season}"


def _count(rulebook: Renewed) -> str:
    kinds = Counter(d.kind for d in rulebook.differences)
    return ", ".join(f"{kinds[k]} {said}" for k, said in KINDS.items() if kinds[k]) or "no rules"


def changes(rulebook: Renewed) -> list[str]:
    """One paragraph for each rule that isn't what it was."""
    out = []
    for d in rulebook.differences:
        if d.kind == "moved":
            continue
        first = {"new": "New: ", "removed": "Gone: "}.get(d.kind, "")
        out.append(f"{first}{_name(d)}  \n{d.text}")
    if moved := [d for d in rulebook.differences if d.kind == "moved"]:
        numbers = ", ".join(f"{d.was} → {d.article_id}" for d in moved)
        out.append(f"Only renumbered: {numbers}")
    return out


def page(rulebook: Renewed) -> str:
    """The whole list for one rulebook, as a page of its own."""
    return (
        "\n\n".join(
            [
                f"# {rulebook.name}",
                f"Compared with {rulebook.was}: {_count(rulebook)}, of {rulebook.rules} rules. "
                f"~~Struck through~~ is what went, **bold** is what came. "
                f"[The FIA's document]({rulebook.url})",
                *changes(rulebook),
            ]
        )
        + "\n"
    )


def page_path(rulebook: Renewed) -> Path:
    number = rulebook.name.rsplit(" ", 1)[1]
    return PAGES / f"{rulebook.season}-{rulebook.key}-issue-{number}.md"


# --- what it means for PitWall ------------------------------------------------------


def _numbers(before: list[Headline], after: list[Headline]) -> Iterator[str]:
    """Of the numbers people know: "Race distance in 2027: 305 km -> 290 km"."""
    was = {(h.label, v.year): v.value for h in before for v in h.values}
    now = {(h.label, v.year): (v.value, h.unit) for h in after for v in h.values}
    for (label, year), (value, unit) in now.items():
        old = was.get((label, year))
        if old != value:
            said = f"{old or 'not shown'} → {value} {unit}".strip()
            yield f"{label} in {year}: {said}"
    for label in dict.fromkeys(label for label, _ in was):
        if not any(label == other for other, _ in now):
            yield f"{label}: no longer found, or the same in every season"


def written_by_hand(library: Library, data: Path) -> Iterator[str]:
    """What people wrote about rules that now say something else."""
    daily = json.loads((data / "daily.json").read_text(encoding="utf-8"))
    for q in daily["questions"]:
        if not holds(library, q["entry"], q["quote"]):
            yield f"the daily question “{plain(q['question'])}”"
    start = json.loads((data / "start.json").read_text(encoding="utf-8"))
    for step in [*start["steps"], start["falseStart"]]:
        if not holds(library, step["entry"], step["quote"]):
            yield f"the race start page, where it quotes {step['entry'].split(':')[1]}"


def questions_about(changed: Iterable[Difference], evals: Path) -> Iterator[str]:
    """The questions whose right answer rests on a rule that isn't what it was."""
    numbers = {n for d in changed if d.kind != "new" for n in (d.was or d.article_id, d.article_id)}
    for name, asked, articles in (
        ("questions.jsonl", "question", "expected_article_ids"),
        ("incidents.jsonl", "incident", "articles"),
    ):
        for line in (evals / name).read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            if found := [a for a in item[articles] if a in numbers]:
                yield f"{item['id']} ({', '.join(found)}): {plain(item[asked])}"


def mentioned(changed: Iterable[Difference], root: Path = Path()) -> Iterator[str]:
    """Where a number is written by hand that now stands for another rule, or for none. Not in
    comments, where it is an example, and not beside a quote, which says if it is still right."""
    gone = {d.was or d.article_id for d in changed if d.kind == "removed" or d.was}
    if not gone:
        return
    number = rf"(?:{'|'.join(map(re.escape, sorted(gone)))})(?!\.?\d)"
    in_code, in_text = re.compile(rf"(?<=[\"':]){number}(?=[\"'@#])"), re.compile(rf"\b{number}")
    for patterns, find in ((_CODE, in_code), (_TEXTS, in_text)):
        for path in (p for pattern in patterns for p in sorted(root.glob(pattern))):
            if ".test." in path.name:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if _EXAMPLE.search(line):
                    continue
                for found in dict.fromkeys(find.findall(line)):
                    yield f"{found} in `{path.relative_to(root)}`, line {n}"


def _answers(update: Update, settings: Settings, library: Library) -> Iterator[str]:
    """The answers and verdicts that are stored: which are new, and which couldn't be renewed."""
    now = stored_answers(settings)
    for question, answer in now.items():
        if (old := update.answers.get(question)) and old != answer:
            yield (
                f"Written again: **{plain(question)}**  \n  Now: {plain(answer)}  \n"
                f"  Before: {plain(old)}"
            )
    stale = [
        a.response.question
        for a in prepared.load_saved(settings.prepared_answers_path)
        if not prepared.quotes_hold(a.response, library.parts)
    ] + [
        v.verdict.incident
        for v in verdicts.load_saved(settings.prepared_verdicts_path)
        if not verdicts.quotes_hold(v.verdict, library.parts)
    ]
    for question in stale:
        yield f"**Quotes a rule that has changed:** {plain(question)} (`make answers verdicts`)"


# --- the pull request ---------------------------------------------------------------


def _section(heading: str, lines: Iterable[str]) -> list[str]:
    listed = [f"- {line}" for line in lines]
    return [f"### {heading}", "\n".join(listed)] if listed else []


def _folded(summary: str, paragraphs: Iterable[str]) -> str:
    return "\n\n".join([f"<details><summary>{summary}</summary>", *paragraphs, "</details>"])


def body(update: Update, settings: Settings) -> str:
    library = Library.load(settings.chunks_path, settings.sources_path)
    changed = [d for b in update.rulebooks for d in b.differences]
    rows = [
        f"| [{b.name}]({b.url}) | {b.was.rsplit(', ', 1)[1]} | {_count(b)} | {b.rules} |"
        for b in update.rulebooks
    ]
    warnings = [f"**{b.name}:** {w}" for b in update.rulebooks for w in b.warnings]
    warnings += [f"**{n}** is for a new season, which needs work by hand." for n in update.by_hand]
    numbers = _numbers(update.headlines, headlines(library))
    by_hand = written_by_hand(library, Path("web/data"))
    parts = [
        "This is a rehearsal: the current issue, treated as if it had just come out."
        if update.rehearsal
        else "The FIA has published a newer issue. PitWall has read it and prepared the update. "
        "**The site keeps answering from the old issue until you merge this.** After that it "
        "changes by itself in about ten minutes. To leave it, close this pull request.",
        "| Rulebook | Was | Changed | Of |\n|---|---|---|---|\n" + "\n".join(rows),
        *_section("Look at this first", warnings),
        *_section("Numbers people know", numbers),
        *_section("Answers the site has ready", _answers(update, settings, library)),
        *_section(
            "Daily questions taken out, as the rule they quote has changed",
            map(plain, update.taken_out),
        ),
        *_section("Written by hand, and no longer true", by_hand),
        *_section("Article numbers that now stand for something else", mentioned(changed)),
        "### What changed, word by word",
        "~~Struck through~~ is what went, **bold** is what came.",
    ]
    last = []
    if questions := list(questions_about(changed, Path("evals"))):
        summary = f"Test questions about rules that changed: {len(questions)}"
        note = "Is the expected answer still right? The evals can't know."
        last.append(_folded(summary, [note, "\n".join(f"- {q}" for q in questions[:80])]))
    for b in update.rulebooks:
        if b.new_words:
            summary = f"Words that no rulebook had before: {len(b.new_words)} ({b.name})"
            note = (
                "A letter that was read wrongly would show here, and so do the FIA's typing errors."
            )
            last.append(_folded(summary, [note, ", ".join(b.new_words[:400])]))

    left = MOST - sum(len(p) + 2 for p in (*parts, *last))
    for b in update.rulebooks:
        listed, shown = changes(b), []
        left -= 300
        for paragraph in listed:
            left -= len(paragraph) + 2
            if left < 0:
                break
            shown.append(paragraph)
        if len(shown) < len(listed):
            where = f"`{page_path(b).as_posix()}`"
            shown.append(f"And {len(listed) - len(shown)} more, all in {where}.")
        parts.append(_folded(f"{b.name}: {_count(b)}", shown))
    return "\n\n".join([*parts, *last]) + "\n"


def write_report(settings: Settings) -> str:
    """Returns where the pull request's text is."""
    update = load(settings)
    if update is None:
        raise SystemExit("Nothing prepared: run `python -m pitwall.update prepare` first.")
    if not update.rehearsal:
        PAGES.mkdir(parents=True, exist_ok=True)
        for rulebook in update.rulebooks:
            page_path(rulebook).write_text(page(rulebook), encoding="utf-8")
    heading = "New from the FIA: " + "; ".join(b.name for b in update.rulebooks)
    path = settings.processed_dir / BODY
    path.write_text(f"{heading}\n\n{body(update, settings)}", encoding="utf-8")
    return str(path)
