"""Has the FIA published a newer issue than the ones pinned in data/sources.json?

The FIA lists every issue on one page. A weekly workflow (.github/workflows/rulebooks.yml) runs
`python -m pitwall.ingest check` and opens a GitHub issue with what it prints.
"""

import json
import re
import urllib.request
from collections.abc import Iterable
from itertools import groupby
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urljoin

from pitwall.ingest.download import USER_AGENT
from pitwall.ingest.sections import SECTIONS

LISTING = "https://www.fia.com/regulation/category/110"
_NAMES = {section.key: section.name for section in SECTIONS.values()}
_FILE = re.compile(
    r"fia_(?P<season>\d{4})_f1_regulations_-_section_(?P<section>[a-f])_[a-z0-9_-]+_iss_?"
    r"(?P<number>\d+)[^/]*\.pdf$",
    re.IGNORECASE,
)


class Issue(NamedTuple):
    season: int
    key: str
    number: int
    url: str

    @property
    def name(self) -> str:
        return f"{self.season} {_NAMES[self.key]} Regulations, Issue {self.number:02d}"


def issue_of(url: str) -> Issue | None:
    """The issue a PDF address stands for, by the FIA's file name."""
    m = _FILE.search(url)
    if not m:
        return None
    return Issue(int(m["season"]), SECTIONS[m["section"].upper()].key, int(m["number"]), url)


def edition(urls: Iterable[str], season: int) -> str:
    """Which files the texts are from, and which season they are read for:
    "2026-09-21-2027-02-05" stands for Issue 09 of the 2026 Sporting Regulations, Issue 21 of the
    Technical ones, and so on. "-in-2027" follows once a later season than the first is current,
    as the same files then say something else."""
    issues = sorted(i for url in urls if (i := issue_of(url)))
    files = "-".join(
        f"{year}-" + "-".join(f"{i.number:02d}" for i in found)
        for year, found in groupby(issues, key=lambda i: i.season)
    )
    first = issues[0].season if issues else season
    return files if season <= first else f"{files}-in-{season}"


def listed(html: str) -> list[Issue]:
    links = re.findall(r'href="([^"]+\.pdf)"', html)
    return [i for link in links if (i := issue_of(urljoin(LISTING, link)))]


def newer(pinned: Iterable[Issue], published: Iterable[Issue]) -> list[Issue]:
    """The latest issue of every rulebook that is ahead of the pinned one, or not pinned at all.

    Raises if a pinned issue isn't listed: then the page or its file names have changed, and
    finding nothing new would mean nothing.
    """
    have = {(i.season, i.key): i for i in pinned}
    latest: dict[tuple[int, str], Issue] = {}
    for issue in published:
        rulebook = (issue.season, issue.key)
        if rulebook not in latest or issue.number > latest[rulebook].number:
            latest[rulebook] = issue
    missing = [i.name for k, i in have.items() if k not in latest or latest[k].number < i.number]
    if missing:
        raise LookupError(f"{LISTING} doesn't list {', '.join(missing)}: has the page changed?")
    first = min(season for season, _ in have)
    return [
        issue
        for (season, key), issue in sorted(latest.items())
        if season >= first
        and ((season, key) not in have or issue.number > have[season, key].number)
    ]


def report(issues: list[Issue]) -> str:
    """A title, then what to do, for the GitHub issue."""
    names = "; ".join(i.name for i in issues)
    links = "\n".join(f"- [{i.name}]({i.url})" for i in issues)
    return f"""New from the FIA: {names}

{links}

PitWall still answers from the issues in `data/sources.json`. To update it: put the new address, \
file name and hash there, run `make download ingest index atlas`, check the tests and the eval, \
and change `EDITION` in `web/lib/regulations.ts` so that no page shows old text from a cache.
"""


def check(manifest: Path) -> str | None:
    """What to tell the owner, or None if the pinned issues are the latest."""
    documents = json.loads(manifest.read_text())["documents"]
    pinned = [i for d in documents if (i := issue_of(d["url"]))]
    if len(pinned) != len(documents):
        raise ValueError(f"{manifest} has a file name this check can't read")
    request = urllib.request.Request(LISTING, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        found = newer(pinned, listed(response.read().decode("utf-8", "replace")))
    return report(found) if found else None
