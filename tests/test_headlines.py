"""The well-known numbers on the page of changes come from the rules' own text."""

import pytest

from fakes import make_chunk
from pitwall.headlines import headlines
from pitwall.ingest.changes import mark_changes
from pitwall.library import Library

DISTANCE = "The distance is the least number of complete\nlaps which exceed a distance of {}, but"
POWER = "The absolute electrical DC power of the ERS-K may not exceed {}."


def version(document: str, article: str, year: int, text: str):
    later = f"@{year}" if year > 2026 else ""
    return make_chunk(
        article,
        text,
        chunk_id=f"{document}:{article}{later}",
        applies_from=year if later else None,
    )


def distance(year: int, value: str):
    return version("sporting", "B2.5.2", year, DISTANCE.format(value))


def power(year: int, value: str):
    return version("technical", "C5.2.7", year, POWER.format(value))


@pytest.fixture
def library():
    return Library(
        mark_changes(
            [
                *(distance(2026, "305km"), distance(2027, "290km"), distance(2028, "305km")),
                *(power(2026, "350kW"), power(2028, "400 kW")),
            ]
        )
    )


def test_a_number_has_a_value_for_every_season(library):
    race, motor = headlines(library)
    assert [(v.year, v.value) for v in race.values] == [
        *((2026, "305"), (2027, "290"), (2028, "305"))
    ]
    assert race.values[2].entry_id == "sporting:B2.5.2"  # the 2026 text is back
    assert [(v.value, v.entry_id) for v in motor.values] == [
        ("350", "technical:C5.2.7"),
        ("350", "technical:C5.2.7"),  # nothing new in 2027
        ("400", "technical:C5.2.7@2028"),
    ]


def test_a_number_that_cannot_be_read_is_left_out():
    chunks = [
        *(distance(2026, "305km"), distance(2027, "a length to be decided")),
        *(power(2026, "350kW"), power(2027, "375kW")),
    ]
    assert [h.label for h in headlines(Library(mark_changes(chunks)))] == ["Electric motor power"]


def test_a_number_that_stays_is_no_headline():
    chunks = [distance(2026, "305km"), distance(2027, "305km")]
    chunks[1].text += " there is a new exception."
    assert headlines(Library(mark_changes(chunks))) == []
