"""The six sections of the F1 regulations. The FIA writes their names in many ways ("General
Provisions", "General Regulatory Provisions"), so the letter says which one it is."""

from typing import NamedTuple


class Section(NamedTuple):
    key: str  # in entry ids and links: never changes
    name: str


SECTIONS = {
    "A": Section("general", "General Provisions"),
    "B": Section("sporting", "Sporting"),
    "C": Section("technical", "Technical"),
    "D": Section("financial", "Financial - F1 Teams"),
    "E": Section("pu-financial", "Financial - PU Manufacturers"),
    "F": Section("operational", "Operational"),
}
