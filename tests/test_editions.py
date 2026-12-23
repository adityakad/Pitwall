"""Fitting next season's rulebook into this season's: same, changed, moved, new or gone."""

from fakes import make_chunk
from pitwall.ingest.changes import family_of
from pitwall.ingest.editions import add_edition, combine, load_editions, save_editions

NEXT = "2027 F1 Regulations - Section B [Sporting]"
SEALS = "The FIA attaches seals to each element of the Power Unit before its first use."
FUEL = "No fuel may be added to a car after the start of the Race has been given."
TYRES = "Every driver must use at least two specifications of dry-weather tyres in the Race."
GRID = "The grid is drawn up in the order of the fastest lap of each driver in Qualifying."


def rulebook(rules: dict[str, str], title: str | None = None, page: int = 1, **future):
    """{"B8.2.1": text}: a rulebook. `future`: year="B8.2.1" texts it announces."""
    chunks = [
        make_chunk(number, f"{number} {text}", page_start=page + i)
        for i, (number, text) in enumerate(rules.items())
    ]
    for year, changed in future.items():
        for number, text in changed.items():
            later = int(year.removeprefix("in_"))
            chunk_id = f"sporting:{number}@{later}"
            chunks.append(make_chunk(number, text, chunk_id=chunk_id, applies_from=later))
    if title:
        for chunk in chunks:
            chunk.document_title, chunk.issue = title, "Issue 02"
    return chunks


def merge(now, then, **kw):
    chunks, edition = add_edition(now, rulebook(then, NEXT, page=11, **kw))
    return {c.chunk_id: c for c in chunks}, edition


def changes(chunk):
    return [(c.year, c.until, c.kind, c.entry_id) for c in chunk.changes]


def test_repeated_rules_stay_one_entry_and_remember_the_page():
    rules = {"B5.1.1": GRID, "B5.1.2": FUEL}
    chunks, edition = merge(rulebook(rules), rules)
    assert list(chunks) == ["sporting:B5.1.1", "sporting:B5.1.2"]
    assert [c.same_in for c in chunks.values()] == [2027, 2027]
    assert not any(c.changes for c in chunks.values())
    assert (edition.season, edition.title, edition.issue) == (2027, NEXT, "Issue 02")
    assert [(p.entry_id, p.page) for p in edition.entries] == [
        ("sporting:B5.1.1", 11),
        ("sporting:B5.1.2", 12),
    ]


def test_a_changed_rule_gets_a_version_from_the_later_rulebook():
    chunks, _ = merge(rulebook({"B6.1.1": TYRES}), {"B6.1.1": TYRES.replace("two", "three")})
    later = chunks["sporting:B6.1.1@2027"]
    assert (later.applies_from, later.document_title, later.page_start) == (2027, NEXT, 11)
    assert family_of(later) == "sporting:B6.1.1"
    now = chunks["sporting:B6.1.1"]
    assert (now.applies_until, now.same_in) == (2026, None)
    assert changes(now) == [(2027, None, "amended", "sporting:B6.1.1@2027")]


def test_rules_are_followed_when_an_article_before_them_goes():
    """The FIA fills the gap: B8.2.2 goes, so B8.2.3 becomes B8.2.2 and B8.2.4 becomes B8.2.3.
    Going by numbers would call the seals rule a rewritten fuel rule."""
    now = {"B8.2.1": GRID, "B8.2.2": FUEL, "B8.2.3": SEALS, "B8.2.4": TYRES}
    then = {"B8.2.1": GRID, "B8.2.2": SEALS, "B8.2.3": TYRES.replace("two", "three")}
    chunks, edition = merge(rulebook(now), then)

    assert changes(chunks["sporting:B8.2.2"]) == [(2027, None, "removed", "sporting:B8.2.2")]
    assert chunks["sporting:B8.2.2"].applies_until == 2026
    assert changes(chunks["sporting:B8.2.3"]) == [
        (2027, None, "moved", "sporting:B8.2.2@2027"),
    ]
    assert chunks["sporting:B8.2.2@2027"].same_as == "sporting:B8.2.3"
    assert changes(chunks["sporting:B8.2.4"]) == [
        (2027, None, "amended", "sporting:B8.2.3@2027"),
    ]
    assert family_of(chunks["sporting:B8.2.3@2027"]) == "sporting:B8.2.4"
    assert [p.entry_id for p in edition.entries] == [
        "sporting:B8.2.1",
        "sporting:B8.2.2@2027",
        "sporting:B8.2.3@2027",
    ]


def test_a_new_rule_under_a_number_that_was_in_use():
    now = {"B8.2.1": GRID, "B8.2.2": SEALS}
    new = "Wheel rims are limited to a set number for each Competitor in the Championship."
    chunks, _ = merge(rulebook(now), {"B8.2.1": GRID, "B8.2.2": new, "B8.2.3": SEALS})
    assert changes(chunks["sporting:B8.2.2@2027"]) == [
        (2027, None, "new", "sporting:B8.2.2@2027"),
    ]
    assert changes(chunks["sporting:B8.2.2"]) == [
        (2027, None, "moved", "sporting:B8.2.3@2027"),
    ]


def test_a_removed_rule_names_the_article_that_took_over_its_text():
    now = {"B5.1.1": GRID, "B5.1.2": FUEL}
    chunks, _ = merge(rulebook(now), {"B5.1.1": f"{GRID} {TYRES} {SEALS} {FUEL}"})
    [change] = chunks["sporting:B5.1.2"].changes
    assert (change.kind, change.merged_into) == ("removed", "sporting:B5.1.1@2027")


def test_the_later_rulebook_replaces_what_the_current_one_announced():
    """2026's own appendix said 290 km; the 2027 rulebook ends up saying 295."""
    distance = "The distance of the Race is the least number of laps that exceeds {} km."
    now = rulebook(
        {"B2.5.2": distance.format(305)},
        in_2027={"B2.5.2": distance.format(290)},
        in_2028={"B2.5.2": distance.format(305)},
    )
    chunks, _ = merge(
        now, {"B2.5.2": distance.format(295)}, in_2028={"B2.5.2": distance.format(305)}
    )
    assert "295 km" in chunks["sporting:B2.5.2@2027"].text
    assert changes(chunks["sporting:B2.5.2"]) == [
        (2027, 2027, "amended", "sporting:B2.5.2@2027"),
        (2028, None, "restored", "sporting:B2.5.2"),
    ]


def test_a_change_after_next_season_belongs_to_the_rule_not_the_number():
    """The 2027 rulebook announces 2028 under its own numbers."""
    now = {"B8.2.1": FUEL, "B8.2.2": TYRES}
    chunks, _ = merge(
        rulebook(now), {"B8.2.1": TYRES}, in_2028={"B8.2.1": TYRES.replace("two", "four")}
    )
    assert family_of(chunks["sporting:B8.2.1@2028"]) == "sporting:B8.2.2"
    assert changes(chunks["sporting:B8.2.2"]) == [
        (2027, 2027, "moved", "sporting:B8.2.1@2027"),
        (2028, None, "amended", "sporting:B8.2.1@2028"),
    ]


def test_a_new_number_in_a_cross_reference_is_an_edit_but_not_another_rule():
    now = {"B5.3.1": f"{GRID} See Article B8.2.9.", "B5.3.2": FUEL}
    chunks, _ = merge(rulebook(now), {"B5.3.1": f"{GRID} See Article B8.2.7.", "B5.3.2": FUEL})
    [change] = chunks["sporting:B5.3.1"].changes
    assert change.kind == "amended"
    assert "B8.2.9" in change.summary and "B8.2.7" in change.summary


def test_definitions_are_matched_by_their_term():
    """ "... has the meaning given to that term in the ISC" is said of many: the term counts."""

    def book(*terms, **kw):
        same = "“{}” has the meaning given to that term in the relevant Financial Regulations."
        texts = [make_chunk("Appendix B1", same.format(t), title=t,
                            chunk_id=f"sporting:Appendix B1:{t.lower().replace(' ', '-')}", **kw)
                 for t in terms]  # fmt: skip
        return texts

    now = book("Declaration", "FPP Relevant Person")
    then = book("Pit Lane", "FP Relevant Person", document_title=NEXT)
    chunks = {c.chunk_id.rsplit(":", 1)[1]: c for c in add_edition(now, then)[0]}
    assert [c.kind for c in chunks["declaration"].changes] == ["removed"]
    assert [c.kind for c in chunks["pit-lane"].changes] == ["new"]
    assert [c.kind for c in chunks["fpp-relevant-person"].changes] == ["amended"]  # renamed


def test_split_articles_keep_their_parts():
    parts = [
        make_chunk("B8.2.7", text, chunk_id=f"sporting:B8.2.7#{n}", part=n, total_parts=2)
        for n, text in ((1, f"B8.2.7 {SEALS}"), (2, "They stay for fifty hours after the Race."))
    ]
    for chunk in parts:
        chunk.document_title = NEXT
    chunks, _ = add_edition(rulebook({"B5.1.1": GRID}), [*rulebook({"B5.1.1": GRID}, NEXT), *parts])
    assert [c.chunk_id for c in chunks] == [
        "sporting:B5.1.1",
        "sporting:B8.2.7@2027#1",
        "sporting:B8.2.7@2027#2",
    ]


def test_an_announced_text_is_filed_under_the_chapter_of_its_rule():
    now = rulebook({"B8.2.9": SEALS, "B8.2.10": FUEL})
    then = rulebook(
        {"B8.2.7": SEALS, "B8.2.8": FUEL}, NEXT, in_2028={"B8.2.7": SEALS + " Twice.", "B9.9": GRID}
    )
    for chunk in then:
        where = ["ARTICLE B8: LIMITATIONS", "B8.2 Power Unit"]
        announced = ["APPENDIX B5: APPROVED CHANGES", "Changes for 2028"]
        chunk.heading_path = announced if chunk.applies_from else where
    for chunk in now:
        chunk.heading_path = ["ARTICLE B8: LIMITATIONS", "B8.2 Power Unit"]
    chunks = {c.chunk_id: c for c in combine([now, then])[0]}
    assert chunks["sporting:B8.2.7@2028"].heading_path == [
        "APPENDIX B5: APPROVED CHANGES",
        "Changes for 2028",
        "ARTICLE B8: LIMITATIONS",
        "B8.2 Power Unit",
    ]
    assert len(chunks["sporting:B9.9@2028"].heading_path) == 2  # new: it has no other place


def test_editions_are_saved_and_loaded(tmp_path):
    _, edition = merge(rulebook({"B5.1.1": GRID}), {"B5.1.1": GRID})
    save_editions(tmp_path / "editions.json", [edition])
    assert load_editions(tmp_path / "editions.json") == [edition]
    assert load_editions(tmp_path / "missing.json") == []
