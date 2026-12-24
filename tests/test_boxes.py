"""The boxes a car has to fit in: reading the rules' instructions, and carrying them out."""

import json
from pathlib import Path

import pytest

from fakes import make_chunk
from pitwall.atlas import source_hashes
from pitwall.boxes import PLANES, UnknownStepError, positioned, read_recipes
from pitwall.config import Settings
from pitwall.library import Library
from pitwall.solids import CAR_PATH, build, make, moved, plain_name, rules_about

ROOT = Path(__file__).parents[1]
MINUS = "\N{MINUS SIGN}"  # as the rulebook prints it

FOOT = """\
6 Floor Foot Reference Volume (RV-FLOOR-FOOT)
RV-FLOOR-FOOT is composed of the following elements:
6.1 On a plane through Z = 50, a simple, closed polygon whose edges pass through the following
[XF, Y] vertices sequentially:
a. [650, 650], [650, 890], [825, 890], [1350, 760], [1350, 625], [650, 650].
6.2 Once the surface in §6.1 is fully defined, it must be extruded along Z to Z = 100.
The fully defined volume in §6.2 is “RV-FLOOR-FOOT”.
"""

# A block of 1000 x 400 x 200 mm on one side of the car. A sheet takes a wedge off its top, a plane
# its front 100 mm, and a cylinder a quarter round out of its lower rear corner.
BLOCK = """\
7 Test Block Reference Volume (RV-TEST-BLOCK)
RV-TEST-BLOCK is composed of the following elements:
7.1 An axis-aligned cuboid, which has one interior diagonal defined by the points:
a. [XF = 1000, 100, 0], [XF = 2000, 500, 200].
7.2 On a plane through Y=0, a section whose edges pass through the following [X, Z] vertices
sequentially:
a. [XF = 900, 100], [XF = 2100, 100].
7.3 Once the section in §7.2 is fully defined, it must be extruded along Y to Y = 700.
7.4 Once the volume in §7.1 and the sheet in §7.3 are fully defined, the volume must be trimmed with
the sheet with all material above the sheet discarded.
7.5 Once the volume in §7.4 is fully defined, it must be trimmed with a plane passing through the
following three points with all material forward of the plane discarded.
a. [XF = 1100, 0, 0], [XF = 1100, 500, 0], [XF = 1100, 500, 275].
7.6 A cylinder of diameter 100mm centred on the Y-Aligned axis [XF, Z] = [2000, 0], extruded between
Y = 0, to Y = 900.
7.7 Once the cylinder in §7.6 is fully defined, it must be used to trim the volume in §7.5 with both
the cylinder and all overlapping regions discarded.
The fully defined volume in §7.7 is “RV-TEST-BLOCK”.
"""

TABLE = """\
8 Stay / Bracket / Support / Fairing Reference Volumes
| 8. | Name | Code (RV-) | Point 1 [X, Y, Z] | Point 2 [X, Y, Z] |
|---|---|---|---|---|
| 1 | Hanger | “HANGER” | [0, 0, 0] | [60, 10, 70] |
| 2 | Front Wing SM Mid | “FW-SM- MID” | a) [XF = -830, 175, 600] b) [XF = -830, 175, 570] | \
a) [XF = -730, 500, 665] b) [XF = -730, 260, 600] |
""".replace("= -", f"= {MINUS}")


def litres(text: str) -> dict[str, float]:
    """Of the right half of each box."""
    _, _, done = make(text)
    return {code: round(solid.volume() / 1e6, 4) for code, solid in done.items()}


def test_a_drawing_pulled_upwards_has_the_volume_worked_out_by_hand():
    # under the outer edge 155,750 + 433,125 mm², under the inner one 446,250; 50 mm high
    assert litres(FOOT) == {"RV-FLOOR-FOOT": round(142_625 * 50 / 1e6, 4)}


def test_cuts_take_the_right_side_away():
    [recipe] = read_recipes(BLOCK)
    assert [(s.ref, s.kind, s.uses) for s in recipe.steps] == [
        ("7.1", "cuboid", ()),
        ("7.2", "section", ()),
        ("7.3", "extrude", ("7.2",)),
        ("7.4", "under", ("7.1", "7.3")),
        ("7.5", "cut", ("7.4",)),
        ("7.6", "cylinder", ()),
        ("7.7", "without", ("7.5", "7.6")),
    ]
    quarter = 3.14159 * 50**2 / 4 * 400 / 1e6
    assert litres(BLOCK)["RV-TEST-BLOCK"] == pytest.approx(
        900 * 400 * 100 / 1e6 - quarter, abs=0.002
    )


def test_inboard_is_towards_the_middle_on_either_side_of_the_car():
    for sign in ("", MINUS):
        text = f"""\
9 Camera 2 Reference Volume (RV-CAMERA-2)
9.1 An axis-aligned cuboid, which has one interior diagonal defined by the points:
[XF = 0, 0, 0], [XF = 100, {sign}300, 100].
9.2 Once the volume in §9.1 is fully defined, it must be trimmed with the following planes:
a. a plane passing through the following three points with all material inboard of the plane
discarded:
i. [XF = 0, {sign}200, 0], [XF = 100, {sign}200, 0], [XF = 100, {sign}200, 100].
"""
        _, _, done = make(text)
        low, high = done["RV-CAMERA-2"].bounding_box()[1::3]
        assert (low, high) == ((-300, -200) if sign else (200, 300))


def test_a_table_gives_boxes_too_and_some_have_no_place():
    recipes = read_recipes(TABLE)
    assert [(r.code, r.loose) for r in recipes] == [("RV-HANGER", True), ("RV-FW-SM-MID", False)]
    assert [r.code for r in positioned(recipes)] == ["RV-FW-SM-MID"]
    # 100 x 325 x 65 and 100 x 85 x 30 mm, one on the other
    assert litres(TABLE) == {"RV-FW-SM-MID": 2.3675}


def test_words_it_does_not_know_are_an_error_not_a_wrong_box():
    text = FOOT.replace(
        "it must be extruded along Z to Z = 100", "it must be twisted by 10 degrees"
    )
    with pytest.raises(UnknownStepError, match="twisted"):
        read_recipes(text)
    with pytest.raises(UnknownStepError, match="XQ"):
        read_recipes(FOOT.replace("[650, 650], [650, 890]", "[XQ = 650, 650], [650, 890]"))


def test_what_moved_is_said_in_plain_words():
    def solid(points: str):
        text = f"| 8. | Name | Code (RV-) | P |\n| 1 | Rear | “REAR” | {points} |"
        return make(text)[2]["RV-REAR"]

    before = solid("[XR = 0, 0, 725] | [XR = 400, 575, 880]")
    after = solid("[XR = 300, 0, 745] | [XR = 400, 545, 880]")
    assert moved(before, after) == [
        "It starts 300 mm further back.",
        "It is 30 mm narrower on each side.",
        "Its bottom is 20 mm higher.",
    ]
    assert moved(before, before) == []


def test_names_are_spelled_out():
    assert plain_name("Front Wing SM CL Fairing") == "Front wing straight-mode centre fairing"
    assert plain_name("ERS") == "Energy recovery system"


def test_a_rule_that_only_names_a_box_is_not_one_that_puts_something_in_it():
    texts = {
        "C2.3.2": "No part may lie directly below: a. RV-FLOOR-BIB. b. RV-FLOOR-FOOT.",
        "C3.5.2": f"The foot must: a. lie in its entirety within RV{MINUS}FLOOR- FOOT.",
        "C3.5.4": "It must be within 45mm of a single point that lies in RV-FLOOR-FOOT.",
        "C3.5.5": "Must: a. lie in its entirety: i. within RV-FLOOR-FOOT. ii. above Z = 50.",
        "C3.5.6": "Must lie in its entirety within: i. a cuboid of [X] = [1]. ii. RV-FLOOR-FOOT.",
        "C3.5.7": "All of it must be installed within RV-FLOOR-FOOT.",
        "C3.5.9": "It must lie within RV-FLOOR-FOOT-2.",
        "C3.5.10": "No part that is required to be installed within RV-FLOOR-FOOT may move.",
        "C3.5.11": "The sensor must: b. not lie within RV-FLOOR-FOOT.",
    }
    library = Library([make_chunk(a, t, chunk_id=f"technical:{a}") for a, t in texts.items()])
    fits, named = rules_about(library, ["RV-FLOOR-FOOT"], 2026)["RV-FLOOR-FOOT"]
    assert [eid.split(".")[-1] for eid in fits] == ["2", "5", "6", "7"]
    assert [eid.split(":")[1] for eid in named] == ["C2.3.2", "C3.5.4", "C3.5.10"]


def test_the_planes_keep_to_the_rules():
    """C2.3.3 to C2.3.6: where the cell, the cockpit, the engine and the rear axle may be."""
    assert PLANES["XR"] - PLANES["XF"] <= 3400
    assert -150 <= PLANES["XA"] - PLANES["XF"] <= 0
    assert 1830 <= PLANES["XC"] - PLANES["XA"] <= 2030
    assert PLANES["XPU"] - PLANES["XC"] >= 360


@pytest.fixture(scope="module")
def committed() -> dict:
    return json.loads((ROOT / CAR_PATH).read_text())


def test_the_committed_file_matches_the_pinned_documents(committed):
    assert committed["sources"] == source_hashes(ROOT / "data/sources.json"), "run `make atlas`"


def test_the_committed_file_says_what_is_new_in_2027(committed):
    changed = {b["code"]: b["moved"] for b in committed["seasons"]["2027"]["boxes"] if b["moved"]}
    assert changed["RV-PLANK"] == ["It starts 300 mm further back."]
    assert changed["RV-RW-PROFILES"] == ["Its bottom is 20 mm higher."]
    assert not any(b["moved"] for b in committed["seasons"]["2026"]["boxes"])

    def value(year: str, key: str) -> int:
        return next(m["value"] for m in committed["seasons"][year]["measures"] if m["key"] == key)

    # worked out from the appendix by hand
    assert [value(y, "plank") for y in ("2026", "2027")] == [2620, 2320]
    assert [value(y, "rear-wing-depth") for y in ("2026", "2027")] == [155, 135]
    assert [value(y, "wheelbase") for y in ("2026", "2027")] == [3400, 3400]
    assert value("2026", "width") == 1900
    assert value("2026", "mass") == 724


def test_the_committed_file_is_what_the_rules_give(committed):
    settings = Settings(_env_file=None)
    if not (ROOT / settings.chunks_path).exists():
        pytest.skip("chunks.jsonl not built")
    library = Library.load(ROOT / settings.chunks_path, ROOT / settings.sources_path)
    again = json.loads(json.dumps(build(library)))
    assert again["seasons"] == committed["seasons"], "run `make atlas`"
    assert again["pictures"] == committed["pictures"], "run `make atlas`"
