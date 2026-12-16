"""Check that each quote really appears in the passage it cites."""

import re
import unicodedata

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
