"""Split FIA F1 regulation text into article-level chunks.

Layout of the 2026 regulations (one PDF per section, see pitwall.ingest.sections):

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
# Governance annotations, elision markers and notes on where a rule went carry no regulatory
# content. Neither does "• None" under a year with no approved changes.
_NOISE = re.compile(
    r"^(\[?(Advisory Committee|Governance):.*|[.…]*/[.…]+/?|•?\s*None"
    r"|\[([Mm]oved to|now covered by) [^\]]+\]|Removed from \d{4} regs"
    r"|\[Article [^\]]+ will be entirely replaced [^\]]+\]|\[[^\]]+ to be reviewed\]"
    r"|[A-F]\d+(\.\d+)+ \[Replaced by Art[^\]]+\])$"
)

_ARTICLE_ID = r"[A-F]\d+(?:\.\d+){1,3}"
_ID_LINE = re.compile(rf"^(?P<id>{_ARTICLE_ID})(?:\s+(?P<rest>.*))?$")
_TOP_LINE = re.compile(r"^ARTICLE (?P<id>[A-F]\d+) ?:\s*(?P<title>.+)$")
_APPENDIX_LINE = re.compile(r"^APPENDIX (?P<id>[A-F]\d+) ?:\s*(?P<title>.+)$")
_YEAR_LINE = re.compile(
    r"^(?:Changes (?:Approved )?for (?P<year>\d{4})"
    r"|Approved Changes for .* from 1 January (?P<from>\d{4}) onwards)$"
)
_LATER_YEARS = re.compile(r"(?:SUBSEQUENT|FUTURE) YEARS", re.IGNORECASE)
_PART_LINE = re.compile(r"^PART [A-Z]+:\s*.+$")
# Not “PU-CE” in Table 1 ...": a wrapped line of the definition above it.
_DEFINITION_LINE = re.compile(r"^[“\"](?P<term>[^”\"]{1,80})[”\"](?! in )")
_TOPIC_LINE = re.compile(r"^\d+\.\d+ (?P<title>[A-Z].{3,80})$")
_NOT_A_TITLE = re.compile(r"\b(?:must|shall|may|will|if|is)\b|^The following\b|[.:;,-]$")
_TOC_TAIL = re.compile(r"\s\d{1,3}$")  # contents entries end with a page number
_TABLE_CELLS = {"Yes", "No", "N/A", "-", "X"}


# Gaps left where a struck-out word was removed: "Article C5. 17.7", "C5.13. 7", "Appendix A 6",
# "during any LTCS , any", "fundamental value s".
_SPLIT_LETTER = re.compile(r"\b((?:Article|APPENDIX|Appendix) [A-F]) (?=\d)")
_SPLIT_PLURAL = re.compile(r"(?<=[a-z]{3}) s(?= [a-z])")
_SPLIT_ID = re.compile(r"\b([A-F]\d{1,2}(?:\.\d{1,2})?)\. (?=\d)")
_SPACE_BEFORE_PUNCTUATION = re.compile(r"(?<=[\w,]) (?=[,;.)](?:\W|$))")
_SPACE_AFTER_QUOTE = re.compile(r"(?<=“) ")
_LEFT_OVER = re.compile(r"^[.,;)](?=\W|$)")  # the end of a sentence, alone on a line
_SPACED_OUT = re.compile(r"\b(?:[^\W\d_] ){4,}[^\W\d_]\b")  # "C u r v a t u r e"
_BLANKS = re.compile(r"(?:[.…]\s?){6,}")  # to be filled in, on a form


def _clean(line: str) -> str:
    line = re.sub(r"\s+", " ", line.replace("\N{NO-BREAK SPACE}", " ")).strip()
    line = _SPACED_OUT.sub(lambda word: word.group().replace(" ", ""), line)
    line = _SPLIT_PLURAL.sub("s", _SPLIT_LETTER.sub(r"\1", _BLANKS.sub("… ", line).strip()))
    line = _SPACE_AFTER_QUOTE.sub("", _SPLIT_ID.sub(r"\1.", line))
    return _SPACE_BEFORE_PUNCTUATION.sub("", line).replace(",.", ".")


# --- tables (Markdown rows from pitwall.ingest.layout) ------------------------


def is_table_row(line: str) -> bool:
    return line.startswith("| ")


def is_table_rule(line: str) -> bool:
    return line.startswith("|---")


def cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip().removeprefix("|").removesuffix("|").split("|")]


def table_heading(lines: list[str]) -> list[str]:
    """The heading and rule lines of the table that `lines` ends in the middle of, if any."""
    i = len(lines)
    while i and (is_table_row(lines[i - 1]) or is_table_rule(lines[i - 1])):
        i -= 1
        if is_table_rule(lines[i]):
            return lines[i - 1 : i + 1] if i else []
    return []


def spell_out_tables(text: str) -> str:
    """Table rows with each value next to its column name, so nobody has to count columns:
    "| Intermediate Tyres | 5 | 6 |" -> "| Intermediate Tyres | Standard: 5 | Alternative: 6 |"."""
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        heading = table_heading(lines[:i]) if is_table_row(line) else []
        if heading:
            pairs = zip(cells(heading[0]), cells(line), strict=False)
            filled = [f"{name}: {value}" if name else value for name, value in pairs if value]
            out.append(f"| {' | '.join(filled)} |")
        elif not (is_table_rule(line) or is_table_rule("".join(lines[i + 1 : i + 2]))):
            out.append(line)
    return "\n".join(out)


def without_table_marks(text: str) -> str:
    """For previews: a table's cells as running text, without bars and rules."""
    lines = (line for line in text.split("\n") if not is_table_rule(line))
    return "\n".join(
        ", ".join(filter(None, cells(line))) if is_table_row(line) else line for line in lines
    )


def join_parts(texts: list[str]) -> str:
    """Put an article that was split for retrieval back together. A part that starts inside a
    table repeats the column headings; the whole article shows them once."""
    lines: list[str] = []
    for text in texts:
        new = text.split("\n")
        heading = table_heading(lines)
        if heading and new[: len(heading)] == heading:
            new = new[len(heading) :]
        lines += new
    return "\n".join(lines)


def strip_page_header(text: str) -> list[str]:
    """Return the page's content lines: header band, blanks and noise removed."""
    lines = [_clean(raw) for raw in text.splitlines()]
    i = 0
    while i < len(lines) and (not lines[i] or any(p.match(lines[i]) for p in _HEADER_PATTERNS)):
        i += 1
    out: list[str] = []
    for line in lines[i:]:
        if not line or _NOISE.match(line):
            continue
        if out and _LEFT_OVER.match(line):
            out[-1] += line
        else:
            out.append(line)
    return out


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
        and not _NOT_A_TITLE.search(rest)
    )


def article_heading(line: str) -> tuple[str, str] | None:
    """'B1.7.4 Changes Of Driver' -> the number and the title. None for any other line."""
    match = _ID_LINE.match(_clean(line))
    if match is None or not _looks_like_title(match["rest"]):
        return None
    return match["id"], match["rest"]


def looks_like_article_start(rest: str | None) -> bool:
    """Does the text after an id read like the start of an article?

    Rejects wrapped cross-references ("B5.9 will be followed.", "C3.10.10 (p), and")
    which continue a sentence in lowercase or with punctuation, and summary-table
    rows ("C13.4.2 Fuel Tank Side No Yes Yes Yes No").
    """
    if not rest:
        return True
    if not (rest[0].isupper() or rest[0] in '“"' or re.match(r"\d{4} [A-Z]", rest)):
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
        self.mode = "body"  # body | future | appendix
        self.letter = ""
        self.top_label: str | None = None
        self.prev: tuple[int, ...] | None = None
        self.stack: list[tuple[tuple[int, ...], str, str]] = []  # (id, label, title)
        self.appendix_num = 0
        self.appendix_label: str | None = None
        self.definitions: str | None = None  # appendix whose defined terms are being read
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
        if self.current and (is_table_row(line) or is_table_rule(line)):
            # A table that runs on to a new page repeats its column headings; keep the first.
            if line not in table_heading(self.current.lines) and not self._row_article(page, line):
                self.current.add(page, line)
            return
        for handler in (
            self._rest_of_title,
            self._appendix,
            self._top,
            self._year,
            self._article,
            self._definition,
        ):
            if handler(page, line):
                return
        if self.current is None:
            self._open(_Section(article_id="front matter", title=None, heading_path=[]))
        if self.mode == "future" and self.year is None:
            return  # how that appendix marks its edits, before the first year
        self.current.add(page, line)

    def _rest_of_title(self, page: int, line: str) -> bool:
        """A long title goes on in the next line: "... FUEL AND OIL FOR", "2026-2030"."""
        new = self.current
        if not new or new.lines or not (new.title or "").endswith((" FOR", " OF", " AND")):
            return False
        new.title = f"{new.title} {line.strip()}"
        if self.appendix_label and new.article_id.startswith("Appendix"):
            self.appendix_label = f"APPENDIX {new.article_id.split()[1]}: {new.title}"
        return True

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
            self.top_label, self.stack = None, []
            self.definitions = article_id if "DEFINITIONS" in title.upper() else None
            self._open(_Section(article_id, title, self._path(), applies_from=self.year))
            return True
        self.appendix_num = num
        self.appendix_label = f"APPENDIX {app_id}: {title}"
        self.definitions = article_id if "DEFINITIONS" in title.upper() else None
        self.top_label, self.prev, self.stack, self.year, self.part_label = (
            None,
            None,
            [],
            None,
            None,
        )
        self.mode = "future" if _LATER_YEARS.search(title) else "appendix"
        self._open(_Section(article_id, title, []))
        return True

    def _top(self, page: int, line: str) -> bool:
        m = _TOP_LINE.match(line)
        if not m or self.mode not in ("body", "future") or _is_toc_entry(m["title"]):
            return False
        self.letter = m["id"][0]
        self.definitions = None
        self.top_label = f"ARTICLE {m['id']}: {m['title']}"
        self.prev, self.stack = _id_tuple(m["id"]), []
        self._open(_Section(m["id"], m["title"], self._path()[:-1], applies_from=self.year))
        return True

    def _year(self, page: int, line: str) -> bool:
        m = _YEAR_LINE.match(line)
        if not m or self.mode != "future":
            return False
        self.year, self.definitions = int(m["year"] or m["from"]), None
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

    def _row_article(self, page: int, line: str) -> bool:
        """A table row that is an article of its own ("| C3.16.1 Nose | ... |") gets its own
        section, under the table's column headings, so it can be cited exactly."""
        assert self.current is not None
        m = _ID_LINE.match(next(filter(None, cells(line)), ""))
        if not m or not _looks_like_title(m["rest"]) or self.mode != "body" or not self.prev:
            return False
        new = _id_tuple(m["id"])
        if m["id"][0] != self.letter or not plausible_next(self.prev, new):
            return False
        heading = table_heading(self.current.lines)
        if self.current.lines[-len(heading) :] == heading:  # no rows yet: the headings move
            del self.current.lines[-len(heading) :]
            del self.current.pages[-len(heading) :]
        section = self._open(_Section(m["id"], m["rest"], self._path()))
        for text in (*heading, line):
            section.add(page, text)
        self.prev = new
        return True

    def _definition(self, page: int, line: str) -> bool:
        if self.definitions is None:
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
                self.definitions,
                term,
                self._path(self.part_label),
                applies_from=self.year,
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


def _starts_a_topic(line: str) -> bool:
    """A heading inside an appendix: "1.4 Power unit maximum supply price"."""
    found = _TOPIC_LINE.match(line)
    return bool(found) and _looks_like_title(found["title"])


def _split(lines: list[str], pages: list[int], max_chars: int) -> list[tuple[list[str], list[int]]]:
    """Text too long to search as one, in parts. A new topic gets a part of its own, unless there
    is little before it: at the end of twenty lines about something else it isn't found."""
    parts: list[tuple[list[str], list[int]]] = [([], [])]
    size = 0
    long = sum(len(line) + 1 for line in lines) > max_chars
    for line, page in zip(lines, pages, strict=True):
        new_topic = long and size > max_chars // 10 and _starts_a_topic(line)
        if parts[-1][0] and (new_topic or size + len(line) + 1 > max_chars):
            heading = table_heading(parts[-1][0]) if is_table_row(line) else []
            parts.append((list(heading), [page] * len(heading)))
            size = sum(len(h) + 1 for h in heading)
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
    said: set[tuple[str, str]] = set()
    for s in parser.sections:
        if not s.has_body:
            continue
        base = f"{doc.key}:{s.article_id}"
        if s.applies_from:
            base += f"@{s.applies_from}"
        if s.key_suffix:
            base += f":{_slug(s.key_suffix)}"
        if (base, " ".join(s.lines)) in said:  # printed twice
            continue
        said.add((base, " ".join(s.lines)))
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
