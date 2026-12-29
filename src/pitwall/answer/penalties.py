"""What the rulebook can do to whoever breaks a rule, read from its own words.

Some rules name their own penalty ("a Stop-and-Go Penalty will be imposed on ..."). Most don't: for
those the stewards choose from a general list, one for practice and qualifying and one for the race
and the sprint. Neither is left to the language model: a penalty is only shown if a quoted sentence
names it, and the general lists are taken from their articles.
"""

import re
from collections.abc import Iterable
from typing import Literal

from pitwall.answer.verify import normalise
from pitwall.ingest.models import Chunk
from pitwall.retrieval.seasons import in_force

PenaltyKind = Literal[
    "five_seconds",
    "ten_seconds",
    "drive_through",
    "stop_and_go",
    "time_added",
    "lap_deleted",
    "grid_drop",
    "back_of_grid",
    "pit_lane_start",
    "no_further_part",
    "reprimand",
    "disqualification",
    "suspension",
    "licence_points",
    "fine",
    "points_deduction",
    "cost_cap_reduction",
    "financial_penalty",
    "sporting_penalty",
    "further_penalty",
]
Session = Literal["practice_or_qualifying", "race_or_sprint"]

# in the order they are shown; matched against the normalised text (lower case, no line breaks)
_NAMES: tuple[tuple[PenaltyKind, str], ...] = (
    ("five_seconds", r"\b5-second penalty|five \(5\) second time penalty"),
    ("ten_seconds", r"\b10-second penalty|ten \(10\) second time penalty"),
    ("drive_through", r"drive-through penalt"),
    ("stop_and_go", r"stop-and-go (?:time )?penalt"),
    ("time_added", r"seconds will be added|(?<!second )(?<!stop-and-go )\btime penalty"),
    (
        "lap_deleted",
        r"lap times?\b.{0,20}\bdeleted|delet\w+ .{0,40}\blap times?",
    ),
    (
        "grid_drop",
        r"grid[- ](?:place|position)s? penalt|number of grid positions|grid drop|"
        r"drop of .{0,20}grid positions",
    ),
    ("back_of_grid", r"(?:back|rear) of the (?:starting )?grid"),
    (
        "pit_lane_start",
        r"\bstart (?:the (?:ttcs|race|sprint)(?: session)? )?from the (?:end of the )?pit lane",
    ),
    (
        "no_further_part",
        r"not be permitted to take (?:any )?further part|"
        r"prohibit(?:ed)? .{0,20}(?:participation|taking (?:any )?further part)",
    ),
    ("reprimand", r"reprimand"),
    ("disqualification", r"disqualif"),
    ("suspension", r"suspen(?:sion|ded) (?:from|for)"),
    ("licence_points", r"penalty points"),
    ("fine", r"\bfined?\b|€\s?\d"),
    ("points_deduction", r"points deduction|deduction of .{0,60}points"),
    ("cost_cap_reduction", r"reduction (?:of|to|in) .{0,40}cost cap"),
    ("financial_penalty", r"financial penalt"),
    ("sporting_penalty", r"(?:minor|material) sporting penalt"),
    ("further_penalty", r"(?:additional|further) penalty"),
)
_PATTERNS = tuple((kind, re.compile(pattern)) for kind, pattern in _NAMES)


def penalties_in(text: str) -> list[PenaltyKind]:
    """The penalties that a piece of the rules names."""
    text = normalise(text)
    return [kind for kind, pattern in _PATTERNS if pattern.search(text)]


# --- where in an article a sentence stands ----------------------------------------

_ITEM = re.compile(r"(?m)^\s*\(?([a-z]{1,5})[.)]\s")
_ROMAN = re.compile(r"[ivx]+")


def _squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()  # "Stop-\nand-Go" is "Stop-and-Go"


def place_in(quote: str, text: str) -> tuple[str | None, bool]:
    """(letter, whether it is in a numbered part of that letter). "b., ii." of Art. B1.6.2 is
    ("b", True): it can only be about letter b."""
    whole, places = "", []  # the text without spaces, and where each letter and number starts
    letter, inside = None, False
    for line in text.split("\n"):
        if item := _ITEM.match(line):
            roman = _ROMAN.fullmatch(item[1])
            letter, inside = (letter, True) if roman and letter else (item[1], False)
            places.append((len(whole), letter, inside))
        whole += _squeezed(line)
    start = whole.find(_squeezed(quote))
    # a quote that opens with its letter ("b. F1 Cars must not ...") starts where the letter does
    before = [(letter, inside) for at, letter, inside in places if at <= start]
    return before[-1] if before else (None, False)


def belongs_to_another_letter(penalty: str, rules: Iterable[str], text: str) -> bool:
    """An unsafe car gets a stop-and-go (Art. B1.6.2, b. ii.). An unsafe moment to let it go is
    letter a. of the same article, which names no penalty."""
    letter, inside = place_in(penalty, text)
    broken = {place_in(rule, text)[0] for rule in rules} - {None}
    return bool(inside and letter and broken and letter not in broken)


# --- the general lists ------------------------------------------------------------

_LISTS: tuple[tuple[Session, str], ...] = (
    ("practice_or_qualifying", "Penalties for Incident(s) during a LTCS"),
    ("race_or_sprint", "Penalties for Incident(s) during a TTCS"),
)
_DISCRETION = (
    "Unless it is clear to the stewards that a driver was wholly or predominantly to blame"
)
# short rules on driving that no search finds for "he pushed me off", as they say so little
_STANDING = (
    "provisions of the ISC relating to driving behaviour",
    "At no time may an F1 Car be driven unnecessarily slowly, erratically",
)
_LISTED = re.compile(r"(?ms)^([a-z])\.\s+(.*?)(?=^[a-z]\.\s|\Z)")


def general_list(chunk: Chunk) -> Session | None:
    """The session that this article lists the stewards' penalties for, if it does."""
    return next((session for session, title in _LISTS if chunk.title == title), None)


def _with_words(chunks: Iterable[Chunk], words: str) -> Chunk | None:
    words = normalise(words)
    return next((c for c in chunks if words in normalise(c.text)), None)


class Powers:
    """The rules on penalties in general, of one season."""

    def __init__(self, chunks: Iterable[Chunk], year: int) -> None:
        # the sporting rules on driving and penalties are in one chapter
        rules = [c for c in chunks if c.document == "sporting" and in_force(c, year)]
        by_title = {c.title: c for c in rules}
        self.lists: dict[Session, Chunk] = {
            session: by_title[title] for session, title in _LISTS if title in by_title
        }
        self.discretion = _with_words(rules, _DISCRETION)
        found = [_with_words(rules, words) for words in _STANDING]
        self.standing = [c for c in found if c is not None]

    @staticmethod
    def opening(chunk: Chunk) -> str:
        """The sentence that a list starts with, or the whole power if it isn't a list."""
        text = chunk.text.split("\n", 1)[1]  # without the number and the title
        return " ".join(re.split(r"(?m)^a\.\s", text, maxsplit=1)[0].split())

    @staticmethod
    def items(chunk: Chunk) -> list[tuple[PenaltyKind, str]]:
        """What the stewards can choose from. Art. B1.9.5 is a list; Art. B1.9.4 is a sentence."""
        named = [
            (kinds[0], " ".join(text.split()))
            for _, text in _LISTED.findall(chunk.text)
            if (kinds := _title_kind(text))
        ]
        if len(named) > 2:
            return named
        opening = Powers.opening(chunk)
        return [(kind, opening) for kind in penalties_in(opening)]


def _title_kind(item: str) -> list[PenaltyKind]:
    """Of "c. A drive-through penalty (...): The driver must ...", only what stands before the
    colon or the first full stop is the penalty."""
    return penalties_in(re.split(r":|\.(?:\s|$)", item, maxsplit=1)[0])
