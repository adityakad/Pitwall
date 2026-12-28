"""What a regulation page says, read from how the PDF draws and tags it.

Plain text extraction loses three things that change the meaning of the rules:

- Struck-out text. The FIA publishes with its edits showing: a deleted rule is still on the page
  with a line through it. It is not a rule any more, so it is kept apart from the rules.
- Page furniture. Headers and footers are tagged as artifacts, and dropped.
- Tables. The tag tree says which text is in which cell, and the borders which columns a merged
  cell covers. Tables come out as Markdown rows, so a number keeps its row and column names.

A file without tags is read from its drawing alone: what stands in the same place on most pages
is furniture, and the borders make the tables.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from itertools import count, groupby, pairwise
from typing import NamedTuple

from pypdf import PageObject, PdfReader
from pypdf.generic import ArrayObject, ByteStringObject, ContentStream, FloatObject, NameObject

_SHOW_TEXT = {b"Tj", b"TJ", b"'", b'"'}
_FILL = {b"f", b"F", b"f*", b"B", b"B*"}
_END_PATH = {b"n", b"S", b"s", b"b", b"b*"}
_TAGS = {b"BDC", b"BMC", b"EMC"}

# A line through text: thinner than this, and this far above the baseline (in font sizes).
# Underlines sit below the baseline, table borders well away from it.
_STRIKE_MAX_HEIGHT = 1.5
_STRIKE_ABOVE_BASELINE = (0.12, 0.5)

# Table borders are drawn as filled boxes this thin, in pieces that nearly touch.
_BORDER_MAX_WIDTH = 3.2
_BORDER_GAP = 5.0

# Wingdings ticks and crosses arrive as private-use characters.
_SYMBOLS = {"\uf0fb": "✗", "\uf0fc": "✓"}
# Two letters drawn as one shape: "ﬁve" is "five".
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})
# One file calls its "ff" shape an opening quote ("different" is "di" + quote + "erent"). A quote
# never opens straight after a letter.
# Another calls it "a" in its headings: "affecting" is "aaecting".
_FF_MISNAMED = re.compile("(?<=[A-Za-z])\N{LEFT SINGLE QUOTATION MARK}|(?<=\\ba)a(?=ect)")

_WRAP = "\ue000"  # where the text of a table cell goes on in the next line

Matrix = tuple[float, float, float, float, float, float]
_IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _times(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    g, h, i, j, k, m5 = n
    return (a * g + b * i, a * h + b * j, c * g + d * i, c * h + d * j, e * g + f * i + k,
            e * h + f * j + m5)  # fmt: skip


@dataclass(frozen=True)
class _TextState:
    """What the text operators before a piece of text have set."""

    font: object = None
    size: float = 0.0
    char_space: float = 0.0
    word_space: float = 0.0
    scale: float = 100.0
    leading: float = 0.0

    def operations(self) -> list[tuple]:
        """The same settings as operators, where they differ from a new page's."""
        out = []
        if self.font is not None:
            out.append(([self.font, FloatObject(self.size)], b"Tf"))
        for value, start, operator in (
            (self.char_space, 0.0, b"Tc"),
            (self.word_space, 0.0, b"Tw"),
            (self.scale, 100.0, b"Tz"),
            (self.leading, 0.0, b"TL"),
        ):
            if value != start:
                out.append(([FloatObject(value)], operator))
        return out


@dataclass(frozen=True)
class _Block:
    """A text object (BT ... ET), with the settings it starts from."""

    operations: tuple
    before: tuple


@dataclass(frozen=True)
class Run:
    """One piece of text the page draws, at one place, all of it struck out or none of it.
    One drawing operation can hold several: a deleted word with the word that replaced it."""

    block: _Block
    operation: int  # which of the block's operations draws it
    x: float
    y: float
    size: float
    mcid: int | None  # marked-content id: links the text to the tag tree
    furniture: bool
    struck: bool = False
    part: tuple | None = None  # what to draw instead, when it is only part of that operation


class Box(NamedTuple):
    """A filled rectangle: a line through or under text, a border, a background."""

    x: float
    y: float
    width: float
    height: float


def _box(points: list[tuple[float, float] | None]) -> Box | None:
    """The rectangle an outline draws. None for any other shape (None in it is a curve)."""
    if len(points) < 4 or None in points:
        return None
    xs, ys = zip(*points, strict=True)
    left, right, bottom, top = min(xs), max(xs), min(ys), max(ys)
    corners = all(
        min(x - left, right - x) < 0.1 and min(y - bottom, top - y) < 0.1 for x, y in points
    )
    return Box(left, bottom, right - left, top - bottom) if corners else None


@dataclass(frozen=True)
class _Bar:
    x: float
    width: float
    y: float


class _Fonts:
    """How wide a page's characters are, to know where each one stands."""

    def __init__(self, page: PageObject | None) -> None:
        resources = page.get("/Resources") if page is not None else None
        fonts = resources.get_object().get("/Font") if resources is not None else None
        self.fonts = fonts.get_object() if fonts is not None else {}
        self._widths: dict[str, tuple[int, dict[int, float], float]] = {}

    def _load(self, name) -> tuple[int, dict[int, float], float]:
        """(bytes in a character's code, width by code, width of the rest), in 1/1000 of size"""
        font = self.fonts.get(name)
        if font is None:
            return 1, {}, 500.0
        font = font.get_object()
        if font.get("/Subtype") != "/Type0":
            widths = font.get("/Widths")
            values = [float(w.get_object()) for w in widths.get_object()] if widths else []
            return 1, dict(enumerate(values, int(font.get("/FirstChar", 0)))), 500.0
        inner = font["/DescendantFonts"].get_object()[0].get_object()
        table: dict[int, float] = {}
        entries = [e.get_object() for e in inner["/W"].get_object()] if "/W" in inner else []
        while entries:
            first, second = int(entries.pop(0)), entries.pop(0)
            if isinstance(second, list):  # 12 [500 600]: codes 12 and 13
                table.update(enumerate((float(w.get_object()) for w in second), first))
            else:  # 12 20 500: codes 12 to 20
                table.update(dict.fromkeys(range(first, int(second) + 1), float(entries.pop(0))))
        return 2, table, float(inner.get("/DW", 1000))

    def characters(self, text: bytes, state: _TextState) -> Iterator[tuple[bytes, float]]:
        """Each character's code, with how far it moves the next one."""
        if state.font not in self._widths:
            self._widths[state.font] = self._load(state.font)
        length, widths, other = self._widths[state.font]
        for i in range(0, len(text), length):
            code = text[i : i + length]
            step = widths.get(int.from_bytes(code, "big"), other) / 1000 * state.size
            step += state.char_space + (state.word_space if code == b" " else 0.0)
            yield code, step * state.scale / 100


def _as_bytes(text) -> bytes:
    return text if isinstance(text, bytes) else str(text).encode("latin-1", "replace")


@dataclass
class _Shown:
    """A drawing operation, with where each of its characters starts."""

    run: Run
    pieces: list  # (code or None for a gap, how far it moves the next one, its x on the page)
    unit: float  # what a gap of 1/1000 moves

    def runs(self, bars: dict[int, list[_Bar]]) -> Iterator[Run]:
        """The operation cut where a line through its text begins and ends."""
        low, high = (self.run.y + f * self.run.size for f in _STRIKE_ABOVE_BASELINE)
        lines = [
            bar
            for level in range(int(low), int(high) + 1)
            for bar in bars.get(level, ())
            if low < bar.y < high
        ]
        struck = [
            None if code is None else any(b.x - 0.5 <= at < b.x + b.width - 0.5 for b in lines)
            for code, _, at in self.pieces
        ]
        states = [s for s in struck if s is not None]
        if len(set(states)) < 2:
            yield replace(self.run, struck=bool(states and states[0]))
            return
        spans, current = [], None  # neighbours in the same state; a gap goes with what follows
        for i, state in enumerate(struck):
            if state is not None and state != current:
                spans.append([state, i, i])
                current = state
            if spans:
                spans[-1][2] = i + 1
        for state, first, last in spans:
            yield replace(self.run, struck=state, x=self.pieces[first][2],
                          part=self._only(first, last))  # fmt: skip

    def _only(self, first: int, last: int) -> tuple:
        """This operation with just these characters, the others left as empty space."""
        content = ArrayObject()
        for i, (code, step, _) in enumerate(self.pieces):
            if code is not None and first <= i < last:
                content.append(ByteStringObject(code))
            else:
                content.append(FloatObject(-step / self.unit if self.unit else 0))
        return [content], b"TJ"


def _on_page(x: float, y: float, m: Matrix) -> tuple[float, float]:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def read_drawing(
    stream: ContentStream, page: PageObject | None = None
) -> tuple[list[Run], list[Box]]:
    """Every run of text on the page, in reading order, with its struck-out flag, and every
    filled rectangle."""
    fonts = _Fonts(page)
    shown: list[_Shown] = []
    bars: dict[int, list[_Bar]] = defaultdict(list)  # by whole-number height on the page
    marks: list[tuple[bool, int | None]] = []  # open tags: (is furniture, marked-content id)
    path: list[list] = []  # outlines: their corners on the page, None for a curve
    boxes: list[Box] = []
    saved: list[tuple[Matrix, _TextState]] = []
    onto_page, state = _IDENTITY, _TextState()
    line = text = _IDENTITY  # where the current line starts, and where the next character goes
    start, before, waiting = 0, (), []
    operations = stream.operations
    for i, (operands, op) in enumerate(operations):
        if op == b"q":
            saved.append((onto_page, state))
        elif op == b"Q":
            onto_page, state = saved.pop() if saved else (onto_page, state)
        elif op == b"cm":
            onto_page = _times(tuple(float(v) for v in operands), onto_page)
        elif op == b"re":
            x, y, width, height = (float(v) for v in operands)
            corners = ((x, y), (x + width, y), (x + width, y + height), (x, y + height))
            path.append([_on_page(*corner, onto_page) for corner in corners])
        elif op == b"m":
            path.append([_on_page(float(operands[0]), float(operands[1]), onto_page)])
        elif op == b"l" and path:
            path[-1].append(_on_page(float(operands[0]), float(operands[1]), onto_page))
        elif op in (b"c", b"v", b"y") and path:
            path[-1].append(None)
        elif op in _FILL:
            for box in filter(None, map(_box, path)):
                boxes.append(box)
                if 0 < box.height < _STRIKE_MAX_HEIGHT and box.width > 1:
                    middle = box.y + box.height / 2
                    bars[int(middle)].append(_Bar(box.x, box.width, middle))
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
            line = text = _IDENTITY
            start, waiting = i, []
            place = [([FloatObject(v) for v in onto_page], b"cm")] * (onto_page != _IDENTITY)
            before = (*place, *state.operations())
        elif op == b"Tf":
            state = replace(state, font=operands[0], size=float(operands[1]))
        elif op == b"Tc":
            state = replace(state, char_space=float(operands[0]))
        elif op == b"Tw":
            state = replace(state, word_space=float(operands[0]))
        elif op == b"Tz":
            state = replace(state, scale=float(operands[0]))
        elif op == b"TL":
            state = replace(state, leading=float(operands[0]))
        elif op == b"Tm":
            line = text = tuple(float(v) for v in operands)
        elif op in (b"Td", b"TD"):
            x, y = (float(v) for v in operands)
            if op == b"TD":
                state = replace(state, leading=-y)
            line = text = _times((1, 0, 0, 1, x, y), line)
        elif op == b"T*":
            line = text = _times((1, 0, 0, 1, 0, -state.leading), line)
        elif op in _SHOW_TEXT:
            if op in (b"'", b'"'):
                line = text = _times((1, 0, 0, 1, 0, -state.leading), line)
            if op == b'"':
                state = replace(state, word_space=float(operands[0]), char_space=float(operands[1]))
            placed = _times(text, onto_page)
            unit = state.size / 1000 * state.scale / 100
            pieces, at = [], 0.0
            for item in operands[0] if op == b"TJ" else [operands[-1]]:
                if isinstance(item, (int, float)):
                    pieces.append((None, -float(item) * unit, 0.0))
                    at -= float(item) * unit
                    continue
                for code, step in fonts.characters(_as_bytes(item), state):
                    pieces.append((code, step, placed[4] + at * placed[0]))
                    at += step
            text = _times((1, 0, 0, 1, at, 0), text)
            waiting.append((i - start, placed, state.size * abs(placed[3]), pieces, unit,
                            next((m for _, m in reversed(marks) if m is not None), None),
                            any(is_artifact for is_artifact, _ in marks)))  # fmt: skip
        elif op == b"ET" and waiting:
            block = _Block(tuple(operations[start : i + 1]), before)
            for n, placed, size, pieces, unit, mcid, furniture in waiting:
                run = Run(block, n, placed[4], placed[5], size, mcid, furniture)
                shown.append(_Shown(run, pieces, unit))
            waiting = []
    return [run for show in shown for run in show.runs(bars)], boxes


# --- borders --------------------------------------------------------------------------


def _levels(values: Iterable[float], gap: float) -> list[float]:
    """The distinct places among values: those closer together than the gap are one."""
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] > gap:
            out.append(value)
    return out


class _Upright(NamedTuple):
    """A vertical border, from one height on the page to another."""

    x: float
    low: float
    high: float


class _Borders:
    """The table borders drawn on a page."""

    def __init__(self, boxes: list[Box]) -> None:
        thin = _BORDER_MAX_WIDTH
        pieces = sorted(
            (_Upright(b.x, b.y, b.y + b.height) for b in boxes if b.width < thin < b.height),
            key=lambda u: (round(u.x), u.low),
        )
        self.uprights: list[_Upright] = []
        for piece in pieces:  # drawn row by row: join the pieces of one line
            last = self.uprights[-1] if self.uprights else None
            follows = last and last.low <= piece.low < last.high + _BORDER_GAP
            if last and follows and abs(piece.x - last.x) < 2:
                self.uprights[-1] = _Upright(last.x, last.low, max(last.high, piece.high))
            else:
                self.uprights.append(piece)
        self.level = [b for b in boxes if b.height < thin < b.width]

    def around(self, x: float, y: float) -> tuple[float, float] | None:
        """The borders to the left and to the right of a place, where both are drawn."""
        crossing = [u.x for u in self.uprights if u.low - 1 < y < u.high + 1]
        left = [u for u in crossing if u <= x + 1]
        right = [u for u in crossing if u > x + 1]
        return (max(left), min(right)) if left and right else None

    def grids(self) -> Iterator[tuple[list[_Upright], list[float]]]:
        """Each table's vertical borders with the heights of its horizontal ones, from the top.
        Tables that stand next to each other are one."""
        groups: list[list[_Upright]] = []
        for upright in sorted(self.uprights, key=lambda u: -u.high):
            if groups and upright.high > min(u.low for u in groups[-1]):
                groups[-1].append(upright)
            else:
                groups.append([upright])
        for group in groups:
            low, high = min(u.low for u in group), max(u.high for u in group)
            lines = [
                b.y
                for b in self.level
                if low - _BORDER_GAP < b.y < high + _BORDER_GAP
                and all(  # not a line under a word: that ends at no border
                    any(abs(end - u.x) < _BORDER_GAP for u in group) for end in (b.x, b.x + b.width)
                )
            ]
            rows = _levels(lines, _BORDER_GAP)[::-1]
            if len(rows) > 2 and len(_levels((u.x for u in group), _BORDER_GAP)) > 2:
                yield group, rows


# --- tables ---------------------------------------------------------------------------


@dataclass
class Cell:
    header: bool
    content: list[tuple[int, int]]  # (page index, marked-content id)
    text: str = ""
    x: float | None = None
    y: float | None = None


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


def _without_margin(row: list[Cell]) -> list[Cell]:
    """A bar in the margin marks an edited row, and some files tag it as a first, empty cell. It
    draws no text at all, not even the space other empty cells have."""
    first = row[0]
    bar = not first.header and first.content and first.x is None and len(row) > 1
    return row[1:] if bar else row


def _is_heading(row: list[Cell], leading: bool = False) -> bool:
    """A row of column names: every cell tagged as a heading or, in the first rows of a table,
    nothing in the first column (the corner above the row names)."""
    filled = [c for c in row if c.text]
    if leading and filled and row[0].header and not row[0].text:
        return True
    return len(filled) >= 2 and all(c.header for c in filled)


_NUMBER = re.compile("[\\d.,'\N{RIGHT SINGLE QUOTATION MARK}%\\s]+")  # "215,000", "215'000"


def _names_over_values(rows: list[list[Cell]]) -> bool:
    """One row of names over one row of numbers, perhaps below a title. Marks the names as the
    headings they are: small tables are often tagged without any."""
    while len(rows) > 2 and sum(bool(c.text) for c in rows[0]) == 1:
        rows = rows[1:]
    if len(rows) != 2 or len(rows[0]) != len(rows[1]) or len(rows[0]) < 3:
        return False
    names, values = rows
    numbers = sum(bool(_NUMBER.fullmatch(c.text)) for c in values)
    if not all(c.text for c in names + values) or numbers < len(values) - 2 or numbers < 2:
        return False
    for cell in names:
        cell.header = True
    return True


def is_data_table(table: Table) -> bool:
    width = max((len(row) for row in table.rows), default=0)
    filled = [row for row in table.rows if any(c.text for c in row)]
    if width < 2 or len(filled) < 2:
        return False
    return (len(filled) > 2 and _is_heading(filled[0], leading=True)) or _names_over_values(filled)


def _runs_on(table: Table, last: Table | None) -> bool:
    """The rest of the table before it, tagged as a table of its own on the next page, with no
    column names to say what its numbers are."""
    if last is None or not table.rows or not last.rows:
        return False
    pages = [{p for row in t.rows for cell in row for p, _ in cell.content} for t in (last, table)]
    return (
        all(pages)
        and min(pages[1]) == max(pages[0]) + 1
        and len(table.rows[0]) == len(last.rows[0])
        and not _is_heading(table.rows[0], leading=True)
    )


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


def _fill_merged_cells(table: Table, borders: list[_Borders]) -> None:
    """A merged cell is tagged once, so its row is short and the cells after it slip to the left.
    The borders show which columns it covers: it is repeated in each of them."""
    width = max(len(row) for row in table.rows)
    on_page: dict[int, list[int]] = defaultdict(list)  # as the headings are read: page by page
    for i, row in enumerate(table.rows):
        if first := [p for cell in row for p, _ in cell.content]:
            on_page[min(first)].append(i)
    short = [i for i, row in enumerate(table.rows) if len(row) < width and any(c.text for c in row)]
    neighbours = [pair for rows in on_page.values() for pair in pairwise(rows)]

    def are_headings(i: int) -> bool:
        """Two rows of headings that fit each other as they are."""
        return any(
            i in pair and _headings([table.rows[n] for n in pair])[2] == 2 for pair in neighbours
        )

    edges: dict[int, list[float]] = {}
    for number in {p for i in short for cell in table.rows[i] for p, _ in cell.content}:
        found = [
            edge
            for row in table.rows
            for cell in row
            if cell.x is not None and cell.content[0][0] == number
            for edge in borders[number].around(cell.x, cell.y) or ()
        ]
        edges[number] = _levels(found, _BORDER_GAP)
    for i in reversed(short):
        if are_headings(i):
            continue
        placed = [Cell(header=table.rows[i][0].header, content=[]) for _ in range(width)]
        understood, alone = True, sum(bool(c.text) for c in table.rows[i]) == 1
        for cell in table.rows[i]:
            if cell.x is None:
                understood &= not cell.text
                continue
            number = cell.content[0][0]
            around = borders[number].around(cell.x, cell.y)
            if around is None or len(edges[number]) != width + 1:
                understood = False
                break
            first, last = (
                min(range(width + 1), key=lambda n: abs(edges[number][n] - edge)) for edge in around
            )
            if alone and first == 0:  # a title, across the table
                understood = False
                break
            if placed[first].text and not cell.text:
                continue
            placed[first] = cell
            if last < width or first > 2:  # not the name of a group of rows, across the table
                placed[first + 1 : last] = [replace(cell, content=[])] * (last - first - 1)
        if understood:
            table.rows[i] = placed


def drawn_tables(number: int, page: "_PageText", marks: Iterator[int]) -> Iterator[Table]:
    """The tables of a page without tags: its text sorted into the cells the borders make. Each
    cell gets a mark of its own, as if it had been tagged."""
    for uprights, levels in page.borders.grids():
        rows = []
        for top, bottom in pairwise(levels):
            middle = (top + bottom) / 2
            edges = _levels((u.x for u in uprights if u.low < middle < u.high), _BORDER_GAP)
            row = []
            for left, right in pairwise(edges):
                mark = next(marks)
                for i, run in enumerate(page.runs):
                    if left - 1 <= run.x < right - 1 and bottom <= run.y < top:
                        page.runs[i] = replace(run, mcid=mark)
                row.append(Cell(header=not rows, content=[(number, mark)]))
            rows.append(row)
        if rows := [row for row in rows if row]:
            yield Table(rows)


def _headings(rows: list[list[Cell]]) -> tuple[list[str], list[str], int]:
    """(lines printed above the table, column headings, rows used up). A heading that spans
    several columns has the names of those columns in the row below it."""
    first = rows[0]
    if len(rows) > 1:
        below = [c for c in rows[1] if c.text]
        if sum(bool(c.text) for c in first) == 1 and _is_heading(rows[1]):  # a title
            return [c.text for c in first if c.text], [c.text for c in rows[1]], 2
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


def _drawing(runs: list[Run]) -> Iterator[tuple]:
    """A block's operations, drawing only these of its runs. The moves between them stay."""
    block = runs[0].block
    wanted = defaultdict(list)
    for run in runs:
        wanted[run.operation].append(run.part)
    yield from block.before
    for i, (operands, op) in enumerate(block.operations):
        if op not in _SHOW_TEXT:
            if op not in _TAGS:
                yield operands, op
        elif i in wanted:
            parts = wanted[i]
            yield (operands, op) if parts[0] is None else _merged(parts)


def _merged(parts: list[tuple]) -> tuple:
    """Several parts of one operation, drawn as one."""
    if len(parts) == 1:
        return parts[0]
    content = ArrayObject()
    for same_place in zip(*(operands[0] for operands, _ in parts), strict=True):
        drawn = next((p for p in same_place if isinstance(p, ByteStringObject)), same_place[0])
        content.append(drawn)
    return [content], b"TJ"


class _PageText:
    """Extracts the text of chosen runs, using the page's own fonts."""

    def __init__(self, reader: PdfReader, page: PageObject) -> None:
        self.reader, self.page = reader, page
        contents = page.get("/Contents")
        self.runs: list[Run] = []
        boxes: list[Box] = []
        if contents is not None:
            # "bytes": keep strings undecoded, as the text extractor expects them
            self.runs, boxes = read_drawing(ContentStream(contents, reader, "bytes"), page)
        self.borders = _Borders(boxes)

    def of(self, runs: list[Run]) -> str:
        if not runs:
            return ""
        stream = ContentStream(None, self.reader, "bytes")
        # q ... Q: letter spacing set for one run must not carry over to the next
        stream.operations = [
            op
            for _, of_block in groupby(runs, key=lambda r: id(r.block))
            for op in (([], b"q"), *_drawing(list(of_block)), ([], b"Q"))
        ]
        original = self.page.raw_get("/Contents")
        self.page[NameObject("/Contents")] = stream
        try:
            text = (self.page.extract_text() or "").translate(_LIGATURES)
            return _FF_MISNAMED.sub("ff", text)
        finally:
            self.page[NameObject("/Contents")] = original


def _mark_furniture(pages: list[_PageText]) -> None:
    """Without tags: a header or footer is what stands in the same place on most pages, and all
    that is above or below it (the page number is another one each time)."""

    def key(run: Run) -> tuple:
        operands, operator = run.block.operations[run.operation]
        return round(run.x), round(run.y), operator, str(operands)

    seen = Counter(k for page in pages for k in {key(run) for run in page.runs})
    same = [k[1] for k, n in seen.items() if n > len(pages) / 2]
    if len(pages) < 4 or not same:
        return
    middle = sum(float(v) for v in pages[0].page.mediabox[1::2]) / 2
    top = min((y for y in same if y > middle), default=float("inf"))
    bottom = max((y for y in same if y < middle), default=float("-inf"))
    for page in pages:
        page.runs = [replace(run, furniture=not bottom + 1 < run.y < top - 1) for run in page.runs]


def _mend_narrow_cells(texts: list[str]) -> list[str]:
    """A long word in a narrow column runs on in the next line without a hyphen: "Champions",
    "hip". The document's other text knows the whole word, and not one of its halves."""
    lines = [line for text in texts for line in text.split("\n") if _WRAP not in line]
    known = {w for line in lines for w in re.findall(r"\w+", line.lower()) if len(w) > 1} | {"a"}

    def mend(pair: re.Match) -> str:
        left, right = pair.groups()
        whole = left + right
        both = left.lower() in known and right.lower() in known
        joined = len(whole) > 4 and whole.lower() in known and not both
        joined |= left.endswith("ati") and right == "on"  # no word ends in "-ati"
        return whole if joined else f"{left} {right}"

    broken = re.compile(rf"([^\W\d_]+){_WRAP}([^\W\d_]+)")
    return [broken.sub(mend, text).replace(_WRAP, " ") for text in texts]


def _mend_split_words(texts: list[tuple[str, str]]) -> list[str]:
    """Letters taken out of a word leave a gap: "investigat ing", "T hird". Only on pages with
    crossed-out text, where one piece is found nowhere else and the whole word is."""
    seen = Counter(w.lower() for text, _ in texts for w in re.findall(r"[^\W\d_]+", text))

    def mend(pair: re.Match) -> str:
        left, right = pair.groups()
        rare, other = sorted((left.lower(), right), key=lambda piece: seen[piece])
        piece = seen[rare] == 1 and (len(other) == 1 or seen[other] <= 10)
        return left + right if piece and seen[(left + right).lower()] > 1 else pair.group()

    split = re.compile(r"\b([^\W\d_]+) ([a-z]+)\b")
    return [split.sub(mend, text) if struck.strip() else text for text, struck in texts]


def page_texts(reader: PdfReader) -> list[str]:
    """The text of every page: rules only, tables as Markdown."""
    return [rules for rules, _ in rules_and_struck(reader)]


def rules_and_struck(reader: PdfReader) -> list[tuple[str, str]]:
    """For every page: its rules, tables as Markdown, and the text it shows crossed out."""
    pages = [_PageText(reader, page) for page in reader.pages]
    tables = tagged_tables(reader)
    if "/StructTreeRoot" not in reader.trailer["/Root"]:
        _mark_furniture(pages)
        marks = count()
        tables = [t for n, page in enumerate(pages) for t in drawn_tables(n, page, marks)]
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
    found: list[Table] = []
    for table in tables:
        if max(len(row) for row in table.rows) < 2:
            continue
        for row in table.rows:
            for cell in row:
                _fill(cell, pages, by_mark)
        table.rows = [_without_margin(row) for row in table.rows]
        if _runs_on(table, found[-1] if found else None):
            found[-1].rows += table.rows
        elif is_data_table(table):
            found.append(table)
    for table in found:
        table.rows = _join_split_rows(table.rows)
        _fill_merged_cells(table, [page.borders for page in pages])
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
    rules = _mend_narrow_cells(_mend_split_words(texts))
    return [(text, struck) for text, (_, struck) in zip(rules, texts, strict=True)]


def _fill(cell: Cell, pages: list[_PageText], by_mark: list[dict[int, list[Run]]]) -> None:
    pieces = []
    for number in dict.fromkeys(p for p, _ in cell.content):
        runs = [r for p, m in cell.content if p == number for r in by_mark[p].get(m, ())]
        pieces.append(pages[number].of(runs))
        if runs and cell.x is None:
            cell.x, cell.y = min(r.x for r in runs), max(r.y for r in runs)
    text = re.sub(r"(?<=\w)\s*\n\s*(?=\w)", _WRAP, " ".join(pieces).replace("|", "/"))
    for private, symbol in _SYMBOLS.items():
        text = text.replace(private, symbol)
    cell.text = " ".join(text.split())
