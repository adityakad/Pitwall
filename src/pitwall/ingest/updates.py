"""Has the FIA published a newer issue than the ones pinned in data/sources.json?

The FIA lists every issue on one page. A daily workflow (.github/workflows/rulebooks.yml) looks
there, and prepares the update for the owner to approve (`pitwall.update`).
"""

import re
import urllib.request
from collections.abc import Iterable, Mapping
from datetime import date
from itertools import groupby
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
    Also the same issue at another address, if the pinned one is gone: the FIA has replaced it.

    Raises if a pinned issue isn't listed: then the page or its file names have changed, and
    finding nothing new would mean nothing.
    """
    published = list(published)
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
    urls = {i.url for i in published}
    return [
        issue
        for rulebook, issue in sorted(latest.items())
        if issue.season >= first
        and (
            rulebook not in have
            or issue.number > have[rulebook].number
            or have[rulebook].url not in urls
        )
    ]


def pinned(sources: Mapping) -> list[Issue]:
    """The issues in data/sources.json."""
    issues = [i for d in sources["documents"] if (i := issue_of(d["url"]))]
    if len(issues) != len(sources["documents"]):
        raise ValueError("data/sources.json has a file name this check can't read")
    return issues


def published() -> list[Issue]:
    """Every issue on the FIA's page."""
    request = urllib.request.Request(LISTING, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return listed(response.read().decode("utf-8", "replace"))


def one_before(issue: Issue, issues: Iterable[Issue]) -> Issue:
    """The issue it replaced, to rehearse an update with."""
    older = [i for i in issues if (i.season, i.key) == issue[:2] and i.number < issue.number]
    if not older:
        raise LookupError(f"{LISTING} lists nothing before {issue.name}")
    return max(older, key=lambda i: i.number)


def pin(sources: Mapping, issue: Issue, sha256: str) -> dict:
    """data/sources.json with this issue in the place of the one it has of the same rulebook."""
    renewed = {
        "filename": issue.url.rsplit("/", 1)[1],
        "url": issue.url,
        "sha256": sha256,
    }
    rulebook = (issue.season, issue.key)
    return {
        **sources,
        "documents": [
            {**d, **renewed} if (d["season"], d["key"]) == rulebook else d
            for d in sources["documents"]
        ],
    }


def with_edition(regulations_ts: str, sources: Mapping) -> str:
    """web/lib/regulations.ts for these issues. The web app asks for the texts by the name of their
    edition, so that no cache shows old ones."""
    documents = sources["documents"]
    first = min(d["season"] for d in documents)
    name = edition((d["url"] for d in documents), sources.get("season", first))
    text, found = re.subn(r'(?<=const EDITION = ")[^"]*', name, regulations_ts)
    if found != 1:
        raise ValueError("web/lib/regulations.ts has no EDITION to change")
    return text


def with_issue(readme: str, issue: Issue) -> str:
    """The README, with this issue in its table of source documents: a row for each section, a
    column for each season."""
    [letter] = [letter for letter, section in SECTIONS.items() if section.key == issue.key]
    says = f"Issue {issue.number:02d}"
    if m := re.search(r"_(\d{4})-(\d\d)-(\d\d)[^/]*$", issue.url):
        day = date(int(m[1]), int(m[2]), int(m[3]))
        says += f", {day.day} {day:%B %Y}"
    lines, column = readme.split("\n"), None
    for n, line in enumerate(lines):
        cells = line.split(" | ")
        if line.startswith("| Section |"):
            column = next(
                (i for i, c in enumerate(cells) if c.strip(" |") == str(issue.season)), None
            )
        elif column and line.startswith(f"| {letter}: "):
            cells[column] = says + (" |" if column == len(cells) - 1 else "")
            lines[n] = " | ".join(cells)
            break
    return "\n".join(lines)
