"""Check that each quote really appears in the passage it cites."""

import re
import unicodedata
from difflib import SequenceMatcher

_TRANSLATE = str.maketrans(
    {
        "\N{LEFT DOUBLE QUOTATION MARK}": '"',
        "\N{RIGHT DOUBLE QUOTATION MARK}": '"',
        "\N{LEFT SINGLE QUOTATION MARK}": "'",
        "\N{RIGHT SINGLE QUOTATION MARK}": "'",
        "\N{EN DASH}": "-",
        "\N{EM DASH}": "-",
        "\N{MINUS SIGN}": "-",
        "\N{NO-BREAK SPACE}": " ",
    }
)
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|\N{HORIZONTAL ELLIPSIS})\s*")
MIN_QUOTE_CHARS = 12


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote (whitespace, case and typographic quotes ignored) is in the text.

    Ellipses are tolerated by requiring every fragment to appear, in order.
    """
    haystack = normalise(text)
    fragments = [normalise(f) for f in _ELLIPSIS.split(quote.strip(" \"'")) if f.strip()]
    if not fragments or sum(len(f) for f in fragments) < MIN_QUOTE_CHARS:
        return False
    pos = 0
    for fragment in fragments:
        found = haystack.find(fragment.strip(" \"'.,;:"), pos)
        if found < 0:
            return False
        pos = found + len(fragment)
    return True


# --- near-miss repair -------------------------------------------------------------
# Models sometimes miscopy a long quote by a word, e.g. "must use at\nat least" where the PDF
# wraps "must use at\nleast". Rather than refuse a correctly grounded answer, swap in the
# passage's own words when the difference is tiny and touches no number. The returned quote
# is then always real regulation text.
MIN_REPAIR_WORDS = 8
WORDS_PER_ALLOWED_EDIT = 20
_HAS_DIGIT = re.compile(r"\d")
_EDGE_PUNCT = ".,;:!?\"'"


def _words(text: str) -> list[tuple[str, int, int]]:
    """(comparison key, start, end): the key ignores case and edge punctuation; the offsets
    point into the original text, so a repaired quote is sliced from it unchanged."""
    out = []
    for m in re.finditer(r"\S+", text):
        key = normalise(m.group()).strip(_EDGE_PUNCT)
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
