"""The rulebook's abbreviations, as its definitions give them: a TTCS is a “Total Time Classified
Session”.

Its rules mostly use the short form only, and people ask with the full one, or the other way
round. Word search looks for both, and the answer model is told what the short ones stand for.
"""

import re
from collections.abc import Iterable

from pitwall.annotations import names
from pitwall.ingest.models import Chunk

_SHORT = re.compile(r"(?=(?:.*[A-Z]){2})[A-Z][A-Z-]+")  # TTCS, MGU-K


def abbreviation(chunk: Chunk) -> tuple[str, str] | None:
    """“Total Time Classified Session” (or “TTCS”) is ... -> its short and its full name."""
    found = names(chunk.text)
    if len(found) < 2 or not _SHORT.fullmatch(found[1]) or _SHORT.fullmatch(found[0]):
        return None
    return found[1], found[0]


class Abbreviations:
    """Those the rules use more than the full name. "Power Unit" isn't one: most rules about it
    write it out, and searching for "PU" as well only brings up others."""

    def __init__(self, chunks: Iterable[Chunk] = ()) -> None:
        chunks = list(chunks)
        texts = [chunk.text for chunk in chunks]
        lowered = [text.lower() for text in texts]
        self._named: list[tuple[str, re.Pattern[str]]] = []
        for short, name in dict(filter(None, map(abbreviation, chunks))).items():
            alone = re.compile(rf"(?<![\w-]){re.escape(short)}(?![\w-])")
            # looking for the letters first is many times faster than the pattern alone
            shortened = sum(short in text and bool(alone.search(text)) for text in texts)
            if shortened > sum(name.lower() in text for text in lowered):
                written_out = re.compile(rf"\b{re.escape(name)}s?\b", re.IGNORECASE)
                self._named.append((short, written_out))

    def short_for(self, text: str) -> list[str]:
        """The short forms of the names a text writes in full."""
        return [short for short, name in self._named if name.search(text)]
