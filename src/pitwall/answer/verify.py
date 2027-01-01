"""Check that each quote really appears in the passage it cites."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher

from pitwall.ingest.chunker import (
    cells,
    is_table_row,
    join_parts,
    spell_out_tables,
    table_heading,
)
from pitwall.ingest.models import Chunk

_TRANSLATE = str.maketrans(
    {
        "\N{LEFT DOUBLE QUOTATION MARK}": '"',
        "\N{RIGHT DOUBLE QUOTATION MARK}": '"',
        "\N{LEFT SINGLE QUOTATION MARK}": "'",
        "\N{RIGHT SINGLE QUOTATION MARK}": "'",
        "\N{HYPHEN}": "-",
        "\N{EN DASH}": "-",
        "\N{EM DASH}": "-",
        "\N{MINUS SIGN}": "-",
        "\N{NO-BREAK SPACE}": " ",
    }
)
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|\N{HORIZONTAL ELLIPSIS})\s*")
MIN_QUOTE_CHARS = 12


_CUT_AT_HYPHEN = re.compile(r"(?<=\w)- (?=\w)")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE).replace("|", " ")
    text = re.sub(r"\s+", " ", text).strip().lower()
    # "FIA-⏎nominated": a compound word cut at its hyphen by the end of a line
    return _CUT_AT_HYPHEN.sub("-", text)


def _comparable(text: str) -> str:
    """The PDF cuts "FIA-nominated" at its hyphen by the end of a line, and the model sometimes
    writes "FIAnominated". Hyphens between letters don't count; those between digits do."""
    return re.sub(r"(?<=[a-z])-(?=[a-z])", "", normalise(text))


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote (whitespace, case and typographic quotes ignored) is in the text.

    Ellipses are tolerated by requiring every fragment to appear, in order.
    """
    haystack = _comparable(text)
    fragments = [_comparable(f) for f in _ELLIPSIS.split(quote.strip(" \"'")) if f.strip()]
    if not fragments or sum(len(f) for f in fragments) < MIN_QUOTE_CHARS:
        return False
    pos = 0
    for fragment in fragments:
        found = haystack.find(fragment.strip(" \"'.,;:"), pos)
        if found < 0:
            return False
        pos = found + len(fragment)
    return True


def as_abbreviated(quote: str, names: Mapping[str, str]) -> str:
    """Answers say what an abbreviation means, and the model sometimes does it in a quote too:
    "start the Total Time Classified Session (TTCS)" where the rule has "start the TTCS"."""
    for short, full in names.items():
        for name in (full, full.partition(" (such as")[0]):
            spelled_out = rf"{re.escape(name)}(s?) \({re.escape(short)}\1\)"
            quote = re.sub(spelled_out, rf"{short}\1", quote, flags=re.IGNORECASE)
    return quote


_CHANGE_NOTE = re.compile(r"\N{RIGHT DOUBLE QUOTATION MARK} (?:is removed|is added|becomes)\b")
_QUOTED = re.compile(r"\N{LEFT DOUBLE QUOTATION MARK}(.+?)\N{RIGHT DOUBLE QUOTATION MARK}")


def quotes_in_note(quote: str) -> list[str]:
    """The rules' own words in one of PitWall's notes about a change ("From 2027: “…” is removed",
    see pitwall.ingest.changes.describe), for a model that quotes the note and not the rule."""
    return _QUOTED.findall(quote) if _CHANGE_NOTE.search(quote) else []


_NEXT_ITEM = re.compile(r"\s+(?=(?:[a-z]|[ivx]{2,4})[.)]\s)")


def list_quote(quote: str, text: str) -> str | None:
    """A list quoted by the start of its items ("no more than: a. 3 engines b. 3 turbochargers"):
    the quote with "…" wherever text was left out. None if any part isn't word for word."""
    haystack, pos, out = normalise(text), 0, ""
    parts = _NEXT_ITEM.split(quote.strip(" \"'"))
    if len(parts) < 2:
        return None
    for part in parts:
        needle = normalise(part).rstrip(" ,;:")
        found = haystack.find(needle, pos)
        if found < 0 or len(needle) < 5:
            return None
        gap = haystack[pos:found].strip(" ,;:.") if out else ""
        out += (" … " if gap else " ") + part.strip() if out else part.strip()
        pos = found + len(needle)
    return out


def table_row(quote: str, text: str) -> tuple[list[str], str] | None:
    """(column headings, whole row) if the quote comes from one row of a table: a value means
    nothing without its row and column names. Also matches the row as the model was shown it,
    with the column names spelled out."""
    wanted = normalise(quote).strip(" \"'.,;:")
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not is_table_row(line) or not (heading := table_heading(lines[:i])):
            continue
        as_shown = spell_out_tables("\n".join([*heading, line]))
        for row in (normalise(line), normalise(as_shown)):
            # part of a row must be long enough to mean anything; a whole one always is
            if wanted == row.strip() or (len(wanted) >= MIN_QUOTE_CHARS and wanted in row):
                return cells(heading[0]), line
    return None


# --- near-miss repair -------------------------------------------------------------
# Models sometimes miscopy a long quote by a word, e.g. "must use at\nat least" where the PDF
# wraps "must use at\nleast". Rather than refuse a correctly grounded answer, swap in the
# passage's own words when the difference is tiny and touches no number. The returned quote
# is then always real regulation text.
MIN_REPAIR_WORDS = 8
WORDS_PER_ALLOWED_EDIT = 20
_HAS_DIGIT = re.compile(r"\d")
_EDGE_PUNCT = ".,;:!?\"'"
_AROUND_A_TERM = "()-"  # where the rulebook has (“Restricted Area”), the models put hyphens


def _words(text: str) -> list[tuple[str, int, int]]:
    """(comparison key, start, end): the key ignores case and edge punctuation; the offsets
    point into the original text, so a repaired quote is sliced from it unchanged."""
    out = []
    for m in re.finditer(r"\S+", text):
        key = normalise(m.group()).strip(_EDGE_PUNCT)
        if not _HAS_DIGIT.search(key):  # the hyphen of "-5mm" is a minus sign
            key = key.strip(_EDGE_PUNCT + _AROUND_A_TERM)
        if key:
            out.append((key, m.start(), m.end()))
    return out


def _edit_ok(quote: list[str], window: list[str]) -> bool:
    budget = max(1, len(quote) // WORDS_PER_ALLOWED_EDIT)
    changed = 0
    ops = SequenceMatcher(None, quote, window, autojunk=False).get_opcodes()
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            continue
        touched = quote[i1:i2] + window[j1:j2]
        if any(_HAS_DIGIT.search(w) for w in touched):
            return False
        changed += max(i2 - i1, j2 - j1)
        if changed > budget:
            return False
    return True


def repair_quote(quote: str, text: str) -> str | None:
    """The passage text a near-miss quote was meant to copy, or None if it isn't one."""
    if _ELLIPSIS.search(quote):
        return None  # fragmented quotes must match exactly
    q = [w for w, _, _ in _words(quote)]
    if len(q) < MIN_REPAIR_WORDS:
        return None
    passage = _words(text)
    norm = [w for w, _, _ in passage]
    slack = max(1, len(q) // WORDS_PER_ALLOWED_EDIT)
    best: tuple[float, int, int] | None = None
    for size in range(max(1, len(q) - slack), len(q) + slack + 1):
        for start in range(len(norm) - size + 1):
            window = norm[start : start + size]
            if window[0] != q[0] and window[-1] != q[-1]:
                continue  # cheap anchor: a real near-miss keeps at least one end
            ratio = SequenceMatcher(None, q, window, autojunk=False).ratio()
            if best is None or ratio > best[0]:
                best = (ratio, start, start + size)
    if best is None:
        return None
    _, start, end = best
    if not _edit_ok(q, norm[start:end]):
        return None
    return text[passage[start][1] : passage[end - 1][2]]


def where_quoted(quote: str, parts: Sequence[Chunk]) -> tuple[Chunk, list[str] | None] | None:
    """The part of an article a saved quote is in, with the column headings if it is a table row,
    or None if the article doesn't say it. A quote can run from one part into the next: where a
    long article is cut is PitWall's doing, not the rulebook's."""
    for part in parts:
        if row := table_row(quote, part.text):
            return part, row[0]
        if quote_in_text(quote, part.text):
            return part, None
    if len(parts) > 1 and quote_in_text(quote, join_parts([p.text for p in parts])):
        return parts[0], None
    return None
