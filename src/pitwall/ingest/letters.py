"""Letters that a PDF draws but doesn't name.

A PDF holds codes, with a table for each font that says which letter a code stands for. Many of the
FIA's files draw "ff" as one shape and leave it out of that table. The text then shows the bare
code, another one in each file: "agect", "ebect" and "diaerent" for "affect", "effect" and
"different". The page looks right, so nobody notices, and a search for "affect" finds nothing.

Such a shape is about as wide as the letters it joins, and the same file says how wide those are.
Where that leaves a choice, the words do: "a·er" is "after", which stands elsewhere in the file,
and not "affer".
"""

import re
from collections import Counter, defaultdict
from collections.abc import Sequence

from pypdf import PdfReader
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

JOINED = ("ff", "fi", "fl", "ffi", "ffl", "ft", "ti", "tt")
NEARLY = 40  # thousandths of the font size that a joined shape can be wider or narrower
_FIRST = 0xE100  # private-use characters stand for the shapes until their letters are known

_CHARS = re.compile(rb"beginbfchar(.*?)endbfchar", re.S)
_CHAR = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_RANGES = re.compile(rb"beginbfrange(.*?)endbfrange", re.S)
_RANGE = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[(.*?)\])", re.S)


def _names(table: bytes) -> dict[int, str]:
    """Code -> letter, from a font's own table."""

    def letter(digits: bytes) -> str:
        return bytes.fromhex(digits.decode()).decode("utf-16-be", "replace")

    out = {}
    for block in _CHARS.findall(table):
        out |= {int(code, 16): letter(name) for code, name in _CHAR.findall(block)}
    for block in _RANGES.findall(table):
        for first, last, name, listed in _RANGE.findall(block):
            codes = range(int(first, 16), int(last, 16) + 1)
            if name:
                out |= {code: chr(int(name, 16) + n) for n, code in enumerate(codes)}
            else:
                each = re.findall(rb"<([0-9A-Fa-f]+)>", listed)
                out |= dict(zip(codes, map(letter, each), strict=False))
    return out


def joined_letters(width: float, letters: dict[str, float]) -> list[str]:
    """The letters that a shape of this width can join, the likeliest first."""
    apart = [
        (abs(sum(letters[c] for c in word) - width), JOINED.index(word), word)
        for word in JOINED
        if all(c in letters for c in word)
    ]
    return [word for off, _, word in sorted(apart) if off <= NEARLY]


def mark_nameless(reader: PdfReader) -> dict[str, list[str]]:
    """Gives every nameless shape a character of its own. Returns what each one can stand for."""
    fonts: dict[int, DictionaryObject] = {}
    for page in reader.pages:
        resources = page.get("/Resources")
        listed = resources.get_object().get("/Font") if resources is not None else None
        for font in listed.get_object().values() if listed is not None else ():
            font = font.get_object()
            if "/ToUnicode" in font and "/Widths" in font:
                fonts[id(font)] = font

    known: dict[str, dict[str, Counter[float]]] = defaultdict(lambda: defaultdict(Counter))
    nameless: list[tuple[DictionaryObject, str, int, float]] = []
    for font in fonts.values():
        family = str(font.get("/BaseFont")).split("+")[-1]  # a file holds a font in several parts
        names = _names(font["/ToUnicode"].get_object().get_data())
        widths = [float(w.get_object()) for w in font["/Widths"].get_object()]
        for code, width in enumerate(widths, int(font.get("/FirstChar", 0))):
            if code in names:
                known[family][names[code]][width] += 1
            elif width:
                nameless.append((font, family, code, width))

    shapes: dict[str, list[str]] = {}
    for font, family, code, width in nameless:
        letters = {c: seen.most_common(1)[0][0] for c, seen in known[family].items()}
        if can_be := joined_letters(width, letters):
            shape = chr(_FIRST + len(shapes))
            shapes[shape] = can_be
            table = DecodedStreamObject()
            line = f"\n1 beginbfchar\n<{code:02x}> <{ord(shape):04x}>\nendbfchar\n"
            table.set_data(font["/ToUnicode"].get_object().get_data() + line.encode())
            font[NameObject("/ToUnicode")] = table
    return shapes


def spell(texts: Sequence[str], shapes: dict[str, list[str]]) -> dict[int, str]:
    """Shape -> its letters, for str.translate: those that make the most words the document also
    has without the shape, and among equals the ones that fit its width best."""
    if not shapes:
        return {}
    word = re.compile(rf"[^\W\d_{''.join(shapes)}]*[{''.join(shapes)}][^\W\d_]*")
    plain = Counter(w.lower() for t in texts for w in re.findall(r"[^\W\d_]+", word.sub(" ", t)))
    seen = Counter(w for t in texts for w in word.findall(t))
    out: dict[int, str] = {}
    # those with one possibility first: they can stand in the same word as another
    for shape in sorted(shapes, key=lambda s: len(shapes[s])):
        words = [w.translate(out).lower() for w in seen if shape in w]

        def makes_words(letters: str, shape: str = shape, words: list[str] = words) -> int:
            return sum(plain[w.replace(shape, letters)] > 0 for w in words)

        out[ord(shape)] = max(shapes[shape], key=makes_words)
    return out
