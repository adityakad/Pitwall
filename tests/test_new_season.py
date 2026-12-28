"""The same rulebooks once the later season has begun: its rules are the ones in force, and the
season before can still be looked up. Every rule keeps its id, so old links go on working."""

import json
from datetime import date

import pytest

from fakes import make_chunk
from pitwall.answer.context import Context, unbacked_years
from pitwall.answer.models import AskResponse, Citation
from pitwall.answer.prompt import build_prompt, prompt_sha, system_prompt, when_in_force
from pitwall.answer.service import say_deleted
from pitwall.evals.judge import build_judge_prompt
from pitwall.headlines import headlines
from pitwall.ingest.changes import current_season
from pitwall.ingest.deleted import from_before, not_seen_before
from pitwall.ingest.editions import combine
from pitwall.ingest.models import DeletedRule
from pitwall.library import Library
from pitwall.mcp_server import Rulebook
from pitwall.prepared import quotes_hold
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.seasons import Seasons, asks_about_the_past
from pitwall.share import make_token, read_token
from pitwall.wall import build

FIRST = {
    "B2.5.2": "Races cover the fewest laps which exceed a distance of 305km.",
    "B2.5.3": "The leader is shown the end-of-race signal once two hours have passed.",
    "B8.2.1": "Seals are described in Article B8.2.4.",
    "B8.2.2": "Each driver may use no more than three engines in a Championship.",
    "B8.2.3": "Spare gearboxes are kept in a locked room next to the garage.",
    "B8.2.4": "The FIA attaches four seals to every engine before it is first used.",
}
SECOND = {
    "B2.5.2": "Races cover the fewest laps which exceed a distance of 290km.",
    "B2.5.3": "The leader is shown the end-of-race signal once three hours have passed.",
    "B8.2.1": "Seals are described in Article B8.2.4.",
    "B8.2.2": "Each driver may use no more than three engines, in a Championship.",
    "B8.2.3": "The FIA attaches four seals to every engine before it is first used.",
    "B8.2.5": "Fans that cool the brakes must be off once the signal is given.",
}
THIRD = {"B2.5.2": "Races cover the fewest laps which exceed a distance of 305km."}
URLS = {("sporting", y): f"https://www.fia.com/{y}.pdf" for y in (2026, 2027)}
DISTANCE, TIME = "sporting:B2.5.2", "sporting:B2.5.3"


def book(season: int, rules: dict[str, str], announced: dict[str, str] | None = None) -> list:
    headings = {"B2": ["ARTICLE B2: FORMAT"], "B8": ["ARTICLE B8: LIMITS", "B8.2 Units"]}
    title = f"{season} F1 Regulations - Section B [Sporting]"
    common = {"document_title": title, "issue": f"Issue 0{season % 10}"}
    chunks = [
        make_chunk(
            number,
            f"{number} {text}",
            "Units" if number.startswith("B8") else "Distance",
            heading_path=headings[number[:2]],
            page_start=page,
            **common,
        )
        for page, (number, text) in enumerate(rules.items(), start=season % 100)
    ]
    for number, text in (announced or {}).items():
        chunk_id = f"sporting:{number}@{season + 1}"
        later = {"chunk_id": chunk_id, "applies_from": season + 1, "page_start": 94}
        chunks.append(make_chunk(number, f"{number} {text}", **later, **common))
    return chunks


def rulebooks(season: int | None):
    return combine([book(2026, FIRST), book(2027, SECOND, THIRD)], season)


@pytest.fixture(params=[None, 2027], ids=["in 2026", "in 2027"])
def either(request) -> Library:
    chunks, editions = rulebooks(request.param)
    return Library(chunks, URLS, editions)


@pytest.fixture(scope="module")
def begun() -> dict:
    return {c.chunk_id: c for c in rulebooks(2027)[0]}


@pytest.fixture(scope="module")
def library() -> Library:
    chunks, editions = rulebooks(2027)
    return Library(chunks, URLS, editions)


def hits(chunks: dict, *ids: str) -> list[RetrievedChunk]:
    return [RetrievedChunk(chunk=chunks[f"sporting:{i}"], score=1.0) for i in ids]


# --- the rules ------------------------------------------------------------------------


def test_every_rule_keeps_its_id_and_what_changes(begun):
    before = {c.chunk_id: c for c in rulebooks(None)[0]}
    assert begun.keys() == before.keys()
    assert {k: c.changes for k, c in begun.items()} == {k: c.changes for k, c in before.items()}
    assert (current_season(before.values()), current_season(begun.values())) == (2026, 2027)


def test_the_rules_in_force_are_those_of_the_later_rulebook(begun):
    now = {i: c for i, c in begun.items() if c.applies_from is None}
    assert {c.article_id: c.text.split(" ", 1)[1] for c in now.values()} == SECOND
    assert {c.document_title[:4] for c in now.values()} == {"2027"}
    same = begun["sporting:B8.2.2"]  # one comma more: as the newer rulebook prints it
    assert (same.same_in, same.page_start, "engines, in" in same.text) == (2026, 30, True)
    assert begun["sporting:B2.5.2@2027"].applies_until == 2027  # another change comes in 2028
    # its number is new and its words aren't: the old one is the double now
    seals = begun["sporting:B8.2.3@2027"]
    assert (seals.same_as, begun["sporting:B8.2.4"].same_as) == (None, "sporting:B8.2.3@2027")


def test_what_ended_is_kept_as_a_text_of_its_season(begun):
    past = {c.article_id: (c.applies_from, c.applies_until) for c in begun.values() if c.past}
    assert past == dict.fromkeys(("B2.5.2", "B2.5.3", "B8.2.3", "B8.2.4"), (2026, 2026))
    ahead = begun["sporting:B2.5.2@2028"]
    assert (ahead.applies_from, ahead.past) == (2028, False)


def test_only_a_season_with_its_own_rulebook_can_be_the_current_one():
    with pytest.raises(ValueError, match="2028"):
        rulebooks(2028)


def test_a_rule_crossed_out_in_the_old_rulebook_can_still_be_asked_about(begun):
    rule = DeletedRule(
        article_id="B8.2.5",
        title="Rain Hazard",
        text="If rain is likely.",
        document="sporting",
        issue="Issue 09",
        page=8,
    )
    [seen] = from_before([rule], list(begun.values()), 2026)
    assert (seen.season, seen.number_now) == (2026, "Units")
    assert "Issue 09 of the 2026 Sporting Regulations" in say_deleted(seen)
    assert "Issue 09 of the Sporting Regulations" in say_deleted(rule)
    back = begun["sporting:B8.2.5@2027"].model_copy(update={"title": "Rain Hazard"})
    assert from_before([rule], [back], 2026) == []  # it is a rule again
    # crossed out in the new rulebook: the text it had until then says what became of it
    gone = begun["sporting:B8.2.3"]
    known = rule.model_copy(update={"article_id": gone.article_id, "title": gone.title})
    assert not_seen_before([known, rule], list(begun.values())) == [rule]


# --- looking them up ------------------------------------------------------------------


def test_either_season_can_be_read_whichever_it_is(either):
    def listed(season):
        chapters = either.contents("sporting", season).chapters
        return [e.id for c in chapters for s in c.sections for e in s.entries]

    first = [DISTANCE, TIME, *(f"sporting:B8.2.{n}" for n in (1, 2, 3, 4))]
    second = [f"{DISTANCE}@2027", f"{TIME}@2027", "sporting:B8.2.1", "sporting:B8.2.2"]
    assert listed(2026) == first
    assert listed(2027) == [*second, "sporting:B8.2.3@2027", "sporting:B8.2.5@2027"]
    assert either.rules("B8.2.3", 2026) == ["sporting:B8.2.3"]
    assert either.rules("B8.2.3", 2027) == either.rules("B8.2.3", 2028) == ["sporting:B8.2.3@2027"]
    [number] = headlines(either)
    assert [(v.year, v.value) for v in number.values] == [
        *((2026, "305"), (2027, "290"), (2028, "305"))
    ]


def test_the_wall_compares_the_same_two_seasons(either):
    [section] = build(either, {})["sections"]
    assert [b["season"] for b in section["books"]] == [2026, 2027]
    rules = {r[0] or r[1]: r[2:] for c in section["chapters"] for r in c["rules"]}
    assert rules == {
        DISTANCE: ["amended", f"{DISTANCE}@2027"],
        TIME: ["amended", f"{TIME}@2027"],
        "sporting:B8.2.1": [],
        "sporting:B8.2.2": [],
        "sporting:B8.2.3": ["removed"],
        "sporting:B8.2.4": ["moved", "sporting:B8.2.3@2027"],
        SECOND["B8.2.5"]: ["new", "sporting:B8.2.5@2027"],
    }


def test_the_library_leads_from_one_season_to_the_other(library):
    [document] = library.documents()
    assert (document.season, document.pdf_url) == (2027, "https://www.fia.com/2027.pdf")
    [earlier] = document.earlier
    assert (earlier.season, earlier.entries, document.later) == (2026, 6, [])

    entry = library.entry(DISTANCE)  # an old link
    assert (entry.applies_from, entry.applies_until) == (2026, 2026)
    assert [(s.year, s.entry_id) for s in entry.seasons] == [
        (2026, DISTANCE),
        (2027, f"{DISTANCE}@2027"),
        (2028, DISTANCE),  # that text again
    ]
    assert entry.seasons[1].edits[0].removed == "305km"
    same = library.entry("sporting:B8.2.2")
    assert (same.repeated.season, same.repeated.page) == (2026, 29)
    assert same.repeated.pdf_url == "https://www.fia.com/2026.pdf#page=29"
    # "Article B8.2.4" in a rule both seasons share: 2027 has no such rule
    assert library.entry("sporting:B8.2.1").references == {}


# --- answering ------------------------------------------------------------------------


def test_the_model_is_told_which_season_it_is():
    assert "2027" in system_prompt(2027, before=2026)
    assert "NO LONGER IN FORCE" in system_prompt(2027, before=2026)
    assert "NO LONGER IN FORCE" not in system_prompt(2026)
    asked = "How long is a race?", []
    assert prompt_sha(*asked, system=system_prompt(2027, 2026)) != prompt_sha(*asked)


def test_the_prompt_tells_the_seasons_apart(begun):
    shown = hits(begun, "B2.5.2@2027", "B2.5.2", "B8.2.2", "B8.2.3")
    prompt = build_prompt("How long was a race in 2026?", shown)
    now, before, same, gone = prompt.split("PASSAGE ")[1:5]
    assert "current rule, in force until the end of 2027" in now
    assert "- Since 2027: “" in now and "305km.” became “" in now
    assert "- From 2028:" in now and "From 2027" not in now
    assert "NO LONGER IN FORCE: the rule in 2026" in before
    assert "current rule, word for word the same as in 2026" in same
    assert "NO LONGER IN FORCE: the rule in 2026" in gone
    assert "- The 2027 rulebook no longer has this rule." in gone
    assert "The question asks about 2026, which is over." in prompt
    assert "Changed from 2026 to 2027: B2.5.2." in prompt


def test_a_new_rule_says_so_wherever_it_is_shown(begun):
    """The judge only sees the passages an answer cites, and took "it is new" for invented."""
    assert when_in_force(begun["sporting:B8.2.5@2027"]).startswith("current rule, new in 2027;")
    assert "new in" not in when_in_force(begun["sporting:B2.5.2@2027"])


def test_a_rule_that_ended_is_an_answer_for_the_season_without_it(begun):
    """ "Can parts be swapped in 2027?": the only rule about it ended, and the model refused."""
    prompt = build_prompt("Is a third element allowed in 2027?", hits(begun, "B8.2.2", "B8.2.3"))
    assert "Rules that ended with 2026: B8.2.3. If one of these" in prompt
    assert "Rules that ended" not in build_prompt("How many?", hits(begun, "B8.2.2"))


@pytest.mark.parametrize(
    ("question", "past"),
    [
        ("Is the limit on wheel rims new this year?", True),
        ("Did it get more expensive to appeal this season?", True),
        ("Are races shorter in 2027?", True),
        ("Is the rain hazard still a thing?", True),
        ("Can a driver use more than three engines this year?", False),
        ("How many engines can a driver use in 2027?", False),
        ("Can a driver use one more engine in 2027?", False),
        ("Is a longer race allowed?", False),
        ("How many engines did the previous season allow?", True),
        ("How often may a team test its previous cars?", False),
    ],
)
def test_what_is_different_now_needs_the_season_before(question, past):
    assert asks_about_the_past(question, 2027) is past


def test_old_texts_come_along_only_when_the_question_is_about_them(begun):
    context = Context(begun.values())
    assert (context.now, context.before) == (2027, 2026)
    found = hits(begun, "B2.5.2@2027", "B2.5.3@2027")

    def read(past):
        return {h.chunk.chunk_id for h in context.complete(found, 8, past=past)}

    # the distance of 2026 comes along either way, as it returns in 2028
    assert TIME not in read(False) and DISTANCE in read(False)
    assert {TIME, DISTANCE} <= read(True)


@pytest.mark.parametrize(
    ("question", "year"),
    [
        ("How long is a race?", 2027),
        ("How long was a race last season?", 2026),
        ("Race distance in 2026?", 2026),
        ("Race distance in 2028?", 2028),
    ],
)
def test_questions_about_an_earlier_season_find_its_rules(begun, question, year):
    assert Seasons(begun.values()).asked(question) == year


def test_the_judge_is_told_what_changed_when_an_answer_cites_only_the_rule_in_force(begun):
    now, was = hits(begun, "B2.5.2@2027", "B2.5.2")
    changed = "What changed in Article B2.5.2: Since 2027: "
    prompt = build_judge_prompt("Is the race shorter this year?", "Yes.", [now])
    assert changed in prompt and "305km.” became “" in prompt
    assert "This year is 2027, and last year was 2026." in prompt
    # with both texts, it stands beside them already; and an ordinary question doesn't need it
    assert changed not in build_judge_prompt("Is the race shorter this year?", "Yes.", [now, was])
    assert "Facts from" not in build_judge_prompt("How long is the race?", "290 km.", [now])


def test_a_claim_about_the_season_before_needs_its_rule(begun):
    fans, distance = begun["sporting:B8.2.5@2027"], begun[f"{DISTANCE}@2027"]
    claim = "In 2026 the limit was four fans (Art. B8.2.5)."
    assert unbacked_years(claim, [begun["sporting:B8.2.1"]]) == []  # the same in both
    assert unbacked_years("In 2026 it was 305km (Art. B2.5.2).", [distance]) == []
    assert unbacked_years(claim.replace("2026", "2025"), [fans]) == []  # not a season here


# --- assistants, and answers from before ------------------------------------------------


def test_assistants_get_the_rule_in_force_and_can_ask_for_the_one_before(library):
    rules = Rulebook(library, lambda q, k: [], "https://pitwall.example")
    assert "290km" in rules.read_rule("B2.5.2")
    before = rules.read_rule("B2.5.2", 2026)
    assert "305km" in before and "Held for 2026 only; it has changed since." in before
    assert "Held for 2026 only; the rules no longer have it." in rules.read_rule("B8.2.3", 2026)
    assert "the same, word for word, in 2026" in rules.read_rule("B8.2.2")
    assert rules.list_changes() == rules.list_changes(2027)
    compared = rules.compare_seasons("B2.5.2")
    assert "305km" in compared and "290km" in compared


def answered(chunk, quote: str) -> AskResponse:
    citation = Citation(
        article_id=chunk.article_id,
        chunk_id=chunk.chunk_id,
        document=chunk.document,
        document_title=chunk.document_title,
        title=chunk.title,
        page=chunk.page_start,
        applies_from=chunk.applies_from,
        quote=quote,
    )
    return AskResponse(
        question="How long?",
        answer=f"See Art. {chunk.article_id}.",
        refused=False,
        citations=[citation],
        retrieval_setup="hybrid",
    )


@pytest.mark.parametrize(("number", "good"), [("B2.5.2", False), ("B8.2.1", True)])
def test_an_answer_from_the_year_before_is_only_kept_if_its_rule_still_holds(library, number, good):
    old = next(c for c in rulebooks(None)[0] if c.chunk_id == f"sporting:{number}")
    response = answered(old, old.text.split(" ", 1)[1])
    assert quotes_hold(response, library.parts) is good
    # a link to it still opens, and says so
    shared = read_token(make_token(response, "secret", date(2026, 12, 30)), "secret", library.parts)
    assert shared.outdated is not good
    assert shared.citations[0].applies_from == (None if good else 2026)


def test_an_answer_about_the_year_before_is_not_out_of_date(library):
    [old] = library.parts(DISTANCE)
    link = make_token(answered(old, "exceed a distance of 305km"), "secret", date(2027, 3, 1))
    shared = read_token(link, "secret", library.parts)
    assert not shared.outdated
    assert shared.citations[0].again_from == 2028  # the card says "2026, and again from 2028"


def test_only_a_text_that_is_over_can_return(begun):
    returns = {c.chunk_id: c.again_from for c in begun.values()}
    assert returns[DISTANCE] == 2028
    assert returns[f"{DISTANCE}@2027"] is None and returns[TIME] is None


def test_the_rule_data_carries_the_season(tmp_path):
    """What the app reads is the built data: it needs no setting of its own."""
    chunks, _ = rulebooks(2027)
    path = tmp_path / "chunks.jsonl"
    path.write_text("".join(c.model_dump_json() + "\n" for c in chunks))
    assert json.loads(path.read_text().splitlines()[0])["document_title"].startswith("2027")
    assert Library.load(path, tmp_path / "none.json").now == 2027
