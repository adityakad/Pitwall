"""Carries out the steps that pitwall.boxes reads, and writes the boxes for the web app.

    make atlas      (or: uv run python -m pitwall.solids)

`web/public/car.json` holds the car's measurements (pitwall.measures) and, for each box and
season, its corners and edges in mm after every step, so that the page can build it before your
eyes. It has numbers, names and article ids and no regulation text, and is committed like the web
app's other files about the rulebook. It records the sha256 of the PDFs it came from; a test
fails when `data/sources.json` moves on without it.

The geometry kernel (manifold3d, Apache 2.0) is only needed here: it is a development dependency,
and the live API runs without it.
"""

import json
import math
import re
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import numpy as np

from pitwall.atlas import source_hashes, write
from pitwall.boxes import WHEELBASE, Recipe, Step, positioned, read_recipes
from pitwall.library import Library
from pitwall.measures import APPENDIX, measures

CAR_PATH = Path("web/public/car.json")
FAR = 5000.0  # mm: beyond every box
BEND = 12  # degrees between two faces from which their edge is drawn: a curve is no edge
SMOOTH = 1.0  # mm that a drawn curve may differ from the exact one


def _solid(polygon: list[tuple[float, float]], step: Step, axis: str):
    """A drawing in a plane, extruded along the plane's axis."""
    from manifold3d import CrossSection, Manifold

    low, high = sorted((step.at, step.to))
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise([*polygon, polygon[0]]))
    round_the_left = polygon if area > 0 else polygon[::-1]  # the kernel wants it that way
    flat = Manifold.extrude(CrossSection([round_the_left]), high - low)
    # `extrude` draws in (u, v) and goes up along w: turn (u, v, w) into the car's axes
    turn = {
        "Z": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, low]],
        "Y": [[1, 0, 0, 0], [0, 0, 1, low], [0, 1, 0, 0]],
        "X": [[0, 0, 1, low], [1, 0, 0, 0], [0, 1, 0, 0]],
    }[axis]
    return flat.transform(np.array(turn, dtype=float))


def _plane(points) -> tuple[np.ndarray, np.ndarray]:
    a, b, c = (np.array(p, dtype=float) for p in points)
    normal = np.cross(b - a, c - a)
    return normal / np.linalg.norm(normal), a


class Workshop:
    """The results of the steps so far, by their number. Later boxes use some of earlier ones."""

    def __init__(self) -> None:
        self.steps: dict[str, Step] = {}
        self.made: dict[str, object] = {}

    def follow(self, recipe: Recipe) -> None:
        for step in recipe.steps:
            self.steps[step.ref] = step
            self.made[step.ref] = self._make(step)

    def _drawing(self, ref: str) -> Step:
        """The polygon or section under this number, also when its corners were rounded."""
        step = self.steps[ref]
        return self._drawing(step.uses[0]) if step.kind == "round" else step

    def _make(self, step: Step):
        from manifold3d import Manifold, OpType

        got = [self.made[ref] for ref in step.uses]
        if step.kind in ("polygon", "section", "plane"):
            return None  # nothing solid yet
        if step.kind in ("round", "cad"):
            return got[0] if got else None
        if step.kind == "extrude":
            drawing = self._drawing(step.uses[0])
            if drawing.kind == "section":
                return None  # a sheet, to cut with
            points = [tuple(p) for p in drawing.points]
            return _solid(points, _between(drawing, step), step.axis)
        if step.kind == "cuboid":
            low, high = np.min(step.points, axis=0), np.max(step.points, axis=0)
            return Manifold.cube((high - low).tolist()).translate(low.tolist())
        if step.kind == "cylinder":
            (centre,) = step.points
            count = max(96, math.ceil(2 * math.pi * step.radius / 30))
            angles = np.arange(count) / count * 2 * math.pi
            around = [
                (centre[0] + step.radius * math.cos(a), centre[1] + step.radius * math.sin(a))
                for a in angles
            ]
            return _solid(around, step, step.axis)
        if step.kind in ("cut", "cut_again"):
            points = step.points or self.steps[step.uses[1]].points
            normal, on = _plane(points)
            if normal @ np.array(step.away) > 0:
                normal = -normal  # it points to the side that is kept
            return got[0].trim_by_plane(normal.tolist(), float(normal @ on))
        if step.kind == "under":
            return got[0] - self._above(step.uses[1])
        if step.kind == "common":
            return Manifold.batch_boolean(got, OpType.Intersect)
        if step.kind == "without":
            return Manifold.batch_boolean(got, OpType.Subtract)
        if step.kind == "together":
            return Manifold.batch_boolean(got, OpType.Add)
        raise ValueError(step.kind)

    def _above(self, ref: str):
        """Everything above a sheet, to take away."""
        sheet = self.steps[ref]
        section = self._drawing(sheet.uses[0])
        line = [tuple(p) for p in section.points]
        return _solid(
            [*line, (line[-1][0], FAR), (line[0][0], FAR)], _between(section, sheet), sheet.axis
        )

    # --- to draw -----------------------------------------------------------------------------

    def picture(self, ref: str) -> dict | None:
        """What a step has made, on both sides of the car: a solid, a drawing or a sheet."""
        step = self.steps[ref]
        if (solid := self.made[ref]) is not None:
            return shape(solid)
        if step.kind in ("polygon", "section", "round"):
            drawing = self._drawing(ref)
            return _lines([_in_space(drawing, drawing.at)])
        if step.kind == "extrude":
            section = self._drawing(step.uses[0])
            near, far = _in_space(section, section.at), _in_space(section, step.to)
            return _lines([near, far, *([a, b] for a, b in zip(near, far, strict=True))])
        return None

    def blade(self, step: Step) -> dict | None:
        """The plane or the sheet a step cuts with, a little larger than what it cuts."""
        if step.kind == "under":
            return self.picture(step.uses[1])
        if step.kind not in ("cut", "cut_again"):
            return None
        normal, on = _plane(step.points or self.steps[step.uses[1]].points)
        box = np.array(self.made[step.uses[0]].bounding_box()).reshape(2, 3)
        return _lines([_slice(normal, on, box[0] - 60, box[1] + 60)])


def _between(drawing: Step, extrusion: Step) -> Step:
    return Step(drawing.ref, "extrude", at=drawing.at, to=extrusion.to)


def _in_space(drawing: Step, at: float) -> list[list[float]]:
    place = {"X": lambda u, v: [at, u, v], "Y": lambda u, v: [u, at, v]}
    turn = place.get(drawing.axis, lambda u, v: [u, v, at])
    return [turn(*p) for p in drawing.points]


def _slice(normal: np.ndarray, on: np.ndarray, low: np.ndarray, high: np.ndarray) -> list:
    """The part of a plane that lies in a block, as a closed line."""
    corners = [np.where([i & 1, i & 2, i & 4], high, low) for i in range(8)]
    found = []
    for i, a in enumerate(corners):
        for bit in (1, 2, 4):
            if i & bit:
                continue
            b = corners[i | bit]
            da, db = normal @ (a - on), normal @ (b - on)
            if da * db < 0:
                found.append(a + (b - a) * da / (da - db))
    middle = np.mean(found, axis=0)
    across = found[0] - middle
    up = np.cross(normal, across)
    found.sort(key=lambda p: math.atan2((p - middle) @ up, (p - middle) @ across))
    return [p.tolist() for p in [*found, found[0]]]


def _lines(lines: list[list]) -> dict:
    """Lines and their mirror image, as corners and the paths between them."""
    corners: dict[tuple[int, ...], int] = {}
    paths = []
    for side in (1, -1):
        for line in lines:
            points = [(round(x), side * round(y), round(z)) for x, y, z in line]
            path = [corners.setdefault(p, len(corners)) for p in points]
            if path not in paths:
                paths.append(path)
    return {"v": [n for corner in corners for n in corner], "e": paths, "t": []}


def shape(solid) -> dict:
    """A solid and its mirror image: corners, the edges to draw and the triangles to fill."""
    whole = (solid + solid.mirror([0, 1, 0])).simplify(SMOOTH)
    mesh = whole.to_mesh()
    points = np.asarray(mesh.vert_properties)[:, :3].round().astype(int)
    corners: dict[tuple[int, ...], int] = {}
    number = [corners.setdefault(tuple(p), len(corners)) for p in points.tolist()]
    triangles = [[number[i] for i in t] for t in np.asarray(mesh.tri_verts).tolist()]
    triangles = [t for t in triangles if len(set(t)) == 3]
    exact = np.array(list(corners), dtype=float)

    faces = defaultdict(list)
    for t in triangles:
        a, b, c = exact[t]
        normal = np.cross(b - a, c - a)
        size = np.linalg.norm(normal)
        if size < 1e-6:
            continue
        for k in range(3):
            faces[frozenset((t[k], t[(k + 1) % 3]))].append(normal / size)
    sharp = math.cos(math.radians(BEND))
    edges = [
        tuple(edge)
        for edge, normals in faces.items()
        if len(normals) != 2 or normals[0] @ normals[1] < sharp
    ]
    return {
        "v": [n for corner in corners for n in corner],
        "e": _paths(edges, exact),
        "t": [i for t in triangles for i in t],
    }


def _paths(edges: list[tuple[int, int]], points: np.ndarray) -> list[list[int]]:
    """Edges joined into long lines, without the corners a straight line doesn't need."""
    at = defaultdict(set)
    for a, b in edges:
        at[a].add(b)
        at[b].add(a)

    def straight(i: int) -> bool:
        if len(at[i]) != 2:
            return False
        a, b = (points[j] - points[i] for j in at[i])
        return a @ b < -math.cos(math.radians(BEND)) * np.linalg.norm(a) * np.linalg.norm(b)

    left = {frozenset(e) for e in edges}
    paths = []
    ends = [i for i in at if not straight(i)]
    for start in [*ends, *at]:
        for following in sorted(at[start]):
            if frozenset((start, following)) not in left:
                continue
            path = [start, following]
            left.discard(frozenset(path))
            while straight(path[-1]):
                onward = next((j for j in at[path[-1]] if frozenset((path[-1], j)) in left), None)
                if onward is None:
                    break
                left.discard(frozenset((path[-1], onward)))
                path.append(onward)
            paths.append(_thinned(path, points))
    return paths


def _thinned(path: list[int], points: np.ndarray) -> list[int]:
    """Douglas-Peucker: only the points that a line needs to stay within a millimetre or two."""
    if len(path) < 3:
        return path
    a, b = points[path[0]], points[path[-1]]
    along = (b - a) / (np.linalg.norm(b - a) or 1)
    away = [np.linalg.norm((points[i] - a) - ((points[i] - a) @ along) * along) for i in path[1:-1]]
    far = int(np.argmax(away))
    if away[far] <= 1.5 * SMOOTH:
        return [path[0], path[-1]]
    middle = far + 1
    return _thinned(path[: middle + 1], points)[:-1] + _thinned(path[middle:], points)


# --- in plain words ---------------------------------------------------------------------------


def _place(axis: str, value: float) -> str:
    """Where a plane lies, in words: "275 mm up", "1250 mm ahead of the front axle"."""
    mm = f"{abs(value):,.0f} mm"
    if axis == "Z":
        return f"{mm} up" if value > 0 else f"{mm} below the floor" if value else "at floor level"
    if axis == "Y":
        return f"{mm} out from the middle" if value else "along the car's middle"
    behind = value - WHEELBASE
    if behind > -900:
        behind_words = "behind" if behind >= 0 else "ahead of"
        return (
            f"{abs(behind):,.0f} mm {behind_words} the rear axle" if behind else "at the rear axle"
        )
    return f"{mm} {'behind' if value >= 0 else 'ahead of'} the front axle"


def describe(step: Step, before: dict[str, Step]) -> str:
    """An instruction in plain words. The rulebook's own are on the appendix's page."""
    many = len(step.points)
    if step.kind == "polygon":
        corners = many - 1 if step.points[0] == step.points[-1] else many
        return f"Draw a shape with {corners} corners, {_place(step.axis, step.at)}."
    if step.kind == "section":
        return f"Draw a line through {many} points, {_place(step.axis, step.at)}."
    if step.kind == "plane":
        return "Take the plane through three points, to cut others with."
    if step.kind == "extrude":
        what = (
            "line into a sheet" if _root(step, before).kind == "section" else "shape into a block"
        )
        return f"Pull the {what}, to {_place(step.axis, step.to)}."
    if step.kind == "cuboid":
        low, high = np.min(step.points, axis=0), np.max(step.points, axis=0)
        length, width, height = (f"{n:,.0f}" for n in high - low)
        return f"Take a block {length} mm long, {width} mm wide and {height} mm high."
    if step.kind == "cylinder":
        return f"Take a cylinder {2 * step.radius:,.0f} mm across."
    if step.kind in ("cut", "cut_again"):
        side = {
            (0, 0, -1): "below",
            (0, 0, 1): "above",
            (-1, 0, 0): "in front of",
            (1, 0, 0): "behind",
            (0, -1, 0): "on the inside of",
            (0, 1, 0): "outside",
        }[step.away]
        return f"Cut off everything {side} a plane."
    if step.kind == "under":
        return "Cut off everything above the sheet."
    if step.kind == "common":
        return "Keep only what they have in common."
    if step.kind == "without":
        return "Take the one out of the other."
    if step.kind == "together":
        return "Join the pieces into one."
    if step.kind == "round":
        return "Round off some edges. They are left square here."
    if step.kind == "cad":
        return "Use a surface that the FIA only gives as a CAD file. It is left out here."
    raise ValueError(step.kind)


def _root(step: Step, before: dict[str, Step]) -> Step:
    return _root(before[step.uses[0]], before) if step.uses else step


# --- the file ---------------------------------------------------------------------------------

_WORDS = {  # what the short forms in a box's name stand for
    "ERS": "Energy recovery system",
    "SM": "straight-mode",
    "CL": "centre",
    "IR": "infrared",
    "Mid": "middle part",
}


def plain_name(name: str) -> str:
    """ "Front Wing SM CL Fairing" -> "Front wing straight-mode centre fairing"."""
    words = " ".join(_WORDS.get(w, w.lower()) for w in name.split())
    return words[0].upper() + words[1:]


def moved(before, after) -> list[str]:
    """What is different about a box a season later, in plain words. Both are its right half."""
    (a, b), (c, d) = (_extent(solid) for solid in (before, after))
    behind, up, outward = c - a, d - b, d[1] - b[1]

    def words(by: float, more: str, less: str) -> str:
        return f"{abs(by):,.0f} mm {more if by > 0 else less}"

    out = []
    if round(behind[0]):
        out.append(f"It starts {words(behind[0], 'further back', 'further forward')}.")
    if round(up[0]):
        out.append(f"It ends {words(up[0], 'further back', 'further forward')}.")
    if round(outward):
        out.append(f"It is {words(outward, 'wider', 'narrower')} on each side.")
    if round(behind[2]):
        out.append(f"Its bottom is {words(behind[2], 'higher', 'lower')}.")
    if round(up[2]):
        out.append(f"Its top is {words(up[2], 'higher', 'lower')}.")
    was, now = (_litres(solid) for solid in (before, after))
    if not out and was != now:
        out.append(f"It ends in the same places, and holds {now:,} litres instead of {was:,}.")
    return out


def _extent(solid) -> np.ndarray:
    return np.array(solid.bounding_box()).reshape(2, 3)


def _litres(solid) -> float:
    """Of the whole box, or of one of the two."""
    return round(solid.volume() * (1 if _has_twin(solid) else 2) / 1e6, 1)


def _has_twin(solid) -> bool:
    """An endplate is one box on each side; the nose is a single one across the middle."""
    (_, left, _), (_, right, _) = _extent(solid)
    return bool(left >= 1 or right <= -1)


def make(appendix: str) -> tuple[Workshop, list[Recipe], dict[str, object]]:
    """Follow every recipe. The last: the finished right half of each box with a place."""
    recipes = [r for r in read_recipes(appendix) if not r.loose]
    shop = Workshop()
    for recipe in recipes:
        shop.follow(recipe)
    done = {}
    for recipe in positioned(recipes):
        last = next(s for s in reversed(recipe.steps) if shop.made[s.ref] is not None)
        done[recipe.code] = shop.made[last.ref]
    return shop, recipes, done


# "must lie in its entirety within X", "within: i. a cuboid of [...] ii. X", "must conform to X";
# but not "must not lie within X", nor "a point that lies in X"
_FITS = (
    r"(?:(?:(?<!\bnot )(?<!\bthat )\blies?|\bremain"
    r"|(?<!\brequired to )\bbe (?:installed|contained|fully))"
    r"(?: in (?:its|their) entirety)?:? (?:i\. )?(?:with)?in:? (?:both )?(?:i\. )?"
    r"(?:an? [^.;:]*?(?:\band|\bof|\]\.? ii\.) )?|\bconform to )"
)


def rules_about(
    library: Library, codes: list[str], year: int
) -> dict[str, tuple[list[str], list[str]]]:
    """For each box: the articles that say what has to fit in it, and others that name it."""
    texts = {}
    for eid in library.rulebook(year):
        if eid.startswith("technical:C"):
            text = " ".join(library.text(eid).split()).replace("\N{MINUS SIGN}", "-")
            texts[eid] = re.sub(r"(R[VS]-[A-Z-]*)- (?=[A-Z])", r"\1-", text)
    out = {}
    for code in codes:
        mention = re.compile(rf"{code}\b(?!-)")
        inside = re.compile(rf"{_FITS}{code}\b(?!-)")
        found = [eid for eid, text in texts.items() if mention.search(text)]
        fits = [eid for eid in found if inside.search(texts[eid])]
        out[code] = (fits, [eid for eid in found if eid not in fits][:3])
    return out


def build(library: Library, years: tuple[int, ...] = (2026, 2027)) -> dict:
    """Both seasons' boxes with all their steps, and the car's measurements."""
    pictures: dict[str, int] = {}  # a shape that comes back is kept once

    def keep(picture: dict | None) -> int | None:
        if picture is None:
            return None
        return pictures.setdefault(json.dumps(picture, separators=(",", ":")), len(pictures))

    seasons = {}
    earlier: dict[str, object] = {}
    for year in years:
        appendix = library.in_force(APPENDIX, year)
        shop, recipes, done = make(library.text(appendix))
        rules = rules_about(library, list(done), year)
        boxes = []
        for recipe in recipes:
            if (solid := done.get(recipe.code)) is None:
                continue
            steps, unused = [], []
            for step in recipe.steps:
                unused = [r for r in unused if r not in step.uses]
                steps.append(
                    {
                        "ref": step.ref,
                        "kind": step.kind,
                        "text": describe(step, shop.steps),
                        "made": keep(shop.picture(step.ref)),
                        "from": [keep(shop.picture(r)) for r in step.uses],
                        "beside": [keep(shop.picture(r)) for r in unused],
                        "blade": keep(shop.blade(step)),
                    }
                )
                unused.append(step.ref)
            twin = _has_twin(solid)
            low, high = _extent(solid)
            size = high - low if twin else (high - low) * [1, 2, 1]
            was = earlier.get(recipe.code)
            boxes.append(
                {
                    "code": recipe.code,
                    "name": plain_name(recipe.name),
                    "section": recipe.section,
                    "size": [round(float(n)) for n in size],  # length, width, height in mm
                    "twin": twin,
                    "litres": _litres(solid),
                    "shape": keep(shape(solid)),
                    "rules": [[eid, library.article_id(eid)] for eid in rules[recipe.code][0]],
                    "named": [[eid, library.article_id(eid)] for eid in rules[recipe.code][1]],
                    "moved": moved(was, solid) if was is not None else [],
                    # its end is given by a CAD file, not in the text: drawn longer than it is
                    "open": any(s.kind == "cad" for s in recipe.steps),
                    "steps": steps,
                }
            )
        extents = {code: _extent(solid + solid.mirror([0, 1, 0])) for code, solid in done.items()}
        seasons[year] = {
            "appendix": appendix,
            "measures": measures(library, year, extents, {c: r for c, (r, _) in rules.items()}),
            "boxes": boxes,
            "gone": [plain_name(r.name) for r in recipes if r.code in earlier.keys() - done.keys()],
        }
        earlier = done
    return {"seasons": seasons, "pictures": [json.loads(p) for p in pictures]}


def main() -> None:
    from pitwall.config import get_settings

    settings = get_settings()
    library = Library.load(settings.chunks_path, settings.sources_path)
    content = {"sources": source_hashes(settings.sources_path), **build(library)}
    write(CAR_PATH, content)
    for year, season in content["seasons"].items():
        print(year, len(season["boxes"]), "boxes,", len(season["measures"]), "measurements")
    print(f"{CAR_PATH}: {CAR_PATH.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
