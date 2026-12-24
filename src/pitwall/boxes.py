"""The boxes a car has to fit in, built by following the rulebook's own instructions.

The rules hardly describe a wing. They describe a box, a "Reference Volume", and say that the
wing must lie inside it. Appendix C2 tells how to make each box, step by step: a polygon through
these points, extruded to Z = 275, trimmed by the plane through these three points...

`read_recipes` reads those steps, and pitwall.solids carries them out. A step in words this
module doesn't know raises an error: a new issue of the rules must not draw a wrong box quietly.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

Point = tuple[float, ...]

# Where the rulebook's planes lie, in mm behind the front axle. The rules only say between which
# limits: the cell starts up to 150 mm ahead of the front axle (C2.3.4), the cockpit ends
# 1830-2030 mm behind that (C2.3.5), the wheelbase is at most 3400 mm (C2.3.3), the engine is
# mounted at least 360 mm behind the cockpit (C2.3.6). Where there is room: halfway. No rule
# places the final drive, so it is drawn on the rear axle.
WHEELBASE = 3400
PLANES = {
    "XF": 0.0,
    "XA": -75.0,
    "XC": -75.0 + 1930,
    "XPU": -75.0 + 1930 + 360,
    "XR": float(WHEELBASE),
    "XDIF": float(WHEELBASE),
}

# Made otherwise than by the steps below: a body with curved, changing sections (13), and
# surfaces and profiles that say where a panel must be, not what fits (34-37).
NOT_BOXES = ("RV-CH-FRONT-MIN", "RS-INTSN-LAM-FWD", "RS-INTSN-LAM-RWD")

_MINUS = str.maketrans({"\N{MINUS SIGN}": "-", "\N{EN DASH}": "-"})
_HEADING = re.compile(r"^(\d+) (.+?) \((R[VS]-[A-Z0-9-]+)\)$", re.MULTILINE)
_STEP = re.compile(r"(?:^|(?<= ))(\d+\.\d+) (?=[A-Z])")
_BRACKET = re.compile(r"\[([^\]]+)\]")
_VALUE = re.compile(r"(?:(X[A-Z]*|Y|Z)(?: ?= ?(-?[\d.]+))?|(-?[\d.]+))")
_REF = re.compile(r"\N{SECTION SIGN}([\d.]*\d)")
_NAMED = re.compile(  # "The fully defined volume in §6.2 is “RV-FLOOR-FOOT”."
    r"(?:The f|(?<=\d )The f)ully defined (?:volume|plane) in \N{SECTION SIGN}\S+ is “[^”]+”\.? ?"
)
_AWAY = {  # the material that is discarded lies in this direction
    "below": (0, 0, -1),
    "above": (0, 0, 1),
    "forward": (-1, 0, 0),
    "ahead": (-1, 0, 0),
    "rearward": (1, 0, 0),
    "inboard": (0, -1, 0),  # towards the middle, on the car's right-hand side
    "outboard": (0, 1, 0),
}
_SIDE = rf"all material ({'|'.join(_AWAY)})"


class UnknownStepError(ValueError):
    """The rules describe a box in words this module doesn't know."""


@dataclass(frozen=True)
class Step:
    """One instruction. `uses`: the earlier steps whose result it works on, that one first."""

    ref: str  # "4.3"
    kind: str
    uses: tuple[str, ...] = ()
    axis: str = ""
    at: float = 0.0  # where a drawing lies along `axis`
    to: float = 0.0  # how far it is extruded
    points: tuple[Point, ...] = ()
    away: tuple[int, int, int] = (0, 0, 0)
    radius: float = 0.0


@dataclass
class Recipe:
    code: str  # "RV-FLOOR-BODY"
    name: str  # "Floor Body"
    section: int
    steps: list[Step] = field(default_factory=list)
    loose: bool = False  # a small part that may sit anywhere: it has a size and no place


def _x(plane: str, value: float) -> float:
    if plane == "X":
        return value
    if plane not in PLANES:
        raise UnknownStepError(f"unknown plane {plane}")
    return PLANES[plane] + value


def _coordinates(text: str, names: tuple[str, ...]) -> Point:
    """ "XF = -1250, 100, 0" -> (-1250, 100, 0). `names`: what a bare number stands for."""
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != len(names):
        raise UnknownStepError(f"[{text}] should have {len(names)} coordinates")
    out = []
    for part, name in zip(parts, names, strict=True):
        if not (found := _VALUE.fullmatch(part)):
            raise UnknownStepError(f"can't read {part!r} in [{text}]")
        axis = found[1] or name
        value = float(found[2] or found[3] or 0)
        out.append(_x(axis, value) if axis.startswith("X") else value)
    return tuple(out)


def _points(text: str, names: tuple[str, ...]) -> tuple[Point, ...]:
    return tuple(_coordinates(inside, names) for inside in _BRACKET.findall(text))


def _away(side: str, points: tuple[Point, ...]) -> tuple[int, int, int]:
    x, y, z = _AWAY[side]
    left = min(p[1] for p in points) < 0
    return (x, -y if left else y, z)


def _names(bracket: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in bracket.split(","))


def _cuts(ref: str, text: str, start: str) -> list[Step]:
    """ "trimmed with the following planes: a. ... i. [three points]. b. ..." -> one step each."""
    steps, last = [], start
    for n, item in enumerate(re.split(r"(?:^| )[a-c]\. (?=[Aa] plane)", text)[1:], start=1):
        head, _, points = item.partition(" i. ")
        named = _BRACKET.search(head)
        names = _names(named[1]) if named else ("X", "Y", "Z")
        side = re.search(_SIDE, head)
        if not side or len(found := _points(points, names)) != 3:
            raise UnknownStepError(f"{ref}: {item}")
        steps.append(
            Step(f"{ref}{'abc'[n - 1]}", "cut", (last,), points=found, away=_away(side[1], found))
        )
        last = steps[-1].ref
    return steps


def _read_step(ref: str, text: str) -> list[Step]:
    refs = tuple(_REF.findall(text))
    side = re.search(_SIDE, text)
    away = _AWAY[side[1]] if side else (0, 0, 0)

    if drawing := re.match(
        r"On (?:a|the) plane (?:through )?(X[A-Z]*|Y|Z) ?= ?(-?[\d.]+), an? "
        r"(simple, closed polygon|section) whose edges pass through the following "
        r"\[([^\]]+)\] vertices sequentially: (.+)",
        text,
    ):
        plane, value, shape, names, points = drawing.groups()
        at = _x(plane, float(value)) if plane.startswith("X") else float(value)
        kind = "polygon" if shape.endswith("polygon") else "section"
        return [Step(ref, kind, axis=plane[0], at=at, points=_points(points, _names(names)))]
    if extruded := re.search(
        r"extruded along ([XYZ]) to (X[A-Z]*|Y|Z) ?= ?(-?[\d.]+)", text, re.IGNORECASE
    ):
        axis, plane, value = extruded.groups()
        to = _x(plane, float(value)) if plane.startswith("X") else float(value)
        return [Step(ref, "extrude", refs, axis=axis, to=to)]
    if "axis-aligned cuboid" in text.replace("axis aligned", "axis-aligned"):
        return [Step(ref, "cuboid", points=_points(text, ("X", "Y", "Z")))]
    if cylinder := re.match(
        r"A cylinder of diameter ([\d ,]+?) ?mm,? centred on the ([XY])-Aligned axis "
        r"\[([^\]]+)\] = \[([^\]]+)\], extruded between [XY] = (-?[\d.]+),? to [XY] = (-?[\d.]+)",
        text,
    ):
        diameter, axis, names, centre, at, to = cylinder.groups()
        return [
            Step(
                *(ref, "cylinder"),
                axis=axis,
                at=float(at),
                to=float(to),
                points=(_coordinates(centre, _names(names)),),
                radius=float(re.sub(r"[ ,]", "", diameter)) / 2,
            )
        ]
    if re.search(r"Edge Radius|fillet|chamfer|convex radius", text):
        return [Step(ref, "round", refs[:1])]  # a corner of some mm: left square
    if "RS-PU-FWD-ERS" in text:
        return [Step(ref, "cad", refs[:1])]  # a surface that only exists as a CAD file
    if re.match(r"A plane through the following three points", text):
        return [Step(ref, "plane", points=_points(text, ("X", "Y", "Z")))]
    if "with the following planes" in text:
        return _cuts(ref, text, refs[0])
    if "plane passing through the following three points" in text and side:
        found = _points(text, ("X", "Y", "Z"))
        return [Step(ref, "cut", refs[:1], points=found, away=_away(side[1], found))]
    if re.search(r"trimmed (?:using|with) the plane defined in", text) and side:
        return [Step(ref, "cut_again", refs, away=away)]
    if "all material above the sheet discarded" in text:
        return [Step(ref, "under", refs[:2])]
    if re.search(r"non-\s?overlapping regions discarded", text, re.IGNORECASE):
        return [Step(ref, "common", refs)]
    if "cylinder and all overlapping regions discarded" in text:
        both = refs[:2] if re.match(r"Once the volume", text) else (refs[1], refs[0])
        return [Step(ref, "without", both)]
    if "subtracted from the volume defined in" in text:
        return [Step(ref, "without", (refs[-1], *refs[:-1]))]
    if re.search(r"united to create|combined to make one", text):
        return [Step(ref, "together", refs)]
    if re.match(r"The fully defined volume|The Reference Surface|RV-BODY-FRONT is further", text):
        return []  # a name for what is there already
    raise UnknownStepError(f"{ref}: {text[:160]}")


def _table(text: str) -> list[Recipe]:
    """The stays, brackets and fairings: a row each, with two corners of a cuboid or of more."""
    recipes = []
    rows = re.findall(r"^\| (\d+) \| ([^|]+) \| “([^”]+)” \| ([^|]+) \| ([^|]+) \|$", text, re.M)
    section = re.search(r"^\| (\d+)\. \| Name \| Code \(RV-\)", text, re.M)
    for number, name, code, *corners in rows:
        if section is None or not re.fullmatch(r"(?:(?:[a-c]\) )?\[[^\]]+\] ?)+", corners[0]):
            continue  # the next table, of surfaces
        first, second = (_BRACKET.findall(c) for c in corners)
        ref = f"{section[1]}.{number}"
        steps = [
            Step(
                f"{ref}{'abc'[n] if len(first) > 1 else ''}",
                "cuboid",
                points=(_coordinates(a, ("X", "Y", "Z")), _coordinates(b, ("X", "Y", "Z"))),
            )
            for n, (a, b) in enumerate(zip(first, second, strict=True))
        ]
        if len(steps) > 1:
            steps.append(Step(ref, "together", tuple(s.ref for s in steps)))
        loose = "X" not in corners[0]
        code = "RV-" + re.sub(r"\s", "", code)
        recipes.append(Recipe(code, name.strip(), int(section[1]), steps, loose))
    return recipes


def read_recipes(appendix: str) -> list[Recipe]:
    """How to make each box of Appendix C2, in its order."""
    text = appendix.translate(_MINUS)
    headings = list(_HEADING.finditer(text))
    recipes = []
    for n, heading in enumerate(headings):
        name = re.sub(r" (?:Reference (?:Volume|Section)|Device)$", "", heading[2])
        recipe = Recipe(heading[3], name, int(heading[1]))
        if recipe.code in NOT_BOXES:
            continue
        end = headings[n + 1].start() if n + 1 < len(headings) else len(text)
        body = re.split(r"^\d+ (?:Stay|Reference) ", text[heading.end() : end], flags=re.M)[0]
        parts = _STEP.split(_NAMED.sub("", " ".join(body.split())))[1:]
        for ref, words in zip(parts[::2], parts[1::2], strict=True):
            if ref.startswith(f"{recipe.section}."):
                recipe.steps += _read_step(ref, words)
        recipe.loose = "sensor" in recipe.name.lower()
        recipes.append(recipe)
    return recipes + _table(text)


def positioned(recipes: Iterable[Recipe]) -> list[Recipe]:
    """Those with a place on the car, and more to them than a plane to cut others with."""
    return [r for r in recipes if not r.loose and any(s.kind != "plane" for s in r.steps)]
