import hashlib
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

from pitwall.answer.verify import quote_in_text
from pitwall.headlines import _PICKS, headlines
from pitwall.ingest.changes import family_of
from pitwall.ingest.chunker import chunk_pages, strip_page_header
from pitwall.ingest.deleted import asked_about, deleted_rules
from pitwall.ingest.download import download_sources
from pitwall.ingest.editions import combine
from pitwall.ingest.models import Page
from pitwall.ingest.pdf import detect_document, read_pages
from pitwall.ingest.sections import SECTIONS
from pitwall.library import Library, entry_id
from pitwall.prepared import load_saved, quotes_hold

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
QUESTIONS = RAW.parents[1] / "evals" / "questions.jsonl"
SEASON = json.loads((RAW.parent / "sources.json").read_text()).get("season")


def files_of(manifest: Path) -> dict[tuple[str, int], Path]:
    documents = json.loads(manifest.read_text())["documents"]
    return {(d["key"], d["season"]): RAW / d["filename"] for d in documents}


COVER = """SECTION B: SPORTING REGULATIONS
2026 Formula 1 Regulations - Section B [Sporting]
SECTION B: SPORTING REGULATIONS
Version:   Issue 09
Status:    PUBLISHED
Date:    01/10/2026
"""


def test_detect_document_from_cover():
    doc = detect_document([Page(number=1, text=COVER)], "b.pdf")
    assert doc.key == "sporting"
    assert doc.section == "B"
    assert doc.title == "2026 F1 Regulations - Section B [Sporting]"
    assert doc.issue == "Issue 09"
    assert doc.date == "01/10/2026"


def test_the_season_is_the_latest_the_cover_names():
    """The 2027 Technical cover also says that it builds on the 2026 rules."""
    cover = COVER.replace("SECTION B: SPORTING", "Based on the {0}\nSECTION B: SPORTING", 1).format(
        "2026 Formula 1 Regulations - Section B [Sporting]"
    )
    later = cover.replace("\n2026 Formula 1", "\n2027 Formula 1")
    doc = detect_document([Page(number=1, text=later)], "b.pdf")
    assert (doc.season, doc.title) == (2027, "2027 F1 Regulations - Section B [Sporting]")


@pytest.mark.parametrize(
    ("cover", "key", "name"),
    [
        ("- Section A [General Provisions]", "general", "General Provisions"),
        ("- Section D [Financial- F1 Teams]", "financial", "Financial - F1 Teams"),
        (
            "\N{EN DASH} Section E [Financial - Power Unit Manufacturers]",
            "pu-financial",
            "Financial - PU Manufacturers",
        ),
        ("- Section F [Operational]", "operational", "Operational"),
    ],
)
def test_every_section_is_known_by_its_cover(cover, key, name):
    page = Page(number=1, text=f"2026 Formula 1 Regulations {cover}")
    doc = detect_document([page], "x.pdf")
    assert doc.key == key and doc.title.endswith(f"Section {doc.section} [{name}]")


def test_the_file_name_says_the_season():
    """The covers of three 2027 files name only the 2026 issue they were compared with."""
    name = "fia_2027_f1_regulations_-_section_b_sporting_-_iss_01_-_2026-12-10.pdf"
    assert detect_document([Page(number=1, text=COVER)], name).season == 2027


def test_detect_document_rejects_other_pdfs():
    with pytest.raises(ValueError, match="does not look like"):
        detect_document([Page(number=1, text="Some unrelated PDF")], "x.pdf")


def test_a_first_issue_has_no_title_but_its_file_name_says_the_season():
    cover = [Page(number=1, text="SECTION B : SPORTING\nREGULATIONS\nVersion: Issue 01")]
    name = "fia_2026_f1_regulations_-_section_b_sporting_-_iss_01_-_2024-10-17.pdf"
    doc = detect_document(cover, name)
    assert (doc.key, doc.season, doc.issue) == ("sporting", 2026, "Issue 01")
    with pytest.raises(ValueError, match="does not look like"):
        detect_document(cover, "x.pdf")


def _manifest(tmp_path: Path, payload: bytes, sha: str) -> Path:
    src = tmp_path / "remote.pdf"
    src.write_bytes(payload)
    manifest = tmp_path / "sources.json"
    doc = {"key": "k", "filename": "doc.pdf", "url": src.as_uri(), "sha256": sha}
    manifest.write_text(json.dumps({"documents": [doc]}))
    return manifest


def test_download_verifies_hash(tmp_path):
    payload = b"%PDF-1.7 fake"
    manifest = _manifest(tmp_path, payload, hashlib.sha256(payload).hexdigest())
    [path] = download_sources(manifest, tmp_path / "raw")
    assert path.read_bytes() == payload


def test_download_rejects_hash_mismatch(tmp_path):
    manifest = _manifest(tmp_path, b"tampered", "0" * 64)
    with pytest.raises(RuntimeError, match="sha256 mismatch"):
        download_sources(manifest, tmp_path / "raw")
    assert not (tmp_path / "raw" / "doc.pdf").exists()


# --- against the real PDFs (skipped if they aren't there) ---------------------------
#
# Two sets of them, the same files until the FIA publishes a newer issue. What has to be true of
# any issue is checked on those PitWall uses now (`make download`). What a page says, and how many
# rules changed, is checked on the issues that these tests were written with (`make
# test-documents`), so that a newer issue can't fail them, and nobody has to rewrite them for it.

KEYS = [section.key for section in SECTIONS.values()]
NOW = files_of(RAW.parent / "sources.json")
KNOWN = files_of(Path(__file__).with_name("issues.json"))
every_rulebook = pytest.mark.parametrize("book", list(NOW), ids=lambda b: f"{b[0]}-{b[1]}")
needs_pdfs = pytest.mark.skipif(
    not all(p.exists() for p in NOW.values()), reason="regulation PDFs not downloaded"
)
needs_known_pdfs = pytest.mark.skipif(
    not all(p.exists() for p in KNOWN.values()), reason="the tests' PDFs not downloaded"
)


@pytest.fixture(scope="module")
def read():
    """file -> its pages and chunks, each read once."""
    paths = [p for p in dict.fromkeys([*NOW.values(), *KNOWN.values()]) if p.exists()]
    with ProcessPoolExecutor() as pool:
        pages = dict(zip(paths, pool.map(read_pages, paths), strict=True))
    out = {}
    for path in paths:
        doc = detect_document(pages[path], path.name)
        out[path] = doc, pages[path], chunk_pages(pages[path], doc)
    return out


def books_of(read, files):
    """(document, season) -> its pages and chunks."""
    for book, path in files.items():
        doc = read[path][0]
        assert (doc.key, doc.season) == book  # the manifest names the right file
    return {book: read[path][1:] for book, path in files.items()}


@pytest.fixture(scope="module")
def parsed(read):
    return books_of(read, NOW)


@pytest.fixture(scope="module")
def known(read):
    return books_of(read, KNOWN)


def together(books):
    """document -> entry id -> its first chunk, with both seasons together."""
    out = {}
    for key in KEYS:
        chunks, [edition] = combine(
            [[c.model_copy() for c in books[key, year][1]] for year in (2026, 2027)]
        )
        out[key] = {entry_id(c): c for c in reversed(chunks)}, edition
    return out


@pytest.fixture(scope="module")
def combined(parsed):
    return together(parsed)


@pytest.fixture(scope="module")
def known_combined(known):
    return together(known)


@needs_pdfs
@every_rulebook
def test_every_contents_entry_is_chunked(parsed, book):
    pages, chunks = parsed[book]
    toc = {
        m[1]
        for p in pages[:8]
        for line in strip_page_header(p.text)
        if (m := re.match(r"^([A-F]\d+\.\d+) .* \d+$", line))
    }
    assert len(toc) >= {"operational": 12, "financial": 30, "pu-financial": 30}.get(book[0], 50)
    current = [c for c in chunks if c.applies_from is None]
    covered = {".".join(c.article_id.split(".")[:2]) for c in current}
    covered |= {h.split()[0] for c in current for h in c.heading_path}
    # Section D points to Section A for rules that moved there: "D8.9.1 [Replaced by Art.A7.14.1]"
    moved = re.compile(r"^([A-F]\d+\.\d+)\.[\d.]+ +\[Replaced by Art", re.MULTILINE)
    gone = {m[1] for p in pages for m in moved.finditer(p.text)}
    assert toc - covered <= gone


@needs_pdfs
@every_rulebook
def test_chunk_ids_unique_and_texts_bounded(parsed, book):
    _, chunks = parsed[book]
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(0 < len(c.text) <= 2000 for c in chunks)


@needs_pdfs
@every_rulebook
def test_no_page_furniture_in_the_rules(parsed, book):
    furniture = re.compile(
        r"©|Formula 1 Regulations - Section|Fédération Internationale de l.Automobile\s*$"
        r"|^Issue \d+$|^[A-F]\d{1,3}$|^Changes (Approved )?for \d{4}$"
        r"|\[(Moved to|now covered by)|Removed from \d{4} regs",
        re.MULTILINE,
    )
    _, chunks = parsed[book]
    assert [c.chunk_id for c in chunks if furniture.search(c.text)] == []


@needs_pdfs
@every_rulebook
def test_every_character_means_something(parsed, book):
    """None is left that only this file's own font can show."""
    _, chunks = parsed[book]
    unread = re.compile("[\ue000-\uf8ff\N{REPLACEMENT CHARACTER}]")
    assert [c.chunk_id for c in chunks if unread.search(c.text)] == []


@needs_known_pdfs
def test_letters_that_the_file_leaves_out_are_read(known):
    """The shape for "ff" has no name in this file, and another code in each of its fonts."""
    chunks = {c.chunk_id: c.text for c in known["operational", 2027][1]}
    assert "Coefficient C as a function of" in chunks["operational:F4.10.1@2028"]
    text = " ".join(chunks.values())
    assert text.count("ffect") > 10 and not re.search(r"\b(?!elect|eject)[ae][a-z]ects?\b", text)


@needs_known_pdfs
def test_struck_out_rules_are_gone(known):
    """The PDFs show deleted text with a line through it. It must never be quoted as a rule."""
    chunks = known["sporting", 2026][1]
    assert not any("Rain Hazard" in c.text or c.title == "Rain Hazard" for c in chunks)
    assert not any("~" in c.chunk_id for c in chunks if c.article_id.startswith("B1.5"))


@needs_known_pdfs
def test_the_one_whole_rule_crossed_out_is_known(known):
    """Most crossed-out text is a word or a clause. Two articles are cut for 2027 and 2028 only."""
    found = []
    for book in ((key, 2026) for key in KEYS):  # only the rules in force now
        pages, chunks = known[book]
        found += deleted_rules(pages, detect_document(pages, KNOWN[book].name), chunks)
    assert [(r.article_id, r.title, r.page) for r in found] == [("B1.5.11", "Rain Hazard", 8)]
    assert found[0].text.startswith("If the Official Weather Service predicts that")
    assert found[0].text.endswith("a “Rain Hazard” may be declared.")
    assert found[0].number_now == "Normal & Low Grip Condition(s)"
    questions = [json.loads(line) for line in QUESTIONS.read_text().splitlines()]
    named = [q["id"] for q in questions if asked_about(q["question"], found)]
    assert named == ["e029"]  # and no other question in the evals


@needs_known_pdfs
def test_tables_keep_row_and_column_names(known):
    sporting = {c.chunk_id: c for c in known["sporting", 2026][1]}
    tyres = sporting["sporting:B6.2.4"].text.split("\n")
    heading = tyres.index(next(line for line in tyres if line.startswith("|")))
    assert "Alternative Format Competition" in tyres[heading]
    assert "| Intermediate Tyres | 5 | 6 | 5 |" in tyres
    technical = "\n".join(c.text for c in known["technical", 2026][1])
    assert "| RON | | 95.0(1) | 102.0(1) |" in re.sub(r"\|\s+\|", "| |", technical)


def _rows(chunks, chunk_id: str) -> list[list[str]]:
    text = "\n".join(c.text for c in chunks if entry_id(c) == chunk_id)
    return [
        [c.strip() for c in ln.strip("|").split("|")] for ln in text.split("\n") if ln[:1] == "|"
    ]


@needs_known_pdfs
@pytest.mark.parametrize("season", [2026, 2027])  # tagged, and from its borders alone
def test_numbers_stand_under_their_own_name(known, season):
    """Merged cells and small tables hold the values that questions about limits are after."""
    operational, general = (known[key, season][1] for key in ("operational", "general"))

    limits = _rows(operational, "operational:F4.6.1")
    [names] = [row for row in limits if row[0] == "Championship Classification"]
    share = dict(zip(names, limits[limits.index(names) + 2], strict=True))
    assert (share["1"], share["5"], share["10+ or New Team"]) == ("70", "90", "115")

    hours = _rows(operational, "operational:F5.2.7")
    [base] = [row for row in hours if "860" in row]
    allowed = dict(zip(hours[0], base, strict=True))
    assert (allowed["(2022)"], allowed["2026"], allowed["2030"]) == ("300", "860", "410")

    points = _rows(general, "general:A2.2.1")
    assert points[0] == ["Position", "Points Col. 1", "Col. 2", "Col. 3", "Col. 4"]
    assert ["1st", "6", "13", "19", "25"] in points and ["10th", "", "", "1", "1"] in points


@needs_known_pdfs
def test_lines_drawn_corner_by_corner_delete_too(known):
    chunks = {c.chunk_id: c.text for c in known["operational", 2027][1]}
    assert "ends at the earliest" not in chunks["operational:F4.2.2"]
    assert "midnight" not in chunks["operational:F4.2.2"]


@needs_known_pdfs
def test_the_2027_files_mark_deleted_text_in_their_own_way(known):
    """They draw the old and the new number in one piece of text, and all their changes in
    colour, which plain extraction doesn't show: "350 375 kW"."""
    technical = {c.chunk_id: c.text for c in known["technical", 2027][1]}
    assert technical["technical:C5.2.7"] == (
        "C5.2.7 The absolute electrical DC power of the ERS-K may not exceed 375kW."
    )
    sporting = {c.chunk_id: c.text for c in known["sporting", 2027][1]}
    assert "290km" in sporting["sporting:B2.5.2"] and "305" not in sporting["sporting:B2.5.2"]


@needs_known_pdfs
def test_the_2027_rules_are_the_real_differences(known_combined):
    def kinds(key, year):
        chunks = known_combined[key][0].values()
        found = {(family_of(c), ch.kind) for c in chunks for ch in c.changes if ch.year == year}
        return {kind: sum(k == kind for _, k in found) for _, kind in found}

    assert kinds("general", 2027) == {"amended": 87, "moved": 5, "new": 13, "removed": 4}
    assert kinds("sporting", 2027) == {"amended": 20, "moved": 4, "new": 3, "removed": 2}
    assert kinds("technical", 2027) == {"amended": 139, "moved": 19, "new": 26, "removed": 7}
    assert kinds("financial", 2027) == {"amended": 7, "new": 5}
    assert kinds("pu-financial", 2027) == {}  # the 2027 issue is this season's, word for word
    assert kinds("operational", 2027) == {"amended": 2, "new": 66}

    entries, edition = known_combined["sporting"]
    distance = entries["sporting:B2.5.2"].changes
    assert [(c.year, c.until, c.kind) for c in distance] == [
        (2027, 2027, "amended"),
        (2028, None, "restored"),
    ]
    assert "305km" in distance[0].summary and "290km" in distance[0].summary
    assert (edition.season, edition.issue) == (2027, "Issue 02")


def library_of(books, season: int | None = None) -> Library:
    chunks = []
    for key in KEYS:
        both = [[c.model_copy() for c in books[key, y][1]] for y in (2026, 2027)]
        chunks += combine(both, season)[0]
    return Library(chunks)


@needs_pdfs
def test_the_headline_numbers_are_still_where_they_are_looked_for(parsed):
    library = library_of(parsed)
    for pick in _PICKS:
        for season in library.seasons(pick.rule):
            text = " ".join(library.text(season.entry_id).split())
            assert re.search(pick.pattern, text), (pick.label, season.year)


@needs_known_pdfs
def test_the_headline_numbers_are_in_every_season(known):
    found = {h.label: [v.value for v in h.values] for h in headlines(library_of(known))}
    assert list(found) == [pick.label for pick in _PICKS]  # none left out
    assert found["Race distance"] == ["305", "290", "305"]
    assert found["Electric motor power"] == ["350", "375", "400"]
    assert found["Turbo air pressure"] == ["4.8", "5", "5.5"]
    assert found["Power unit mass"] == ["185", "185", "187"]


@needs_known_pdfs
def test_a_number_used_again_is_not_the_same_rule(known_combined):
    """Art. B8.2.4 and B8.2.6 go in 2027, and the articles after them move up."""
    entries, _ = known_combined["sporting"]
    [change] = entries["sporting:B8.2.4"].changes
    assert change.kind == "removed"
    seals = entries["sporting:B8.2.7@2027"]
    assert seals.family == "sporting:B8.2.9" and "attach seals" in seals.text
    assert "sporting:B8.2.7@2027" not in {c.entry_id for c in entries["sporting:B8.2.7"].changes}


@needs_pdfs
@pytest.mark.parametrize("key", KEYS)
def test_every_rule_of_the_2027_rulebook_is_kept(parsed, combined, key):
    """In reading order, and as it is printed there."""
    entries, edition = combined[key]
    printed = {}
    for chunk in parsed[key, 2027][1]:
        if chunk.applies_from is None:
            printed.setdefault(entry_id(chunk), chunk)
    assert len(edition.entries) == len(printed)
    for original, kept in zip(printed.values(), edition.entries, strict=True):
        chunk = entries[kept.entry_id]
        assert (chunk.article_id, kept.page) == (original.article_id, original.page_start)
        assert chunk.applies_from == 2027 or chunk.same_in == 2027
        if chunk.applies_from:
            assert (chunk.text, chunk.document_title) == (original.text, original.document_title)


@needs_known_pdfs
def test_known_articles(known):
    sporting = {c.chunk_id: c for c in known["sporting", 2026][1]}
    technical = {c.chunk_id: c for c in known["technical", 2026][1]}
    b174 = sporting["sporting:B1.7.4"]
    assert (b174.page_start, b174.title) == (12, "Changes Of Driver")
    assert "additional drivers during FP1 and FP2" in b174.text
    assert sporting["sporting:B2.5.2@2027"].applies_from == 2027
    wheelbase = technical["technical:C2.3.3"]
    assert "3400mm" in wheelbase.text
    assert wheelbase.page_start == 11
    # lost until December 2026: its first line was taken for a heading
    assert "0.27*N(rpm)+165" in technical["technical:C5.2.4"].text.replace(" ", "")


@needs_pdfs
def test_prepared_answers_quote_the_current_issue(parsed):
    """Fails when the PDFs moved on and `make answers` wasn't run."""
    library = library_of(parsed, SEASON)
    for saved in load_saved(RAW.parents[1] / "web/data/answers.json"):
        assert quotes_hold(saved.response, library.parts), saved.slug


def printed(parsed, year: int) -> dict[str, list[str]]:
    """The texts of each article in the rulebooks of one season."""
    parts: dict[str, list[str]] = {}
    for key in KEYS:
        for chunk in parsed[key, year][1]:
            parts.setdefault(entry_id(chunk).split("@")[0], []).append(chunk.text)
    return parts


@needs_pdfs
@pytest.mark.parametrize("year", [2026, 2027])
def test_the_daily_questions_quote_the_current_issue(parsed, year):
    """A question that names no year must be settled by the same words in both seasons."""
    parts = printed(parsed, year)
    daily = json.loads((RAW.parents[1] / "web/data/daily.json").read_text(encoding="utf-8"))
    for question in daily["questions"]:
        entry, _, season = question["entry"].partition("@")
        if season and int(season) != year:
            continue
        assert quote_in_text(question["quote"], "\n".join(parts[entry])), question["id"]


@needs_pdfs
@pytest.mark.parametrize("year", [2026, 2027])
def test_the_start_quotes_the_current_issue(parsed, year):
    """The page about the start of a race: what it quotes, and the numbers its texts rest on."""
    parts = printed(parsed, year)
    start = json.loads((RAW.parents[1] / "web/data/start.json").read_text(encoding="utf-8"))
    for step in [*start["steps"], start["falseStart"]]:
        text = "\n".join(parts[step["entry"].partition("@")[0]])  # the words hold in both seasons
        assert quote_in_text(step["quote"], text), step["entry"]
    says = [
        ("sporting:B5.7.2", "described above shall be one (1) second"),
        ("sporting:B5.11.1", "Stop-and-Go Penalty"),
        ("technical:C3.10.10", {2026: "400ms", 2027: "300ms"}[year]),
    ]
    for entry, words in says:
        text = "".join("\n".join(parts[entry]).lower().split())
        assert words.lower().replace(" ", "") in text, (entry, words)
