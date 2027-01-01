"""A newer issue, from the FIA's list to the text of the pull request. The PDFs are made up here:
reading real ones is tested in test_ingest_pdf.py."""

import json
import re
from pathlib import Path

import pytest

from pitwall import update as updating
from pitwall.config import Settings
from pitwall.excerpts import Words
from pitwall.ingest.build import Rulebook
from pitwall.ingest.models import DocumentInfo
from pitwall.ingest.review import Difference
from pitwall.ingest.updates import issue_of
from pitwall.library import Library
from pitwall.prepared import load_saved
from pitwall.update import find, load, prepare, stored_answers, title, warnings
from pitwall.update_report import mentioned, questions_about, write_report, written_by_hand
from test_editions import FUEL, GRID, NEXT, TYRES, rulebook

BASE = "https://www.fia.com/system/files/documents/"
OLD = "fia_2026_f1_regulations_-_section_b_sporting_-_iss_09_-_2026-10-01.pdf"
NEW = "fia_2026_f1_regulations_-_section_b_sporting_-_iss_10_-_2027-02-01.pdf"
LATER = "fia_2027_f1_regulations_-_section_b_sporting_-_iss_02_-_2026-12-10.pdf"
NOW = {"B5.1.1": GRID, "B5.1.2": FUEL, "B5.1.3": TYRES}
RULES = {
    OLD: NOW,
    NEW: {"B5.1.1": FUEL, "B5.1.2": TYRES.replace("two", "three")},  # the grid rule goes
    LATER: NOW,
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
    chunks = rulebook(RULES[name], NEXT if issue.season == 2027 else None, page=3 * issue.number)
    for chunk in chunks:
        chunk.issue = doc.issue
    return Rulebook(doc, 100, chunks, [])


def sources() -> dict:
    return {
        "_comment": "Pinned.",
        "documents": [
            {"key": "sporting", "season": s, "filename": f, "url": BASE + f, "sha256": "old"}
            for s, f in ((2026, OLD), (2027, LATER))
        ],
    }


@pytest.fixture
def project(tmp_path, monkeypatch) -> Settings:
    """A small copy of what an update touches, and the FIA's site with a new issue."""
    monkeypatch.chdir(tmp_path)
    for folder in ("data/processed", "web/data", "web/lib", "evals", "src/pitwall"):
        Path(folder).mkdir(parents=True)
    Path("data/sources.json").write_text(json.dumps(sources(), indent=2) + "\n")
    Path("web/lib/regulations.ts").write_text('const EDITION = "2026-09-2027-02";\n')
    question = {"question": "Is there a grid?", "entry": "sporting:B5.1.1", "quote": GRID}
    fuel = {"question": "May it refuel?", "entry": "sporting:B5.1.2", "quote": FUEL}
    Path("web/data/daily.json").write_text(json.dumps({"questions": [question, fuel]}))
    step = {"entry": "sporting:B5.1.3@2027", "quote": TYRES}
    Path("web/data/start.json").write_text(json.dumps({"steps": [step], "falseStart": step}))
    Path("web/data/incidents.json").write_text("[]")
    asked = [
        {"id": "s001", "question": "How many tyres?", "expected_article_ids": ["B5.1.3"]},
        {"id": "s002", "question": "Who wins?", "expected_article_ids": ["C1"]},
    ]
    Path("evals/questions.jsonl").write_text("\n".join(map(json.dumps, asked)))
    case = {"id": "t01", "incident": "A driver uses one tyre.", "articles": ["B5.1.2"]}
    Path("evals/incidents.jsonl").write_text(json.dumps(case))

    monkeypatch.setattr(updating, "published", lambda: [issue_of(BASE + f) for f in RULES])

    def fetch(url: str, target: Path) -> str:
        target.touch()
        return f"sha256 of {target.name}"

    def download(manifest: Path, folder: Path) -> None:
        for document in json.loads(manifest.read_text())["documents"]:
            fetch(document["url"], folder / document["filename"])

    def read(paths: list[Path], urls: dict) -> list[Rulebook]:
        assert all(p.exists() for p in paths)
        return [book(p.name) for p in paths]

    monkeypatch.setattr(updating, "fetch", fetch)
    monkeypatch.setattr(updating, "download_sources", download)
    monkeypatch.setattr(updating, "read_rulebooks", read)
    return Settings(gemini_api_key="x")


def test_a_new_issue_is_put_in_the_place_of_the_old_one(project):
    update = prepare(project)
    [pinned, later] = json.loads(project.sources_path.read_text())["documents"]
    assert (pinned["filename"], pinned["sha256"]) == (NEW, f"sha256 of {NEW}")
    assert later == sources()["documents"][1]
    assert Path("web/lib/regulations.ts").read_text() == 'const EDITION = "2026-10-2027-02";\n'
    # the rules are now those of the new issue, and next season's are compared with them
    library = Library.load(project.chunks_path)
    assert "three" in library.text("sporting:B5.1.2")
    assert "two" in library.text("sporting:B5.1.3@2027")

    [sporting] = update.rulebooks
    assert (sporting.name, sporting.was) == (
        "2026 Sporting Regulations, Issue 10",
        "2026 Sporting Regulations, Issue 09",
    )
    assert [(d.kind, d.was, d.article_id) for d in sporting.differences] == [
        ("moved", "B5.1.2", "B5.1.1"),
        ("amended", "B5.1.3", "B5.1.2"),
        ("removed", None, "B5.1.1"),
    ]
    assert sporting.new_words == ["three"]
    # the question of the day on the grid rule, which is gone, too. The other gets the new number.
    assert update.taken_out == ["Is there a grid?"]
    [fuel] = json.loads(Path("web/data/daily.json").read_text())["questions"]
    assert (fuel["question"], fuel["entry"]) == ("May it refuel?", "sporting:B5.1.1")
    assert load(project) == update


def test_nothing_is_touched_when_the_issues_are_the_latest(project, monkeypatch):
    monkeypatch.setattr(updating, "published", lambda: [issue_of(BASE + f) for f in (OLD, LATER)])
    before = project.sources_path.read_text()
    assert prepare(project) is None
    assert project.sources_path.read_text() == before and load(project) is None


def test_a_rehearsal_ends_where_it_began(project, monkeypatch):
    """The issue before is treated as the pinned one, and the pinned one as new."""
    current = {**sources()}
    current["documents"][0] |= {"filename": NEW, "url": BASE + NEW, "sha256": f"sha256 of {NEW}"}
    project.sources_path.write_text(json.dumps(current, indent=2) + "\n")
    Path("web/lib/regulations.ts").write_text('const EDITION = "2026-10-2027-02";\n')
    before = {p: Path(p).read_text() for p in ("data/sources.json", "web/lib/regulations.ts")}
    update = prepare(project, rehearse="2026-sporting")
    assert update.rehearsal and len(update.rulebooks[0].differences) == 3
    assert {p: Path(p).read_text() for p in before} == before
    write_report(project)
    assert not Path("docs").exists()  # a rehearsal leaves no page behind
    with pytest.raises(SystemExit, match="2026-sportin: not one of 2026-sporting"):
        prepare(project, rehearse="2026-sportin")


def test_the_report_says_what_changed_and_what_that_means(project):
    prepare(project)
    head, _, text = Path(write_report(project)).read_text().partition("\n\n")
    assert head == "New from the FIA: 2026 Sporting Regulations, Issue 10"
    assert "keeps answering from the old issue until you merge this" in text
    assert f"[2026 Sporting Regulations, Issue 10]({BASE}{NEW}) | Issue 09 |" in text
    assert "1 reworded, 1 gone, 1 only renumbered" in text
    assert "**B5.1.2** (was B5.1.3) , page 31" in text or "(was B5.1.3)" in text
    assert "~~two~~ **three**" in text and "Only renumbered: B5.1.2 → B5.1.1" in text
    assert "as the rule they quote has changed\n\n- Is there a grid?\n\n" in text
    assert "race start" not in text  # it quotes 2027, which says what it said
    assert "- s001 (B5.1.3): How many tyres?" in text and "s002" not in text
    assert "- t01 (B5.1.2): A driver uses one tyre." in text
    # and the whole list is kept in the repository
    page = Path("docs/updates/2026-sporting-issue-10.md").read_text()
    assert page.startswith("# 2026 Sporting Regulations, Issue 10\n")
    assert f"Gone: **B5.1.1** , page 27  \n~~{GRID}~~" in re.sub(r"\*\* +,", "** ,", page)


def test_a_long_list_fits_in_a_pull_request(project, monkeypatch):
    prepare(project)
    update = load(project)
    update.rulebooks[0].differences = [
        Difference(
            kind="new",
            article_id=f"B9.{n}",
            entry_id="x",
            page=1,
            words=[Words(text="word " * 200)],
        )
        for n in range(200)
    ]
    updating.state_path(project).write_text(update.model_dump_json())
    text = Path(write_report(project)).read_text()
    assert 55_000 < len(text) < 65_000
    assert re.search(r"And \d+ more, all in `docs/updates/2026-sporting-issue-10.md`", text)
    assert Path("docs/updates/2026-sporting-issue-10.md").read_text().count("New: ") == 200


def test_an_answer_written_again_is_shown_beside_the_old_one(project, monkeypatch):
    was = {"May a car refuel?": "No (Art. B5.1.2).", "How many tyres?": "Two."}
    monkeypatch.setattr(updating, "stored_answers", lambda _: was)
    prepare(project)
    now = {**was, "How many tyres?": "Three."}
    monkeypatch.setattr("pitwall.update_report.stored_answers", lambda _: now)
    text = Path(write_report(project)).read_text()
    assert "Written again: **How many tyres?**  \n  Now: Three.  \n  Before: Two." in text
    assert "May a car refuel?" not in text


def test_a_new_season_is_reported_and_left_to_a_person():
    listed = [issue_of(BASE + f) for f in (OLD, LATER)]
    listed.append(issue_of(BASE + LATER.replace("2027", "2028", 1)))
    ours, by_hand = find(sources(), listed)
    assert ours == [] and [i.season for i in by_hand] == [2028]
    assert title(by_hand) == "New from the FIA: 2028 Sporting Regulations, Issue 02"


def test_signs_of_a_file_that_was_not_read_well():
    old, new = book(OLD), book(NEW)
    assert warnings(issue_of(NEW), old, old._replace(doc=new.doc)) == []
    assert warnings(issue_of(NEW), old, old) == ["Its cover says Issue 09."]
    assert warnings(issue_of(LATER), old, book(OLD))[0].startswith("Its cover says 2026 F1")
    assert warnings(issue_of(NEW), old, new) == ["It has 2 texts, and the issue before had 3."]
    new.chunks[0].text += " a\ue123er"
    assert "1 characters could not be read." in warnings(issue_of(NEW), old, new)


def test_numbers_written_by_hand_are_found_where_they_mean_something(tmp_path):
    changed = [Difference(kind="moved", article_id="B1.7.4", was="B1.7.3", entry_id="x", page=1)]
    code = tmp_path / "src/pitwall"
    code.mkdir(parents=True)
    (code / "rules.py").write_text(
        'PENALTY = "sporting:B1.7.3"\n# like "B1.7.3"\nother = "B1.7.31"\n'
        "x: str = Field(description=\"e.g. 'B1.7.3'\")\n"
    )
    data = tmp_path / "web/data"
    data.mkdir(parents=True)
    (data / "daily.json").write_text('{"entry": "sporting:B1.7.3",\n"why": "See Art. B1.7.3."}')
    assert list(mentioned(changed, tmp_path)) == [
        "B1.7.3 in `src/pitwall/rules.py`, line 1",
        "B1.7.3 in `web/data/daily.json`, line 2",
    ]
    assert list(mentioned([], tmp_path)) == []


# --- the committed files --------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]


def test_what_is_written_by_hand_is_true_to_the_rules_in_use():
    settings = Settings(gemini_api_key="x")
    if not settings.chunks_path.exists():
        pytest.skip("chunks.jsonl not built")
    library = Library.load(settings.chunks_path)
    assert list(written_by_hand(library, ROOT / "web/data")) == []


def test_every_test_question_can_be_found_by_its_article():
    limit = Difference(kind="amended", article_id="B2.5.2", entry_id="x", page=1)
    found = list(questions_about([limit], ROOT / "evals"))
    assert any("race distance" in line for line in found)


def test_the_stored_answers_are_all_there():
    settings = Settings(gemini_api_key="x")
    assert len(stored_answers(settings)) == len(load_saved(settings.prepared_answers_path)) + len(
        json.loads(settings.prepared_verdicts_path.read_text())
    )
