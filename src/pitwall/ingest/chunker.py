"""Split FIA F1 regulation text into article-level chunks.

Layout of the 2026 regulations (one PDF per section, e.g. B = Sporting, C = Technical):

    ARTICLE B1: ORGANISATION OF A COMPETITION        top-level article
    B1.7 Changes Of Driver                           sub-article (heading line)
    B1.7.1 During a Championship each Competitor...  clause (text starts on the id line)
    APPENDIX B1: DEFINITIONS                         appendices after the articles

Each chunk is the text of the deepest numbered unit (B1.7.1, or B1.7 when it has
its own text), so a citation points at the exact article. Definitions appendices
are split per defined term. "Approved changes for subsequent years" appendices
re-use article ids, so their chunks carry `applies_from` (e.g. 2027) and never
collide with the current rule.

The parser only works on text, so it is unit-tested with synthetic pages.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from pitwall.ingest.models import Chunk, DocumentInfo, Page

# --- line classification ---------------------------------------------------

# Lines repeated at the top of every page. Stripped only while they lead a page.
_HEADER_PATTERNS = [
    re.compile(p)
    for p in (
        r"^SECTION [A-F]: .*REGULATIONS$",
        r"^\d$",  # stray "0" printed in the header band
        r"^[A-F]$",  # section letter tab
        r"^[A-F]\d{1,3}$",  # page label, e.g. "B11"
        r"^([A-F]\d{1,3} )?\d{4} (FIA )?F(ormula )?1 Regulations - Section .*$",
        r"^©.*$",
        r"^\d{1,2} \w+ \d{4}$",  # "01 October 2026"
        r"^Issue \d+$",
    )
]
# Governance annotations and elision markers carry no regulatory content.
_NOISE = re.compile(r"^((Advisory Committee|Governance):.*|[.…]+/[.…]+)$")

_ARTICLE_ID = r"[A-F]\d+(?:\.\d+){1,3}"
_ID_LINE = re.compile(rf"^(?P<id>{_ARTICLE_ID})(?:\s+(?P<rest>.*))?$")
_TOP_LINE = re.compile(r"^ARTICLE (?P<id>[A-F]\d+):\s*(?P<title>.+)$")
_APPENDIX_LINE = re.compile(r"^APPENDIX (?P<id>[A-F]\d+):\s*(?P<title>.+)$")
_YEAR_LINE = re.compile(r"^Changes for (?P<year>\d{4})$")
_PART_LINE = re.compile(r"^PART [A-Z]+:\s*.+$")
_DEFINITION_LINE = re.compile(r"^[“\"](?P<term>[^”\"]{1,80})[”\"]")
_TOC_TAIL = re.compile(r"\s\d{1,3}$")  # contents entries end with a page number
_TABLE_CELLS = {"Yes", "No", "N/A", "-", "X"}


def _clean(line: str) -> str:
    return re.sub(r"\s+", " ", line.replace("\N{NO-BREAK SPACE}", " ")).strip()


def strip_page_header(text: str) -> list[str]:
    """Return the page's content lines: header band, blanks and noise removed."""
    lines = [_clean(raw) for raw in text.splitlines()]
    i = 0
    while i < len(lines) and (not lines[i] or any(p.match(lines[i]) for p in _HEADER_PATTERNS)):
        i += 1
    return [line for line in lines[i:] if line and not _NOISE.match(line)]


def _is_toc_entry(title: str) -> bool:
    return bool(_TOC_TAIL.search(title))


def _id_tuple(article_id: str) -> tuple[int, ...]:
    return tuple(int(n) for n in article_id[1:].split("."))


def _looks_like_title(rest: str | None) -> bool:
    """'Changes Of Driver' is a heading; 'During a Championship each ...' is clause text."""
    if not rest:
        return False
    return (
        len(rest) <= 80
        and len(rest.split()) <= 12
        and rest[0].isupper()
        and not rest.endswith((".", ":", ";", ","))
    )


def looks_like_article_start(rest: str | None) -> bool:
    """Does the text after an id read like the start of an article?

    Rejects wrapped cross-references ("B5.9 will be followed.", "C3.10.10 (p), and")
    which continue a sentence in lowercase or with punctuation, and summary-table
    rows ("C13.4.2 Fuel Tank Side No Yes Yes Yes No").
    """
    if not rest:
        return True
    if not (rest[0].isupper() or rest[0] in '“"'):
        return False
    tail = rest.split()[-2:]
    return not (len(tail) == 2 and all(t in _TABLE_CELLS for t in tail))


def plausible_next(prev: tuple[int, ...], new: tuple[int, ...]) -> bool:
    """Is `new` a believable next article id after `prev`?

    Allows any sub-article straight after an ARTICLE heading, a first child
    numbered 1-3, a step of 1-3 at any level (gaps cover deleted or unnumbered
    articles), or the first clause of the next top-level article when its
    ARTICLE heading was not detected.
    """
    if len(prev) == 1 and len(new) == 2 and new[0] == prev[0]:
        return True
    if len(new) == len(prev) + 1 and new[:-1] == prev and 1 <= new[-1] <= 3:
        return True
    for k in range(1, len(prev)):
        if len(new) == k + 1 and new[:k] == prev[:k] and 1 <= new[k] - prev[k] <= 3:
            return True
    return new == (prev[0] + 1, 1)


# --- parser -----------------------------------------------------------------


@dataclass
class _Section:
    article_id: str
    title: str | None
    heading_path: list[str]
    applies_from: int | None = None
    key_suffix: str | None = None  # distinguishes definitions within one appendix
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    has_body: bool = False

    def add(self, page: int, line: str, body: bool = True) -> None:
        self.lines.append(line)
        self.pages.append(page)
        self.has_body = self.has_body or body


class _Parser:
    def __init__(self) -> None:
        self.sections: list[_Section] = []
        self.current: _Section | None = None
        self.mode = "body"  # body | definitions | future | appendix
        self.letter = ""
        self.top_label: str | None = None
        self.prev: tuple[int, ...] | None = None
        self.stack: list[tuple[tuple[int, ...], str, str]] = []  # (id, label, title)
        self.appendix_num = 0
        self.appendix_label: str | None = None
        self.appendix_id = ""
        self.part_label: str | None = None
        self.year: int | None = None

    # -- helpers
    def _open(self, section: _Section) -> _Section:
        self.sections.append(section)
        self.current = section
        return section

    def _path(self, *extra: str | None) -> list[str]:
        base = [self.appendix_label] if self.appendix_label else []
        if self.year:
            base.append(f"Changes for {self.year}")
        if self.top_label:
            base.append(self.top_label)
        base += [label for _, label, _ in self.stack]
        return base + [e for e in extra if e]

    # -- line handlers, in priority order
    def feed(self, page: int, line: str) -> None:
        for handler in (self._appendix, self._top, self._year, self._article, self._definition):
            if handler(page, line):
                return
        if self.current is None:
            self._open(_Section(article_id="front matter", title=None, heading_path=[]))
        self.current.add(page, line)

    def _appendix(self, page: int, line: str) -> bool:
        m = _APPENDIX_LINE.match(line)
        if not m or _is_toc_entry(m["title"]):
            return False
        app_id, title = m["id"], m["title"]
        article_id = f"Appendix {app_id}"
        num = int(app_id[1:])
        if num <= self.appendix_num:
            if self.mode != "future":
                return False
            # An appendix amended for a future year, listed inside the changes appendix.
            self.stack = []
            self._open(_Section(article_id, title, self._path(), applies_from=self.year))
            return True
        self.appendix_num = num
        self.appendix_label = f"APPENDIX {app_id}: {title}"
        self.appendix_id = article_id
        self.top_label, self.prev, self.stack, self.year, self.part_label = (
            None,
            None,
            [],
            None,
            None,
        )
        if "SUBSEQUENT YEARS" in title.upper():
            self.mode = "future"
        elif "DEFINITIONS" in title.upper():
            self.mode = "definitions"
        else:
            self.mode = "appendix"
        self._open(_Section(article_id, title, []))
        return True

    def _top(self, page: int, line: str) -> bool:
        m = _TOP_LINE.match(line)
        if not m or self.mode not in ("body", "future") or _is_toc_entry(m["title"]):
            return False
        self.letter = m["id"][0]
        self.top_label = f"ARTICLE {m['id']}: {m['title']}"
        self.prev, self.stack = _id_tuple(m["id"]), []
        self._open(_Section(m["id"], m["title"], self._path()[:-1], applies_from=self.year))
        return True

    def _year(self, page: int, line: str) -> bool:
        m = _YEAR_LINE.match(line)
        if not m or self.mode != "future":
            return False
        self.year = int(m["year"])
        self.top_label, self.prev, self.stack = None, None, []
        return True

    def _article(self, page: int, line: str) -> bool:
        m = _ID_LINE.match(line)
        if not m or self.mode not in ("body", "future"):
            return False
        article_id, rest = m["id"], m["rest"]
        new = _id_tuple(article_id)
        if self.letter and article_id[0] != self.letter:
            return False
        if not looks_like_article_start(rest):
            return False
        is_title = _looks_like_title(rest)
        if self.mode == "body":
            # The regulations occasionally repeat a heading number (two "B1.5.11"s).
            repeated_heading = is_title and new == self.prev
            if self.prev is None or not (repeated_heading or plausible_next(self.prev, new)):
                return False
            if new[0] != self.prev[0]:  # next top-level article without a detected heading
                self.top_label = f"ARTICLE {article_id[0]}{new[0]}"
        elif self.prev is not None and new <= self.prev:
            return False

        self.stack = [entry for entry in self.stack if len(entry[0]) < len(new)]
        inherited = self.stack[-1][2] if self.stack else None
        title = rest if is_title else inherited
        section = self._open(_Section(article_id, title, self._path(), applies_from=self.year))
        section.add(page, line, body=not is_title)
        if is_title:
            self.stack.append((new, f"{article_id} {rest}", rest))
        self.prev = new
        return True

    def _definition(self, page: int, line: str) -> bool:
        if self.mode != "definitions":
            return False
        if _PART_LINE.match(line):
            self.part_label = line
            return True
        m = _DEFINITION_LINE.match(line)
        if not m:
            return False
        term = m["term"].strip()
        section = self._open(
            _Section(
                self.appendix_id,
                term,
                self._path(self.part_label),
                key_suffix=term,
            )
        )
        section.add(page, line)
        return True


# --- public API --------------------------------------------------------------


def body_start(lines: list[tuple[int, str]]) -> int:
    """Index of the first real ARTICLE heading; everything before is cover + contents."""
    for i, (_, line) in enumerate(lines):
        m = _TOP_LINE.match(line)
        if m and not _is_toc_entry(m["title"]):
            return i
    return 0


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def _split(lines: list[str], pages: list[int], max_chars: int) -> list[tuple[list[str], list[int]]]:
    parts: list[tuple[list[str], list[int]]] = [([], [])]
    size = 0
    for line, page in zip(lines, pages, strict=True):
        if parts[-1][0] and size + len(line) + 1 > max_chars:
            parts.append(([], []))
            size = 0
        parts[-1][0].append(line)
        parts[-1][1].append(page)
        size += len(line) + 1
    return parts


def chunk_pages(pages: list[Page], doc: DocumentInfo, max_chars: int = 2000) -> list[Chunk]:
    lines = [(p.number, line) for p in pages for line in strip_page_header(p.text)]
    parser = _Parser()
    for page, line in lines[body_start(lines) :]:
        parser.feed(page, line)

    chunks: list[Chunk] = []
    seen: Counter[str] = Counter()
    for s in parser.sections:
        if not s.has_body:
            continue
        base = f"{doc.key}:{s.article_id}"
        if s.applies_from:
            base += f"@{s.applies_from}"
        if s.key_suffix:
            base += f":{_slug(s.key_suffix)}"
        seen[base] += 1
        if seen[base] > 1:
            base += f"~{seen[base]}"
        parts = _split(s.lines, s.pages, max_chars)
        for n, (part_lines, part_pages) in enumerate(parts, start=1):
            chunks.append(
                Chunk(
                    chunk_id=base if len(parts) == 1 else f"{base}#{n}",
                    document=doc.key,
                    document_title=doc.title,
                    issue=doc.issue,
                    article_id=s.article_id,
                    title=s.title,
                    heading_path=s.heading_path,
                    page_start=part_pages[0],
                    page_end=part_pages[-1],
                    applies_from=s.applies_from,
                    part=n,
                    total_parts=len(parts),
                    text="\n".join(part_lines),
                )
            )
    return chunks
