"""Whole rules the FIA has crossed out.

The PDFs show the edits: text with a line through it is still on the page, but is no longer a
rule, so it is never searched, given to the model or quoted. Someone reading the PDF can still ask
about it, and "the regulations don't cover this" is a poor answer then. This finds the rules that
are gone entirely, so PitWall can say so.
"""

import json
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from pitwall.ingest.chunker import article_heading
from pitwall.ingest.models import Chunk, DeletedRule, DocumentInfo, Page

_LIST_ITEM = re.compile(r"^(?:[a-z]|[ivx]+|\d{1,2})[.)]\s")
_WORD = re.compile(r"[a-z0-9]+")


def _opening(lines: list[str]) -> str:
    """The first paragraph after the heading: up to the first list item or the next article."""
    out: list[str] = []
    for line in lines:
        if article_heading(line) or _LIST_ITEM.match(line):
            break
        out.append(line)
    return " ".join(" ".join(out).split())


def deleted_rules(
    pages: list[Page], doc: DocumentInfo, chunks: list[Chunk], pdf_url: str | None = None
) -> list[DeletedRule]:
    """Crossed-out articles that had a heading of their own. Left out are single crossed-out
    words and clauses (the rule around them still stands), headings that only got a new name,
    rules that still exist under another number, and cuts approved for a later season."""
    later = min((c.page_start for c in chunks if c.applies_from), default=float("inf"))
    in_force = [f"{c.title} {c.text}".lower() for c in chunks]
    titles = {c.article_id: c.title for c in chunks if c.applies_from is None}
    found = []
    for page in pages:
        if not page.struck or page.number >= later:
            continue
        lines = page.struck.splitlines()
        for i, line in enumerate(lines):
            heading = article_heading(line)
            text = _opening(lines[i + 1 :]) if heading else ""
            if not text or any(heading[1].lower() in rule for rule in in_force):
                continue
            found.append(
                DeletedRule(
                    article_id=heading[0],
                    title=heading[1],
                    text=text,
                    document=doc.key,
                    issue=doc.issue,
                    page=page.number,
                    pdf_url=pdf_url,
                    number_now=titles.get(heading[0]),
                )
            )
    return found


def from_before(
    rules: Iterable[DeletedRule], chunks: Sequence[Chunk], season: int
) -> list[DeletedRule]:
    """The rules an earlier season's rulebook showed crossed out, seen from the current one, as
    people go on asking about them: without those that are rules again."""
    now = [c for c in chunks if c.applies_from is None]
    titles = {c.article_id: c.title for c in now}
    return [
        rule.model_copy(update={"season": season, "number_now": titles.get(rule.article_id)})
        for rule in rules
        if not any(rule.title.lower() in f"{c.title} {c.text}".lower() for c in now)
    ]


def not_seen_before(rules: Iterable[DeletedRule], chunks: Sequence[Chunk]) -> list[DeletedRule]:
    """The rules a new season's rulebook shows crossed out, without those that applied in the
    season before: their text is still here, and says what became of it. One of them only
    moved ("[Moved to C7.5]")."""
    known = {(c.article_id, c.title) for c in chunks if c.past}
    return [rule for rule in rules if (rule.article_id, rule.title) not in known]


def _words(text: str) -> list[str]:
    """Lowercase words, without a plural "s"."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in _WORD.findall(text.lower())]


def asked_about(question: str, rules: Iterable[DeletedRule]) -> DeletedRule | None:
    """The deleted rule whose name is in the question. A one-word name says too little."""
    asked = _words(question)
    for rule in rules:
        name = _words(rule.title)
        if len(name) > 1 and any(
            asked[i : i + len(name)] == name for i in range(len(asked) - len(name) + 1)
        ):
            return rule
    return None


def save_deleted(path: Path, rules: Sequence[DeletedRule]) -> None:
    path.write_text(json.dumps([r.model_dump() for r in rules], ensure_ascii=False, indent=1))


def load_deleted(path: Path) -> list[DeletedRule]:
    """None before the first `make ingest` with this step: PitWall answers without them."""
    if not path.exists():
        return []
    return [DeletedRule.model_validate(r) for r in json.loads(path.read_text())]
