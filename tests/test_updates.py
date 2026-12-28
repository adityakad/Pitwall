import json
import re
from pathlib import Path

import pytest

from pitwall.ingest.updates import Issue, edition, issue_of, listed, newer, report

BASE = "https://www.fia.com/system/files/documents/"


def issue(season: int, key: str, number: int) -> Issue:
    return Issue(season, key, number, "")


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
    found = newer(PINNED, published)
    assert found == [issue(2027, "technical", 7), issue(2028, "sporting", 1)]
    title = report(found).splitlines()[0]
    assert title == (
        "New from the FIA: 2027 Technical Regulations, Issue 07; "
        "2028 Sporting Regulations, Issue 01"
    )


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
