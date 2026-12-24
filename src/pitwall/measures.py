"""The car in numbers: its length, width, height and mass, each with the rule that limits it.

Like the numbers on the Changes page (pitwall.headlines), which ones to show is chosen by hand,
and the values are read from each season's rules: from the text where a rule states them, and
from the boxes of Appendix C2 (pitwall.solids) where it doesn't. No article says how long a car
may be, but its boxes end somewhere.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import numpy as np

from pitwall.boxes import WHEELBASE
from pitwall.library import Library

APPENDIX = "technical:Appendix C2"
Line = list[list[float]]
Extent = np.ndarray  # [[front, left, bottom], [rear, right, top]] of a box, in mm

# On the ground beside the car, where its lengths are drawn: mm from the middle
NEAR, NEARER, OUTSIDE = 1000, 1200, 1400


@dataclass(frozen=True)
class _Stated:
    """A number that a rule states. The pattern's first group is the number."""

    key: str
    label: str
    limit: str
    unit: str
    rule: str
    pattern: str
    note: str = ""
    times: int = 1  # 2: the rule gives each side of the car
    line: tuple[tuple[float, ...], tuple[float, ...]] | None = None


@dataclass(frozen=True)
class _Boxed:
    """A size that follows from the boxes: where they begin and end along an axis."""

    key: str
    label: str
    axis: int  # 0 along the car, 1 across it, 2 up
    boxes: tuple[str, ...]  # none: all of them
    line: Callable[[Extent], Line]
    note: str = ""


_PICKS: tuple[_Stated | _Boxed, ...] = (
    _Boxed(
        *("length", "Length", 0, ()),
        line=lambda e: [[e[0][0], OUTSIDE, 0], [e[1][0], OUTSIDE, 0]],
        note="No article gives a length. This is where the boxes begin and end.",
    ),
    _Stated(
        *("wheelbase", "Wheelbase", "at most", "mm", "technical:C2.3.3"),
        r"between the planes XF = 0 and XR = 0 must be less than or equal to (\d+) ?mm",
        note="From the front axle to the rear axle.",
        line=((0, NEARER, 0), (WHEELBASE, NEARER, 0)),
    ),
    _Stated(
        *("width", "Width", "at most", "mm", "technical:C2.3.1"),
        r"no part of the car may lie more than (\d+) ?mm from the plane Y ?= ?0",
        note="Without the wheels. The rule gives each side: 950 mm from the middle.",
        times=2,
        line=((4500, -950, 0), (4500, 950, 0)),
    ),
    _Boxed(
        *("height", "Height", 2, ()),
        line=lambda e: [[4300, 0, 0], [4300, 0, e[1][2]]],
        note="No article gives a height. This is the top of the tallest box, from the floor up.",
    ),
    _Boxed(
        *("front-wing", "Front wing, width", 1, ("RV-FWEP-OFP", "RV-FW-PROFILES")),
        line=lambda e: [[-1500, e[0][1], 0], [-1500, e[1][1], 0]],
    ),
    _Boxed(
        *("rear-wing", "Rear wing, width", 1, ("RV-RW-PROFILES",)),
        line=lambda e: [[3800, e[0][1], 1080], [3800, e[1][1], 1080]],
    ),
    _Boxed(
        *("rear-wing-depth", "Rear wing, top to bottom", 2, ("RV-RW-PROFILES",)),
        line=lambda e: [[3800, 660, e[0][2]], [3800, 660, e[1][2]]],
        note="The flat elements, without the endplates.",
    ),
    _Boxed(
        *("plank", "Plank, length", 0, ("RV-PLANK",)),
        line=lambda e: [[e[0][0], NEAR, 0], [e[1][0], NEAR, 0]],
        note="The board under the car that shows if it runs too low.",
    ),
    _Stated(
        *("plank-wear", "Plank, thickness after the race", "at least", "mm"),
        *("technical:C3.6.1", r"minimum thickness of (\d+) ?mm will be accepted due to wear"),
        note="It is 10 mm when new.",
    ),
    _Stated(
        *("mass", "Car and driver", "at least", "kg", "technical:C4.1"),
        r"In all other sessions, the Minimum Mass is (\d+) ?kg plus the Nominal Tyre Mass",
        note="In the race, without fuel. The mass of the tyres comes on top.",
    ),
    _Stated(
        *("mass-qualifying", "In qualifying", "at least", "kg", "technical:C4.1"),
        r"Qualifying sessions, The Minimum Mass is (\d+) ?kg plus the Nominal Tyre Mass",
        note="Again with the mass of the tyres on top.",
    ),
    _Stated(
        *("driver", "Driver", "at least", "kg", "technical:C4.5.2"),
        r"Driver Ballast must not be less than (\d+) ?kg",
        note="A lighter driver carries ballast.",
    ),
    _Stated(
        *("power-unit", "Power unit", "at least", "kg", "technical:C5.5.2"),
        r"mass of the PU must be a minimum of (\d+) ?kg",
    ),
)


def measures(
    library: Library, year: int, extents: Mapping[str, Extent], rules: Mapping[str, list[str]]
) -> list[dict]:
    """`extents`: where each box of that season begins and ends. `rules`: the articles about
    it, best first. A number that isn't found raises an error: the picks need another look."""
    out = []
    for pick in _PICKS:
        if isinstance(pick, _Stated):
            rule = library.in_force(pick.rule, year)
            found = re.search(pick.pattern, " ".join(library.text(rule).split()))
            if not found:
                raise ValueError(f"{pick.label}: not found in {rule}")
            value = int(found[1]) * pick.times
            limit, unit, line = pick.limit, pick.unit, pick.line and [list(p) for p in pick.line]
        else:
            chosen = [extents[code] for code in pick.boxes or extents]
            low = np.min([e[0] for e in chosen], axis=0)
            high = np.max([e[1] for e in chosen], axis=0)
            start = 0 if pick.axis == 2 and not pick.boxes else low[pick.axis]
            value = round(float(high[pick.axis] - start))
            limit, unit = "at most" if pick.boxes else "the boxes", "mm"
            line = [[round(float(n)) for n in point] for point in pick.line(np.array([low, high]))]
            about = [r for code in pick.boxes for r in rules[code][:1]]
            rule = about[0] if about else library.in_force(APPENDIX, year)
        out.append(
            {
                "key": pick.key,
                "label": pick.label,
                "limit": limit,
                "value": value,
                "unit": unit,
                "rule": rule,
                "article": library.article_id(rule),
                "note": pick.note,
                "line": line,
            }
        )
    return out
