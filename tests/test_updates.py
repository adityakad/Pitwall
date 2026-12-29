import json
import re
from pathlib import Path

import pytest

from pitwall.ingest.updates import (
    Issue,
    edition,
    issue_of,
    listed,
    newer,
    one_before,
    pin,
    pinned,
    with_edition,
    with_issue,
)

BASE = "https://www.fia.com/system/files/documents/"


def issue(season: int, key: str, number: int) -> Issue:
    return Issue(season, key, number, f"{BASE}{season}-{key}-{number}.pdf")


PINNED = [issue(2026, "sporting", 9), issue(2026, "technical", 21), issue(2027, "technical", 5)]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("fia_2027_f1_regulations_-_section_c_technical_-_iss_05_-_2026-12-10.pdf", (2027, 5)),
        ("fia_2027_f1_regulations_-_section_c_technical_-_iss_2_-_2026-08-05_0.pdf", (2027, 2)),
        ("fia_2026_f1_regulations_-_section_c_technical_-_iss11_-_2025-02-26.pdf", (2026, 11)),
    ],
)
def test_the_issue_is_read_from_the_fias_file_names(name, expected):
    found = issue_of(BASE + name)
    assert (found.season, found.number, found.key) == (*expected, "technical")


@pytest.mark.parametrize(
    ("name", "key", "number"),
    [
        ("2027 a_general_provisions_-_iss_01_-_x.pdf", "general", 1),
        ("2026 a_general_regulatory_provisions_iss02.pdf", "general", 2),
        ("2026 d_financial_-_f1_teams_-_iss_08.pdf", "financial", 8),
        ("2026 d_financial_f1_teams_iss_04.pdf", "financial", 4),
        ("2026 e_financial_-_pu_manufacturers_-_iss_7.pdf", "pu-financial", 7),
        ("2027 f_operational_-_iss_02_-_x.pdf", "operational", 2),
    ],
)
def test_every_section_is_known_in_all_its_spellings(name, key, number):
    season, rest = name.split(" ")
    found = issue_of(f"{BASE}fia_{season}_f1_regulations_-_section_{rest}")
    assert (found.season, found.key, found.number) == (int(season), key, number)


def test_other_documents_on_the_page_are_left_out():
    html = f"""
    <a href="/system/files/documents/fia_2027_f1_regulations_-_section_b_sporting_-_iss_02_-_x.pdf">
    <a href="{BASE}fia_2027_f1_regulations_-_summary_of_changes_-_iss_02_-_2026-12-10.pdf">
    <a href="{BASE}fia_2025_formula_1_sporting_regulations_-_issue_5_-_2025-04-30.pdf">
    <a href="/news">News</a>
    """
    assert [(i.season, i.key, i.number) for i in listed(html)] == [(2027, "sporting", 2)]
    assert listed(html)[0].url.startswith(BASE)  # also when the page's link is relative


def test_nothing_is_reported_when_the_pinned_issues_are_the_latest():
    assert newer(PINNED, [*PINNED, issue(2026, "technical", 20), issue(2025, "sporting", 5)]) == []


def test_a_newer_issue_and_a_new_season_are_reported_once_each():
    published = [*PINNED, issue(2027, "technical", 7), issue(2027, "technical", 6)]
    published += [issue(2028, "sporting", 1)]
    assert newer(PINNED, published) == [issue(2027, "technical", 7), issue(2028, "sporting", 1)]


def test_the_same_issue_put_up_again_at_another_address_is_newer():
    """The FIA replaces files too: "..._2026-08-05_7.pdf" was the seventh try."""
    [old, *others] = PINNED
    again = old._replace(url=f"{BASE}again.pdf")
    assert newer(PINNED, [again, *others]) == [again]
    assert newer(PINNED, [again, *PINNED]) == []  # both are there: the pinned one still counts


def test_a_rehearsal_uses_the_issue_before():
    listed = [issue(2026, "sporting", n) for n in (5, 9, 7)] + [issue(2026, "technical", 8)]
    assert one_before(issue(2026, "sporting", 9), listed).number == 7
    with pytest.raises(LookupError, match="nothing before 2026 Sporting Regulations, Issue 05"):
        one_before(issue(2026, "sporting", 5), listed)


def test_a_new_issue_takes_the_place_of_the_old_one():
    sources = json.loads(Path("data/sources.json").read_text())
    url = f"{BASE}fia_2027_f1_regulations_-_section_b_sporting_-_iss_03_-_2027-02-26.pdf"
    after = pin(sources, issue_of(url), "abc")
    [changed] = [d for d in after["documents"] if d not in sources["documents"]]
    assert (changed["season"], changed["key"], changed["sha256"]) == (2027, "sporting", "abc")
    assert changed["url"].endswith(changed["filename"])
    order = [(d["season"], d["key"]) for d in sources["documents"]]
    assert [(d["season"], d["key"]) for d in after["documents"]] == order
    assert {k: v for k, v in after.items() if k != "documents"} == {
        k: v for k, v in sources.items() if k != "documents"
    }
    # the web app asks for another edition of the texts then
    page = Path("web/lib/regulations.ts").read_text(encoding="utf-8")
    assert with_edition(page, sources) == page
    lines = zip(page.splitlines(), with_edition(page, after).splitlines(), strict=True)
    [(_, line)] = [(a, b) for a, b in lines if a != b]
    urls = [d["url"] for d in after["documents"]]
    assert f'"{edition(urls, sources.get("season", 2026))}"' in line
    with pytest.raises(ValueError, match="no EDITION"):
        with_edition("const OTHER = 1;", sources)


def test_the_readme_names_the_issues_in_use():
    text = Path("README.md").read_text(encoding="utf-8")
    issues = pinned(json.loads(Path("data/sources.json").read_text()))
    for used in issues:
        assert with_issue(text, used) == text, used.name
        assert f"Issue {used.number:02d}, " in text
    name = "fia_2027_f1_regulations_-_section_b_sporting_-_iss_12_-_2027-03-05_7.pdf"
    changed = with_issue(text, issue_of(BASE + name)).splitlines()
    [line] = [b for a, b in zip(text.splitlines(), changed, strict=True) if a != b]
    assert line.startswith("| B: Sporting | Issue ") and line.endswith("| Issue 12, 5 March 2027 |")
    assert with_issue("No table here", issues[0]) == "No table here"


def test_a_pinned_file_whose_name_says_nothing_is_an_error():
    with pytest.raises(ValueError, match="can't read"):
        pinned({"documents": [{"url": f"{BASE}rules.pdf"}]})


def test_a_page_without_the_pinned_issues_is_an_error_not_good_news():
    with pytest.raises(LookupError, match="2027 Technical Regulations, Issue 05"):
        newer(PINNED, PINNED[:2])
    with pytest.raises(LookupError):
        newer(PINNED, [])


def test_the_pinned_files_can_be_read_and_the_web_app_knows_their_edition():
    documents = json.loads(Path("data/sources.json").read_text())["documents"]
    issues = [issue_of(d["url"]) for d in documents]
    assert [(i.season, i.key) for i in issues] == [(d["season"], d["key"]) for d in documents]
    # every address the web app asks for carries this, so that a cache can't outlive an update
    known = re.search(r'EDITION = "([\w-]+)"', Path("web/lib/regulations.ts").read_text())[1]
    season = json.loads(Path("data/sources.json").read_text()).get("season", 2026)
    assert known == edition((d["url"] for d in documents), season)


def test_an_edition_names_every_issue_whatever_their_order():
    name = "https://fia.com/fia_{}_f1_regulations_-_section_{}_-_iss_{}_-_2026-12-10.pdf"
    urls = [
        name.format(2027, "b_sporting", "02"),
        name.format(2026, "c_technical", 21),
        name.format(2026, "b_sporting", "09"),
    ]
    assert edition(urls, 2026) == "2026-09-21-2027-02"
    assert edition([*urls, "https://fia.com/other.pdf"], 2026) == edition(reversed(urls), 2026)
    assert edition([], 2026) == ""


def test_the_same_files_are_another_edition_once_the_next_season_has_begun():
    name = "https://fia.com/fia_{}_f1_regulations_-_section_b_sporting_-_iss_02_-_2026-12-10.pdf"
    urls = [name.format(2026), name.format(2027)]
    assert edition(urls, 2026) == "2026-02-2027-02"
    assert edition(urls, 2027) == "2026-02-2027-02-in-2027"


def test_the_website_shows_the_season_that_the_rule_data_is_built_for():
    root = Path(__file__).parents[1]
    [shown] = re.findall(r"SEASON: number = (\d+)", (root / "web/lib/season.ts").read_text())
    assert int(shown) == json.loads((root / "data/sources.json").read_text()).get("season", 2026)
