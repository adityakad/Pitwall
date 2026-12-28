"""The whole rulebook at a glance, for the front page of the web app's regulations.

`web/public/rulebook.json` holds every rule of every section: where it is, what it is called and
what becomes of it in the season after. No regulation text beyond a title or a few opening words.
It is built with the atlas (`make atlas`) and committed, so that the page opens without the API.
"""

from collections.abc import Mapping
from pathlib import Path

from pitwall.ingest.sections import SECTIONS
from pitwall.library import EntrySummary, Library

WALL_PATH = Path("web/public/rulebook.json")
LABEL_CHARS = 64

# (id in the first season, name, what becomes of it in the next, id then): the last two are left
# out if nothing does. A new rule only has an id then.
Rule = list[str]


def label(entry: EntrySummary, heading: str | None) -> str:
    """A clause without a heading of its own has its section's title: its opening words say more."""
    inherited = not entry.title or (heading or "").endswith(entry.title)
    text = entry.lead if inherited and entry.lead else entry.title or entry.article_id
    if len(text) <= LABEL_CHARS:
        return text
    return text[:LABEL_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:…") + " …"


def chapter_key(heading: str) -> str:
    """'ARTICLE C3: AERODYNAMIC COMPONENTS' -> 'C3', 'APPENDIX C1: DEFINITIONS' -> 'Appendix C1'"""
    kind, _, number = heading.partition(":")[0].partition(" ")
    return f"Appendix {number}" if kind.upper() == "APPENDIX" else number or kind


def _place(chapter: str) -> tuple[bool, int]:
    """Articles by number, then the appendices: 'C2' < 'C10' < 'Appendix C1'"""
    return chapter.startswith("Appendix"), int("".join(filter(str.isdigit, chapter)) or 0)


def section_rules(library: Library, document: str, season: int) -> list[dict]:
    """The chapters of a section with the rules of `season` and the next, in reading order: a
    rule that goes stays next to the rule it followed."""
    chapters: dict[str, dict] = {}
    names: dict[str, tuple[str, str]] = {}  # family -> chapter, label
    order: dict[str, list[str]] = {}  # chapter -> families
    ids: dict[int, dict[str, str]] = {}
    for year in (season + 1, season):  # the next rulebook sets the order
        ids[year] = {}
        contents = library.contents(document, year)
        for chapter in contents.chapters if contents else []:
            key = chapter_key(chapter.heading)
            chapters.setdefault(key, {"id": key, "heading": chapter.heading, "rules": []})
            families = order.setdefault(key, [])
            before = None
            for part in chapter.sections:
                for entry in part.entries:
                    family = library.family(entry.id)
                    ids[year][family] = entry.id
                    if family not in names:
                        at = families.index(before) + 1 if before in families else len(families)
                        families.insert(at, family)
                        names[family] = (key, label(entry, part.heading))
                    before = family if names[family][0] == key else before
    kinds = {
        change.family: change.season.kind
        for change in library.changes()
        if change.entry.document == document and change.season.year == season + 1
    }
    for key, families in order.items():
        for family in families:
            now, then = ids[season].get(family, ""), ids[season + 1].get(family, "")
            kind = kinds.get(family)
            if not kind and not (now and then):
                continue  # a placeholder that says nothing, e.g. "tbc": not a rule that is gone
            rule = [now, names[family][1]]
            if kind:
                rule += [kind] + ([then] if then and then != now else [])
            chapters[key]["rules"].append(rule)
    # the chapter that lists later years' versions holds no rules of its own
    found = [c for c in chapters.values() if "APPROVED CHANGES" not in c["heading"].upper()]
    return sorted((c for c in found if c["rules"]), key=lambda c: _place(c["id"]))


def build(library: Library, sources: Mapping[str, str]) -> dict:
    documents = {doc.key: doc for doc in library.documents()}
    sections = []
    for letter, section in SECTIONS.items():
        if (doc := documents.get(section.key)) is None:
            continue
        # the last two seasons that have a rulebook: what changes, or what just has
        season = max(library.first, library.latest - 1)
        books = [b for b in (*doc.earlier, doc, *doc.later) if 0 <= b.season - season <= 1]
        sections.append(
            {
                "key": section.key,
                "letter": letter,
                "books": [{"season": b.season, "issue": b.issue, "pdf": b.pdf_url} for b in books],
                "chapters": section_rules(library, section.key, season),
            }
        )
    return {"sources": dict(sources), "sections": sections}
