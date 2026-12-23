"""What a regulation page says, read from how the PDF draws and tags it.

Plain text extraction loses three things that change the meaning of the rules:

- Struck-out text. The FIA publishes with its edits showing: a deleted rule is still on the page
  with a line through it. It is not a rule any more, so it is kept apart from the rules.
- Page furniture. Headers and footers are tagged as artifacts, and dropped.
- Tables. The tag tree says which text is in which cell. Tables come out as Markdown rows, so a
  number keeps its row and column names.
"""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field

from pypdf import PageObject, PdfReader
from pypdf.generic import ContentStream, NameObject

_SHOW_TEXT = {b"Tj", b"TJ", b"'", b'"'}
_FILL = {b"f", b"F", b"f*", b"B", b"B*"}
_END_PATH = {b"n", b"S", b"s", b"b", b"b*"}

# A line through text: thinner than this, and this far above the baseline (in font sizes).
# Underlines sit below the baseline, table borders well away from it.
_STRIKE_MAX_HEIGHT = 1.5
_STRIKE_ABOVE_BASELINE = (0.12, 0.5)

# Wingdings ticks and crosses arrive as private-use characters.
_SYMBOLS = {"\uf0fb": "✗", "\uf0fc": "✓"}


@dataclass(frozen=True)
class Run:
    """One piece of text the page draws, in one style, at one place."""

    operations: tuple  # the text object (BT ... ET) that draws it
    x: float
    y: float
    size: float
    mcid: int | None  # marked-content id: links the text to the tag tree
    furniture: bool
    struck: bool = False


@dataclass(frozen=True)
class _Bar:
    x: float
    width: float
    y: float


def read_runs(stream: ContentStream) -> list[Run]:
    """Every run of text on the page, in reading order, with its struck-out flag."""
    runs: list[Run] = []
    bars: dict[int, list[_Bar]] = defaultdict(list)  # by whole-number height on the page
    marks: list[tuple[bool, int | None]] = []  # open tags: (is furniture, marked-content id)
    path: list[list[float]] = []
    start, x, y, size = 0, 0.0, 0.0, 0.0
    shown = False
    operations = stream.operations
    for i, (operands, op) in enumerate(operations):
        if op == b"re":
            path.append([float(v) for v in operands])
        elif op in _FILL:
            for left, bottom, width, height in path:
                if 0 < height < _STRIKE_MAX_HEIGHT and width > 1:
                    middle = bottom + height / 2
                    bars[int(middle)].append(_Bar(left, width, middle))
            path = []
        elif op in _END_PATH:
            path = []
        elif op in (b"BDC", b"BMC"):
            properties = operands[1] if len(operands) > 1 else None
            mcid = properties.get("/MCID") if hasattr(properties, "get") else None
            marks.append((operands[0] == "/Artifact", None if mcid is None else int(mcid)))
        elif op == b"EMC":
            if marks:
                marks.pop()
        elif op == b"BT":
            start, shown = i, False
        elif op == b"Tf":
            size = float(operands[1])
        elif op == b"Tm":
            x, y = float(operands[4]), float(operands[5])
        elif op in _SHOW_TEXT:
            shown = True
        elif op == b"ET" and shown:
            mcid = next((m for _, m in reversed(marks) if m is not None), None)
            furniture = any(is_artifact for is_artifact, _ in marks)
            runs.append(Run(tuple(operations[start : i + 1]), x, y, size, mcid, furniture))
    return [_with_strike(run, bars) for run in runs]


def _with_strike(run: Run, bars: dict[int, list[_Bar]]) -> Run:
    low, high = (run.y + f * run.size for f in _STRIKE_ABOVE_BASELINE)
    struck = any(
        low < bar.y < high and bar.x - 0.5 <= run.x < bar.x + bar.width - 0.5
        for level in range(int(low), int(high) + 1)
        for bar in bars.get(level, ())
    )
    return Run(run.operations, run.x, run.y, run.size, run.mcid, run.furniture, struck)


# --- tagged tables --------------------------------------------------------------------


@dataclass
class Cell:
    header: bool
    content: list[tuple[int, int]]  # (page index, marked-content id)
    text: str = ""
    x: float | None = None


@dataclass
class Table:
    rows: list[list[Cell]]
    header: list[str] = field(default_factory=list)  # as last printed, for rows on later pages


def _children(element) -> list:
    kids = element.get("/K")
    if kids is None:
        return []
    return list(kids) if isinstance(kids, list) else [kids]


def tagged_tables(reader: PdfReader) -> list[Table]:
    """Data tables from the PDF's tag tree. Tables used only for layout (boxes around notes,
    numbered lists) have no row of column headings and are left as ordinary text."""
    root = reader.trailer["/Root"].get("/StructTreeRoot")
    if root is None:
        return []
    page_index = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages)}

    def walk(element, tag: str) -> Iterator:
        for child in _children(element):
            child = child.get_object()
            if not hasattr(child, "get"):
                continue
            if child.get("/S") == tag:
                yield child
            else:
                yield from walk(child, tag)

    def content(element, page: int | None) -> Iterator[tuple[int, int]]:
        element = element.get_object()
        if isinstance(element, int):
            if page is not None:
                yield page, int(element)
            return
        if "/Pg" in element:
            page = page_index.get(element.raw_get("/Pg").idnum, page)
        if element.get("/MCID") is not None:
            if page is not None:
                yield page, int(element["/MCID"])
            return
        for child in _children(element):
            yield from content(child, page)

    tables = []
    for element in walk(root.get_object(), "/Table"):
        rows = [
            [
                Cell(header=cell.get("/S") == "/TH", content=list(content(cell, None)))
                for cell in (c.get_object() for c in _children(row))
                if hasattr(cell, "get")
            ]
            for row in walk(element, "/TR")
        ]
        tables.append(Table([row for row in rows if row]))
    return tables


def _is_heading(row: list[Cell], leading: bool = False) -> bool:
    """A row of column names: every cell tagged as a heading or, in the first rows of a table,
    nothing in the first column (the corner above the row names)."""
    filled = [c for c in row if c.text]
    if leading and filled and row[0].header and not row[0].text:
        return True
    return len(filled) >= 2 and all(c.header for c in filled)


def is_data_table(table: Table) -> bool:
    width = max((len(row) for row in table.rows), default=0)
    filled = [row for row in table.rows if any(c.text for c in row)]
    if width < 2 or len(filled) < 3:
        return False
    return _is_heading(filled[0], leading=True)


def _join_split_rows(rows: list[list[Cell]]) -> list[list[Cell]]:
    """A row cut by a page break is tagged as two. The second half has only the cells that ran
    over, so its cells are matched to the row above by their position across the page."""
    out: list[list[Cell]] = []
    for row in rows:
        rest = [c for c in row if c.text]
        cut = (
            out
            and rest
            and sum(not c.content for c in row) > len(row) / 2
            and not _is_heading(row)
            and min(p for c in rest for p, _ in c.content)
            > max((p for c in out[-1] for p, _ in c.content), default=0)
        )
        if not cut:
            out.append(row)
            continue
        above = [c for c in out[-1] if c.x is not None]
        for cell in rest:
            whole = min(above, key=lambda c: abs(c.x - cell.x))
            whole.text = f"{whole.text} {cell.text}".strip()
            whole.content += cell.content
    return out


def _headings(rows: list[list[Cell]]) -> tuple[list[str], list[str], int]:
    """(lines printed above the table, column headings, rows used up). A heading that spans
    several columns has the names of those columns in the row below it."""
    first = rows[0]
    if len(rows) > 1:
        below = [c for c in rows[1] if c.text]
        spans = len(first) - 1 + len(below) == len(rows[1]) and len(first) < len(rows[1])
        if spans and _is_heading(rows[1], leading=True) and any(c.text for c in first):
            middle = sum(c.x or 0.0 for c in below) / len(below)
            wide = min((c for c in first if c.text), key=lambda c: abs((c.x or 0.0) - middle))
            alone = sum(bool(c.text) for c in first) == 1
            names = [c.text for c in below]
            if not alone:
                names[0] = f"{wide.text} {names[0]}"
            titles: list[str] = []
            for cell in first:
                titles += names if cell is wide else [cell.text]
            return ([wide.text] if alone else []), titles, 2
    if _is_heading(first, leading=True):
        return [], [c.text for c in first], 1
    return [], [], 0


def _line(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def table_lines(table: Table, rows: list[list[Cell]]) -> list[str]:
    """Markdown for the table's rows on one page. Headings come from the page itself, or from
    the previous page when the table runs on without repeating them."""
    above, titles, used = _headings(rows)
    if titles:
        table.header = titles
    width = max([len(table.header), *(len(row) for row in rows)])
    header = table.header + [""] * (width - len(table.header))
    lines = [*above, _line(header), "|" + "---|" * width]
    for row in rows[used:]:
        cells = [c.text for c in row]
        if any(cells) and cells != titles:
            lines.append(_line(cells + [""] * (width - len(cells))))
    return lines


# --- pages ----------------------------------------------------------------------------


class _PageText:
    """Extracts the text of chosen runs, using the page's own fonts."""

    def __init__(self, reader: PdfReader, page: PageObject) -> None:
        self.reader, self.page = reader, page
        contents = page.get("/Contents")
        self.runs: list[Run] = []
        if contents is not None:
            # "bytes": keep strings undecoded, as the text extractor expects them
            self.runs = read_runs(ContentStream(contents, reader, "bytes"))

    def of(self, runs: list[Run]) -> str:
        if not runs:
            return ""
        stream = ContentStream(None, self.reader, "bytes")
        # q ... Q: letter spacing set for one run must not carry over to the next
        stream.operations = [op for run in runs for op in (([], b"q"), *run.operations, ([], b"Q"))]
        original = self.page.raw_get("/Contents")
        self.page[NameObject("/Contents")] = stream
        try:
            return self.page.extract_text() or ""
        finally:
            self.page[NameObject("/Contents")] = original


def page_texts(reader: PdfReader) -> list[str]:
    """The text of every page: rules only, tables as Markdown."""
    return [rules for rules, _ in rules_and_struck(reader)]


def rules_and_struck(reader: PdfReader) -> list[tuple[str, str]]:
    """For every page: its rules, tables as Markdown, and the text it shows crossed out."""
    pages = [_PageText(reader, page) for page in reader.pages]
    kept = [[r for r in page.runs if not (r.furniture or r.struck)] for page in pages]

    by_mark: list[dict[int, list[Run]]] = []
    for runs in kept:
        marks: dict[int, list[Run]] = defaultdict(list)
        for run in runs:
            if run.mcid is not None:
                marks[run.mcid].append(run)
        by_mark.append(marks)

    # (page, marked-content id) -> the table it belongs to, for the data tables
    owner: dict[tuple[int, int], Table] = {}
    on_page: dict[tuple[int, int], list[list[Cell]]] = defaultdict(list)  # (page, table id)
    for table in tagged_tables(reader):
        if max(len(row) for row in table.rows) < 2:
            continue
        for row in table.rows:
            for cell in row:
                _fill(cell, pages, by_mark)
        if not is_data_table(table):
            continue
        table.rows = _join_split_rows(table.rows)
        for row in table.rows:
            marks = [mark for cell in row for mark in cell.content]
            owner.update(dict.fromkeys(marks, table))
            if marks:
                on_page[min(p for p, _ in marks), id(table)].append(row)

    texts = []
    for number, (page, runs) in enumerate(zip(pages, kept, strict=True)):
        parts: list[str] = []
        plain: list[Run] = []
        done: set[int] = set()
        for run in runs:
            table = owner.get((number, run.mcid)) if run.mcid is not None else None
            if table is None:
                plain.append(run)
            elif id(table) not in done:
                done.add(id(table))
                parts.append(page.of(plain))
                plain = []
                if rows := on_page.get((number, id(table))):
                    parts.append("\n".join(table_lines(table, rows)))
        parts.append(page.of(plain))
        struck = page.of([r for r in page.runs if r.struck and not r.furniture])
        texts.append(("\n".join(p for p in parts if p), struck))
    return texts


def _fill(cell: Cell, pages: list[_PageText], by_mark: list[dict[int, list[Run]]]) -> None:
    pieces = []
    for number in dict.fromkeys(p for p, _ in cell.content):
        runs = [r for p, m in cell.content if p == number for r in by_mark[p].get(m, ())]
        pieces.append(pages[number].of(runs))
        if runs and cell.x is None:
            cell.x = min(r.x for r in runs)
    text = " ".join(pieces).replace("|", "/")
    for private, symbol in _SYMBOLS.items():
        text = text.replace(private, symbol)
    cell.text = " ".join(text.split())
