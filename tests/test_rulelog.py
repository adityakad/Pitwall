"""The rulebook log: every issue the FIA lists, and what each one changed."""

import json
from pathlib import Path

import pytest

from pitwall import rulelog
from pitwall.excerpts import Words
from pitwall.ingest.build import Rulebook
from pitwall.ingest.models import DocumentInfo
from pitwall.ingest.updates import Issue, issue_of
from pitwall.rulelog import Changed, Logged, before, history, load, missing, shorten, slug_of
from test_editions import FUEL, GRID, SEALS, TYRES, rulebook

BASE = "https://www.fia.com/system/files/documents/"


def file(season: int, number: int, date: str, section: str = "b_sporting") -> str:
    return f"{BASE}fia_{season}_f1_regulations_-_section_{section}_-_iss_{number:02d}_-_{date}.pdf"


FIRST = file(2026, 1, "2024-10-17")
SECOND = file(2026, 2, "2026-06-01")
THIRD = file(2026, 3, "2026-10-01")
NEXT = file(2027, 1, "2026-08-01")
RULES = {
    FIRST: {"B5.1.1": GRID, "B5.1.2": FUEL, "B5.1.3": TYRES},
    SECOND: {"B5.1.1": FUEL, "B5.1.2": TYRES.replace("two", "three")},  # the grid rule goes
    THIRD: {"B5.1.1": FUEL, "B5.1.2": TYRES.replace("two", "three"), "B5.1.3": SEALS},
    NEXT: {"B5.1.1": FUEL, "B5.1.2": TYRES.replace("two", "four")},
}


def book(name: str) -> Rulebook:
    issue = issue_of(name)
    doc = DocumentInfo(
        key="sporting",
        section="B",
        title=f"{issue.season} F1 Regulations - Section B [Sporting]",
        issue=f"Issue {issue.number:02d}",
        filename=name,
    )
    [rules] = [rules for url, rules in RULES.items() if url.endswith(name)]
    later = {"in_2028": {"B5.1.1": GRID}} if issue.season == 2026 else {}
    return Rulebook(doc, 90 + issue.number, rulebook(rules, doc.title, **later), [])


@pytest.fixture
def site(tmp_path, monkeypatch) -> list[str]:
    """An empty project, and the FIA's page with a list of files that a test can change."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    Path("web/data").mkdir(parents=True)
    listed = [NEXT, SECOND, FIRST, SECOND]  # the page repeats some
    monkeypatch.setattr(rulelog, "published", lambda: [issue_of(u) for u in listed])
    monkeypatch.setattr(rulelog, "fetch", lambda url, target: target.touch())
    monkeypatch.setattr(rulelog.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        rulelog, "read_rulebooks", lambda files, urls: [book(f.name) for f in files]
    )
    monkeypatch.setattr("sys.argv", ["rulelog"])
    return listed


def files() -> dict[str, str]:
    return {str(p): p.read_text() for p in sorted(Path("web/data").rglob("*.json"))}


def test_each_issue_is_compared_with_the_one_before_it(site):
    rulelog.main()
    log = {e.slug: e for e in load()}
    assert list(log) == ["2026-sporting-01", "2026-sporting-02", "2027-sporting-01"]  # by date
    first, second, later = log.values()
    assert (first.before, first.why, first.rules, first.pages) == (None, "first", 3, 91)
    assert (second.before, second.date, second.rules) == ("2026-sporting-01", "2026-06-01", 2)
    assert (second.amended, second.moved, second.removed, second.new) == (1, 1, 1, 0)
    # a new season's first issue starts from the rulebook of the season before
    assert (later.before, later.amended) == ("2026-sporting-02", 1)
    # which also announces a rule for 2028: that isn't gone
    assert (later.removed, later.new) == (0, 0)


def test_the_changes_of_an_issue_are_in_a_file_of_their_own(site):
    rulelog.main()
    assert not Path("web/data/log/2026-sporting-01.json").exists()
    changes = json.loads(Path("web/data/log/2026-sporting-02.json").read_text())
    tyres = next(c for c in changes if c["kind"] == "amended")
    assert (tyres["entry"], tyres["before"], tyres["was"], tyres["article"]) == (
        "sporting:B5.1.2",
        "sporting:B5.1.3",
        "B5.1.3",
        "B5.1.2",
    )
    assert {"text": "two", "change": "removed"} in tyres["words"]
    assert {"text": "three", "change": "added"} in tyres["words"]


def test_a_new_issue_adds_a_line_and_leaves_the_others_alone(site):
    rulelog.main()
    earlier = files()
    site.insert(0, THIRD)
    rulelog.main()
    now = files()
    assert set(now) - set(earlier) == {"web/data/log/2026-sporting-03.json"}
    assert all(
        now[name] == text for name, text in earlier.items() if name.startswith("web/data/log/")
    )
    assert [e.slug for e in load()][-1] == "2026-sporting-03"
    # next season's first issue is from before it, and stays compared with the second
    assert [e.before for e in load() if e.season == 2027] == ["2026-sporting-02"]


def test_nothing_new_changes_nothing_and_the_latest_again_comes_out_the_same(site, monkeypatch):
    rulelog.main()
    earlier = files()
    monkeypatch.setattr("sys.argv", ["rulelog", "--again", "2026-sporting"])
    rulelog.main()
    assert files() == earlier
    monkeypatch.setattr(rulelog, "add", None)  # not called
    monkeypatch.setattr("sys.argv", ["rulelog"])
    rulelog.main()
    assert files() == earlier


def test_a_page_without_issues_is_an_error(site):
    site.clear()
    with pytest.raises(LookupError, match="has the page changed"):
        rulelog.main()


def test_a_file_that_the_fia_replaces_is_read_again():
    issue = issue_of(SECOND)
    have = Logged(
        slug=slug_of(issue), season=2026, document="sporting", number=2, date="x", url=SECOND
    )
    again = issue_of(SECOND.replace(".pdf", "_0.pdf"))
    assert missing([have], [issue]) == []
    assert missing([have], [again, issue]) == []  # the page has both
    assert missing([have], [again]) == [again]


def test_the_issue_before():
    issues = [issue_of(u) for u in (FIRST, SECOND, THIRD, NEXT)]
    first, second, third, later = issues
    assert before(first, issues) is None
    assert before(third, issues) == second
    assert before(later, issues) == second  # the third came after it
    missing_one = [first, third]
    assert before(third, missing_one) == first


def test_rules_that_were_numbered_differently_are_not_compared(site):
    site[:] = [
        file(2026, 2, "2024-12-11", "d_financial_regulations_-_f1_teams"),
        file(2026, 1, "2024-10-17", "d_financial_regulations_-_f1_teams"),
    ]
    rulelog.main()
    assert [(e.why, e.before, e.rules) for e in load()] == [
        ("first", None, None),
        ("numbers", None, None),
    ]
    assert not list(Path("web/data/log").glob("*"))


def test_a_long_list_of_edits_is_cut_between_two_of_them():
    edit = [
        Words(text="word " * 60),
        Words(text="two", change="removed"),
        Words(text="three", change="added"),
    ]
    words, more = shorten(edit * 6)
    assert more == 4 and words == edit * 2 + edit[:1]
    assert shorten(edit) == (edit, 0)


def change(kind: str, entry: str, before: str | None = None) -> Changed:
    return Changed(kind=kind, entry=entry, before=before, article="", chapter="", page=1)


def test_a_rule_keeps_its_story_when_its_number_changes():
    def issue(season: int, number: int, before: str | None) -> Logged:
        slug = slug_of(Issue(season, "sporting", number, ""))
        return Logged(
            slug=slug,
            season=season,
            document="sporting",
            number=number,
            date="",
            url="",
            before=before,
        )

    log = [
        issue(2026, 1, None),
        issue(2026, 2, "2026-sporting-01"),
        issue(2026, 3, "2026-sporting-02"),
        issue(2027, 1, "2026-sporting-02"),
    ]
    found = history(
        log,
        {
            "2026-sporting-02": [
                change("amended", "a"),
                change("new", "b"),
                change("amended", "x"),
                change("new", "a@2027"),  # only announced: a rule of next season's rulebook
            ],
            # the first rule goes, and the one after it takes its number
            "2026-sporting-03": [change("removed", "a"), change("moved", "a", "b")],
            "2027-sporting-01": [change("amended", "c", "a")],
        },
    )
    assert found["2026"] == {
        "a": [["2026-sporting-03", "moved"], ["2026-sporting-02", "new", "b"]],
        "x": [["2026-sporting-02", "amended"]],
        "a@2027": [["2026-sporting-02", "new"]],
    }
    assert found["2027"] == {
        "b": [["2026-sporting-02", "new"]],
        "c": [["2027-sporting-01", "amended"], ["2026-sporting-02", "amended", "a"]],
        "x": [["2026-sporting-02", "amended"]],
    }
