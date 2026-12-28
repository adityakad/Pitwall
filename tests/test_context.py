"""What the model reads besides the search results, and the checks on what it says about them."""

from qdrant_client import QdrantClient

from fakes import HashEmbedder, make_chunk
from pitwall.answer import Answerer
from pitwall.answer.context import (
    Context,
    check_references,
    drop_unbacked_changes,
    mend_unless,
    name_abbreviations,
    name_articles,
    name_versions,
    only_quoted,
    read_out_rows,
    right_numbers,
    say_once,
    tell_extra_first,
    unbacked_years,
)
from pitwall.answer.prompt import build_prompt
from pitwall.config import Settings
from pitwall.ingest.changes import mark_changes
from pitwall.retrieval import RetrievalComponents
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.vector import QdrantIndex
from test_answer import ScriptedGenerator, llm


def version(article_id: str, text: str, year: int | None = None):
    chunk_id = f"sporting:{article_id}" + (f"@{year}" if year else "")
    return make_chunk(article_id, text, "Limits", chunk_id=chunk_id, applies_from=year)


CHUNKS = mark_changes(
    [
        version("B8.2.1", "B8.2.1 Power Units are sealed."),
        version("B8.2.2", "B8.2.2 Each driver may use no more than 2 MGU-K units."),
        version("B8.2.3", "B8.2.3 One additional unit of those listed in Article B8.2.2, in 2026."),
        version("B2.5.2", "B2.5.2 The Race distance is 305km."),
        version("B2.5.2", "B2.5.2 The Race distance is 290km.", 2027),
        version("B2.5.2", "B2.5.2 The Race distance is 305km.", 2028),
    ]
)
BY_ID = {c.chunk_id.removeprefix("sporting:"): c for c in CHUNKS}


def hit(chunk) -> RetrievedChunk:
    return RetrievedChunk(chunk=chunk, score=1.0)


def hits(*ids: str) -> list[RetrievedChunk]:
    return [hit(BY_ID[i]) for i in ids]


def ids(found: list[RetrievedChunk]) -> list[str]:
    return [h.chunk.chunk_id.removeprefix("sporting:") for h in found]


# --- what the model reads -----------------------------------------------------------


def test_the_article_that_adds_to_a_limit_comes_with_it():
    assert ids(Context(CHUNKS).complete(hits("B8.2.2"))) == ["B8.2.2", "B8.2.3"]


def _accounts():
    def rule(article_id: str, text: str, term: str = ""):
        chunk_id = f"financial:{article_id}" + (f":{term}" if term else "")
        title = term.replace("-", " ").title() if term else None
        return make_chunk(article_id, text, title, chunk_id=chunk_id, document="financial")

    return [
        rule("D7.1.1", "D7.1.1 By the Reporting Deadline, an F1 Team must submit its accounts."),
        rule("D10.3.3", "D10.3.3 A Material Breach arises when costs exceed the Cost Cap by 2%."),
        rule("D10.3.4", "D10.3.4 A Material Breach brings a deduction of points."),
        rule("D10.4.1", "D10.4.1 The Panel hears an F1 Team."),
        rule("Appendix D1", "“Reporting Deadline” means 31 March.", "reporting-deadline"),
        rule(
            "Appendix D1",
            "“Material Breach” has the meaning set out in Article D10.3.3.",
            "material-breach",
        ),
        rule("Appendix D1", "“Panel” means the panel of Article 12 in Section A1.", "panel"),
    ]


def test_what_a_term_means_comes_with_the_rule_when_it_holds_a_number():
    rules = _accounts()
    context = Context(rules)

    def read(*positions: int) -> list[str]:
        return [h.chunk.chunk_id for h in context.complete([hit(rules[p]) for p in positions])]

    deadline = "financial:Appendix D1:reporting-deadline"
    assert read(0) == ["financial:D7.1.1", deadline]
    assert read(2) == ["financial:D10.3.4", "financial:D10.3.3"]  # the article that defines it
    assert read(2, 1) == ["financial:D10.3.4", "financial:D10.3.3"]  # found already
    assert read(3) == ["financial:D10.4.1"]  # an article's number tells nothing
    assert read(3, 1, 0) == ["financial:D10.4.1", "financial:D10.3.3", "financial:D7.1.1"]

    prompt = build_prompt("When are the accounts due?", context.complete([hit(rules[0])]))
    assert "PASSAGE 2: Article Appendix D1 (Reporting Deadline)" in prompt
    assert "says what a term in PASSAGE 1 means" in prompt


def _sessions():
    ttcs = (
        "“Total Time Classified Session” (or “TTCS”) is a session of several laps. Total Time "
        "Classified Sessions include, but are not limited to, the Sprint and the Race."
    )
    return [
        make_chunk("B1.6.4", "B1.6.4 During a TTCS, a Stop-and-Go Penalty. The MGU-K stays on."),
        make_chunk("Appendix B1", ttcs, chunk_id="sporting:Appendix B1:ttcs"),
        make_chunk(
            "Appendix C1",
            "“Motor Generator Unit - Kinetic” (“MGU-K”): the electric motor.",
            chunk_id="technical:Appendix C1:mgu-k",
            document="technical",
        ),
    ]


def test_abbreviations_are_given_by_the_rulebooks_names():
    rules = _sessions()
    found = Context(rules).complete([hit(rules[0])])
    assert found[0].abbreviations == {
        "TTCS": "Total Time Classified Session (such as the Sprint and the Race)",
        "MGU-K": "Motor Generator Unit - Kinetic",
    }
    prompt = build_prompt("What if the pit lane is closed?", found)
    assert "TTCS: Total Time Classified Session (such as the Sprint and the Race)." in prompt
    assert "Abbreviations" not in build_prompt("Limits?", hits("B8.2.1"))


def test_a_made_up_name_for_an_abbreviation_is_put_right():
    rules = _sessions()
    found = Context(rules).complete([hit(rules[0])])
    said = "In a Timed Track Competition Session (TTCS), a Stop-and-Go Penalty."
    right = "In a Total Time Classified Session (TTCS), a Stop-and-Go Penalty."
    assert name_abbreviations(said, found) == right
    assert name_abbreviations(right, found) == right
    kinetic = "The Motor Generator Unit - Kinetic (MGU-K) or the electric motor (MGU-K)."
    assert name_abbreviations(kinetic, found) == kinetic


def test_a_term_that_many_rules_use_is_not_explained():
    rules = _accounts()
    many = [
        make_chunk(f"D8.1.{n}", f"D8.1.{n} Before the Reporting Deadline.", document="financial")
        for n in range(1, 12)
    ]
    assert len(Context([*rules, *many]).complete([hit(rules[0])])) == 1


def test_other_years_text_comes_with_an_article_both_ways():
    context = Context(CHUNKS)
    # 2028 repeats the current rule word for word, so it is described, not shown again.
    assert ids(context.complete(hits("B2.5.2"))) == ["B2.5.2", "B2.5.2@2027"]
    assert ids(context.complete(hits("B2.5.2@2027"))) == ["B2.5.2@2027", "B2.5.2"]


def split(article_id: str, *texts: str, year: int | None = None):
    base = version(article_id, "", year)
    return [
        base.model_copy(
            update={
                "chunk_id": f"{base.chunk_id}#{n}",
                "text": text,
                "part": n,
                "total_parts": len(texts),
            }
        )
        for n, text in enumerate(texts, start=1)
    ]


def test_a_long_article_near_the_top_is_read_whole():
    # Seen live: the seventh limit of Art. B8.2.2, stored in its second part, was left out.
    parts = split("B8.2.2", "B8.2.2 No more than:\na. 3 engines", "g. 5 ancillaries")
    [found] = Context(parts).complete(
        [RetrievedChunk(chunk=parts[1], score=2.0), RetrievedChunk(chunk=parts[0], score=1.0)]
    )
    assert found.chunk.text == "B8.2.2 No more than:\na. 3 engines\ng. 5 ancillaries"
    assert found.score == 2.0


def test_an_article_read_whole_leaves_its_other_places_to_the_next_results():
    # "How many demonstration events ...?": three parts of one article took three of six places,
    # and the rule that answers the question came just after them.
    parts = split("B11.2.7", "B11.2.7 Tests:\na. one", "b. two", "c. three")
    others = [version(f"B11.7.{n}", f"B11.7.{n} Event {n}.") for n in (1, 2, 3)]
    found = Context([*parts, *others]).complete([hit(c) for c in [*parts, *others]], places=3)
    assert ids(found) == ["B11.2.7#1", "B11.7.1", "B11.7.2"]


def test_a_lower_result_that_names_the_best_one_is_read_too():
    # Seen in the eval: the penalty was found, and not that it can't be appealed.
    penalty = version("B8.2.8", "B8.2.8 A grid place penalty for each additional element.")
    between = [version(f"B2.5.{n}", f"B2.5.{n} The grid.") for n in (1, 2)]
    appeal = version("B1.9.7", "B1.9.7 No appeals against penalties under Article B8.2.")
    elsewhere = version("B5.1.1", "B5.1.1 See Article B8.20 and Article B2.5.")
    context = Context([penalty, *between, appeal, elsewhere])
    results = [hit(c) for c in (penalty, *between, elsewhere, appeal)]

    found = context.complete(results, places=3)
    assert ids(found) == ["B8.2.8", "B1.9.7", "B2.5.1", "B2.5.2"]
    assert [h.added for h in found] == [None, "related", None, None]
    assert ids(context.complete(results[:4], places=3)) == ["B8.2.8", "B2.5.1", "B2.5.2"]
    assert context.complete([], places=3) == []


def test_the_other_years_text_of_a_long_article_is_whole_too():
    chunks = mark_changes(
        split("B8.2.2", "B8.2.2 No more than:\na. 3 engines.", "g. 5 ancillaries.")
        + split("B8.2.2", "B8.2.2 No more than:\na. 4 engines.", "g. 5 ancillaries.", year=2027)
    )
    found = Context(chunks).complete([RetrievedChunk(chunk=chunks[0], score=1.0)])
    assert [h.chunk.applies_from for h in found] == [None, 2027]
    assert all(h.chunk.text.endswith("g. 5 ancillaries.") for h in found)


def test_a_very_long_article_is_only_read_by_the_part_found():
    parts = split("C4", *(f"row {n}" for n in range(1, 6)))
    [found] = Context(parts).complete([RetrievedChunk(chunk=parts[2], score=1.0)])
    assert found.chunk == parts[2]


def test_nothing_is_shown_twice():
    found = Context(CHUNKS).complete(hits("B2.5.2", "B2.5.2@2027", "B8.2.3", "B8.2.2"))
    assert ids(found) == ["B2.5.2", "B2.5.2@2027", "B8.2.3", "B8.2.2"]


def test_prompt_says_when_each_passage_applies_and_what_changes():
    prompt = build_prompt("How long is a race?", Context(CHUNKS).complete(hits("B2.5.2", "B8.2.1")))
    first, second, third = prompt.split("PASSAGE ")[1:]
    assert "current rule, in force until the end of 2026" in first
    change = "“The Race distance is 305km.” becomes “The Race distance is 290km.”"
    assert f"- In 2027 only: {change}." in first
    assert "- From 2028: the current rule applies again, word for word." in first
    assert "NOT IN FORCE YET: approved for 2027 only" in second
    assert "APPROVED CHANGES" not in second  # said once per article
    assert "current rule; no approved change for later years" in third


def test_prompt_links_a_limit_and_its_addition():
    prompt = build_prompt("How many MGU-Ks?", hits("B8.2.2", "B8.2.3"))
    first, second = (p for p in prompt.split("\n\n") if p.startswith(("PASSAGE 1:", "PASSAGE 2:")))
    assert "read with PASSAGE 2, which add to it or limit it" in first
    assert "adds to or limits PASSAGE 1" in second


def test_the_link_is_said_again_right_before_the_question():
    # Seen live: the notes mentioned the extra unit for 2026 and the answer left it out.
    hits = [RetrievedChunk(chunk=c, score=1.0) for c in CHUNKS[1:3]]
    end = build_prompt("How many?", hits).split("TEXT:")[-1]
    assert "PASSAGE 1 is not the whole rule" in end
    assert "without what PASSAGE 2 adds to it" in end
    assert "not the whole rule" not in build_prompt("How many?", hits[:1])


def test_the_model_learns_what_the_rulebook_calls_things():
    hits = [RetrievedChunk(chunk=CHUNKS[1], score=1.0)]
    prompt = build_prompt("How much battery energy can be recovered per lap?", hits)
    assert '"battery": Energy Store ES ERS' in prompt
    assert "Recharge" in prompt
    assert prompt.endswith("Question: How much battery energy can be recovered per lap?")
    assert "may call the words" not in build_prompt("Who seals Power Units?", hits)


def test_question_about_a_later_year_gets_the_facts_for_that_year():
    prompt = build_prompt("Are races shorter in 2027?", hits("B2.5.2", "B8.2.1"))
    assert "Approved changes apply in 2027 to: B2.5.2." in prompt
    assert "No change is approved for 2027 to: B8.2.1;" in prompt
    assert "The question asks about" not in build_prompt("Race length in 2026?", hits("B2.5.2"))


def test_a_restored_rule_counts_as_unchanged_for_that_year():
    prompt = build_prompt("Race length in 2028?", hits("B2.5.2"))
    assert "No change is approved for 2028 to: B2.5.2;" in prompt


# The later rulebook drops B8.3.2, so B8.3.3 (reworded) and B8.3.4 (as it was) move up.
def _moved_up():
    from pitwall.ingest.editions import add_edition

    seals = "The FIA attaches {} seals to each element before its first use."
    gearbox = "Each driver has one gearbox for four Competitions in a row."
    grid = "The grid follows the fastest lap of each driver in Qualifying."
    swaps = "A team may swap Power Unit elements between the two cars it enters."
    now = [
        make_chunk("B8.3.1", f"B8.3.1 {grid}"),
        make_chunk("B8.3.2", f"B8.3.2 {swaps}"),
        make_chunk("B8.3.3", f"B8.3.3 {seals.format('four')}"),
        make_chunk("B8.3.4", f"B8.3.4 {gearbox}"),
    ]
    then = [
        make_chunk("B8.3.1", f"B8.3.1 {grid}"),
        make_chunk("B8.3.2", f"B8.3.2 {seals.format('five')}"),
        make_chunk("B8.3.3", f"B8.3.3 {gearbox}"),
    ]
    for chunk in then:
        chunk.document_title = "2027 F1 Regulations - Section B [Sporting]"
    return {c.chunk_id.removeprefix("sporting:"): c for c in add_edition(now, then)[0]}


MOVED_UP = _moved_up()


def moved_up(*names: str) -> list[RetrievedChunk]:
    return [RetrievedChunk(chunk=MOVED_UP[n], score=1.0) for n in names]


def test_prompt_says_what_becomes_of_a_rule_in_the_next_rulebook():
    prompt = build_prompt("Limits?", moved_up("B8.3.1", "B8.3.2", "B8.3.3", "B8.3.4"))
    first, second, third, fourth = prompt.split("PASSAGE ")[1:5]
    assert "current rule; the 2027 rulebook repeats it word for word" in first
    assert "From 2027: this rule is not in the 2027 rulebook." in second
    assert "APPROVED CHANGES to Article B8.3.3:" in third
    assert "- From 2027 (it is Article B8.3.2 then): “" in third
    assert "“attaches five seals" in third or "five seals" in third
    assert "- From 2027: the same rule, word for word, is Article B8.3.3." in fourth


def test_question_about_the_next_season_names_each_rule_by_its_number_now():
    prompt = build_prompt("Limits in 2027?", moved_up("B8.3.1", "B8.3.2@2027", "B8.3.2"))
    assert "Approved changes apply in 2027 to: B8.3.3 (then B8.3.2)." in prompt
    assert "Not in the 2027 rulebook: B8.3.2. If one of these is the rule that was" in prompt
    assert "The 2027 rulebook repeats these word for word: B8.3.1;" in prompt
    assert build_prompt("Limits next season?", moved_up("B8.3.1")).count("asks about 2027") == 1


def test_a_condition_that_only_names_this_season_is_met_by_everyone():
    extra = version(
        "B8.2.3",
        "B8.2.3 One additional unit, in the following conditions:\n"
        "a. In the 2026 Championship\n"
        "b. If the supplier is in its first year.",
    )
    hits = [hit(BY_ID["B8.2.2"]), hit(extra)]
    said = (
        "The conditions listed in Article B8.2.3 are alternatives: one is enough. "
        'It applies to every driver today, because "In the 2026 Champ'
    )
    assert said in build_prompt("How many MGU-Ks?", hits)
    assert "applies to every driver" not in build_prompt("How many MGU-Ks in 2027?", hits)
    unmet = extra.model_copy(update={"text": extra.text.replace("2026", "2027")})
    assert "applies to every driver" not in build_prompt("How many MGU-Ks?", [hit(unmet)])


def test_a_condition_is_met_in_the_season_the_question_is_about():
    """Seen live: the 2027 answer left out the extra unit that every driver gets."""
    text = "B8.2.3 One more:\na. In the {} Championship"
    now = version("B8.2.3", text.format("2026")).model_copy(update={"applies_until": 2026})
    later = version("B8.2.3", text.format("2026, 2027 and 2028"), 2027)
    every = (
        "Article {} are alternatives: one is enough. "
        'It applies to every driver {}, because "In the 2026'
    )
    old, new = "B8.2.3", "B8.2.3 (2027 version)"
    both = [hit(now), hit(later)]
    asked_2027 = build_prompt("How many MGU-Ks in 2027?", both)
    assert every.format(new, "in 2027") in asked_2027
    assert "Article B8.2.3 are alternatives" not in asked_2027
    assert every.format(new, "in 2028") in build_prompt("How many MGU-Ks in 2028?", both)
    assert "applies to every driver" not in build_prompt("How many MGU-Ks in 2029?", both)
    today = build_prompt("How many MGU-Ks?", both)
    assert every.format(old, "today") in today and "version) are alternatives" not in today
    compared = build_prompt("More MGU-Ks in 2027 than in 2026?", both)
    assert every.format(old, "today") in compared and every.format(new, "in 2027") in compared


def test_versions_that_share_only_a_number_are_not_read_together():
    context = Context(MOVED_UP.values())
    assert ids(context.complete(moved_up("B8.3.2@2027"))) == ["B8.3.2@2027", "B8.3.3"]
    assert ids(context.complete(moved_up("B8.3.2"))) == ["B8.3.2"]


def test_an_answer_may_give_the_number_a_rule_gets():
    shown = [MOVED_UP["B8.3.4"]]
    answer = "One gearbox (Art. B8.3.4). In 2027 this is Art. B8.3.3."
    assert check_references(answer, shown) == answer
    assert check_references("One gearbox (Art. B8.3.9).", shown) == "One gearbox."


def test_a_repeated_rule_backs_what_it_says_for_that_year_but_no_change():
    grid = [MOVED_UP["B8.3.1"]]
    assert unbacked_years("In 2027 the grid follows Qualifying (Art. B8.3.1).", grid) == []
    changed = "From 2027 the grid will be reduced to 20 cars (Art. B8.3.1)."
    assert unbacked_years(changed, grid) == ["2027"]
    assert drop_unbacked_changes(changed, grid) == ("", [changed])


# --- claims about changes -------------------------------------------------------------

STAFF = version("B9.2.1", "B9.2.1 No more than sixty (60) people may work on the cars.")


def test_an_invented_change_is_taken_out():
    answer = "Sixty people (Art. B9.2.1). From 2027 this limit is reduced to fifty (Art. B9.2.1)."
    kept, dropped = drop_unbacked_changes(answer, [STAFF])
    assert kept == "Sixty people (Art. B9.2.1)."
    assert dropped == ["From 2027 this limit is reduced to fifty (Art. B9.2.1)."]


def test_an_approved_change_stays():
    answer = "305km (Art. B2.5.2). In 2027 only, this changes to 290km (Art. B2.5.2)."
    assert drop_unbacked_changes(answer, [BY_ID["B2.5.2"]]) == (answer, [])


def test_saying_that_nothing_changes_stays():
    answer = "No change has been approved for 2027: the limit is sixty (Art. B9.2.1)."
    assert drop_unbacked_changes(answer, [STAFF]) == (answer, [])
    assert unbacked_years(answer, [STAFF]) == []


def test_a_year_written_in_the_rule_itself_is_backed():
    table = version("C8.1.8", "The limit is 6 units until 2027 and will be 5 from 2028.")
    answer = "Six units, which is reduced to five from 2028 (Art. C8.1.8)."
    assert drop_unbacked_changes(answer, [table]) == (answer, [])


def test_a_word_for_a_change_in_the_rules_own_words_claims_no_change():
    pit_lane = version(
        "B1.6.3",
        "B1.6.3 A speed limit of 80km/h will be imposed in the Pit Lane. However, this limit may "
        "be amended by the Race Director.",
    ).model_copy(update={"same_in": 2027})
    answer = (
        "In 2027, a speed limit of 80km/h will be imposed in the Pit Lane, though this limit may "
        "be amended by the Race Director (Art. B1.6.3)."
    )
    assert drop_unbacked_changes(answer, [pit_lane]) == (answer, [])
    assert unbacked_years(answer, [pit_lane]) == []
    invented = "In 2027 this limit will be amended to 60km/h (Art. B1.6.3)."
    assert drop_unbacked_changes(invented, [pit_lane]) == ("", [invented])


def test_the_eval_metric_is_stricter_than_the_guard():
    answer = "Sixty people, also in 2027 (Art. B9.2.1)."  # not worded as a change: kept
    assert drop_unbacked_changes(answer, [STAFF]) == (answer, [])
    assert unbacked_years(answer, [STAFF]) == ["2027"]


# --- article references -----------------------------------------------------------------


def test_reference_to_a_future_text_says_which_year():
    future = BY_ID["B2.5.2@2027"]
    assert name_versions("290km (Art. B2.5.2).", [future]) == "290km (Art. B2.5.2, 2027 version)."
    assert name_versions("290km (Art. B2.5.2.a).", [future]) == (
        "290km (Art. B2.5.2.a, 2027 version)."
    )
    assert name_versions("Ten (Art. B2.5.2 a.). Five (Art. B2.5.2(b)).", [future]) == (
        "Ten (Art. B2.5.2 a., 2027 version). Five (Art. B2.5.2(b), 2027 version)."
    )
    for clause in ("", "a", ".a.i", " (o)"):
        said = f"290km (Art. B2.5.2{clause}, 2027 version)."
        assert name_versions(said, [future]) == said
    assert name_versions("(Art. B2.5.2 and B2.5.3)", [future]) == "(Art. B2.5.2 and B2.5.3)"


def test_a_removed_rule_has_no_version_for_the_year_it_is_gone():
    removed, namesake = MOVED_UP["B8.3.2"], MOVED_UP["B8.3.2@2027"]
    said = "From 2027 this is not in the rulebook (Art. B8.3.2, 2027 version)."
    assert name_versions(said, [removed]) == "From 2027 this is not in the rulebook (Art. B8.3.2)."
    assert name_versions(said, [removed, namesake]) == said


def test_reference_stays_plain_when_the_current_rule_is_cited_too():
    both = [BY_ID["B2.5.2"], BY_ID["B2.5.2@2027"]]
    assert name_versions("305km (Art. B2.5.2).", both) == "305km (Art. B2.5.2)."


def test_passage_number_written_as_an_article_is_put_right():
    shown = [BY_ID["B8.2.1"], BY_ID["B8.2.2"]]
    assert check_references("Two (Art. B2).", shown) == "Two (Art. B8.2.2)."


def test_article_that_was_never_shown_is_taken_out():
    shown = [BY_ID["B8.2.3"]]
    assert check_references("Three (Art. B9.9.9).", shown) == "Three."
    # but one that a shown article names, or its section, is fine
    for known in ("Two (Art. B8.2.2).", "Two (Art. B8.2)."):
        assert check_references(known, shown) == known


def test_articles_named_in_a_passage_come_with_their_heading():
    usage = make_chunk(
        "B8.2.1", "B8.2.1 See Article B8.2.", heading_path=["ARTICLE B8: PARTS", "B8.2 Engine Use"]
    )
    later = usage.model_copy(
        update={"applies_from": 2027, "heading_path": ["ARTICLE B8: PARTS", "B8.2 Units"]}
    )
    appeal = make_chunk("B1.9.7", "B1.9.7 Not for a drop under Article B8.2 or B8.2.8, or B9.1.")
    context = Context([usage, later, appeal])
    [hit] = context.complete([RetrievedChunk(chunk=appeal, score=1)])
    assert hit.refers_to == {"B8.2": "Engine Use"}  # B8.2.8 has no heading, B9.1 is unknown
    assert "are about: B8.2: Engine Use." in build_prompt("Can we appeal?", [hit])
    next_year = appeal.model_copy(update={"applies_from": 2027})
    [hit] = context.complete([RetrievedChunk(chunk=next_year, score=1)])
    assert hit.refers_to == {"B8.2": "Units"}
    [own] = context.complete([RetrievedChunk(chunk=usage, score=1)])
    assert own.refers_to == {}  # its own section is in its header


def test_a_claim_gets_the_number_of_the_article_it_quotes():
    returned = "Any set of returned tyres must also be handed to the Tyre Supplier before the start"
    listed = "The Tyre Supplier will publish a list of the tyres each driver has available."
    a, b = make_chunk("B6.4.2", f"B6.4.2 {returned}."), make_chunk("B6.4.3", f"B6.4.3 {listed}")
    said = f"Tyres are returned electronically (Art. B6.4.1). {returned} (Art. {{}})."
    first = (make_chunk("B6.4.1", "B6.4.1 Tyres are returned electronically."), "electronically")
    quotes, shown = [first, (a, returned)], [first[0], a, b]
    assert right_numbers(said.format("B6.4.3"), quotes, shown) == said.format("B6.4.2")
    assert right_numbers(said.format("B6.4.2"), quotes, shown) == said.format("B6.4.2")
    # a number the quoted rule names itself belongs to its words, and a quoted one stays
    names_it = make_chunk("B6.4.2", f"B6.4.2 {returned} (Article B6.4.3).")
    assert right_numbers(said.format("B6.4.3"), [first, (names_it, returned)], shown) == (
        said.format("B6.4.3")
    )
    both = [*quotes, (b, listed)]
    assert right_numbers(said.format("B6.4.3"), both, shown) == said.format("B6.4.3")
    # nothing quoted has the claim's words: nobody knows better
    other = "Wet tyres are handed out by the FIA on the grid (Art. B6.4.3)."
    assert right_numbers(other, quotes, shown) == other
    assert right_numbers(said.format("B6.4.3"), [], shown) == said.format("B6.4.3")


def test_a_corrected_number_keeps_only_a_clause_the_article_has():
    text = "B11.7.1 Each Competitor may carry out:\na. Two events with a Current Car."
    rule, quote = make_chunk("B11.7.1", text), "Each Competitor may carry out: a. Two events with a"
    said = "Each Competitor may carry out two events with a car (Art. B10.1{})."
    for clause, kept in (("a", "a"), (" a.", " a."), ("b", ""), ("", "")):
        assert right_numbers(said.format(clause), [(rule, quote)], [rule]) == (
            f"Each Competitor may carry out two events with a car (Art. B11.7.1{kept})."
        )


def test_a_source_without_a_quote_is_left_out_beside_one_that_has_one():
    quoted = {"B5.6.2", "B5.13.2", "Appendix B1"}
    for said, kept in (
        ("(Art. B5.6.2, B5.10.3)", "(Art. B5.6.2)"),
        ("(Art. B5.10.3, B5.6.2)", "(Art. B5.6.2)"),
        ("(Art. B5.13.2b, Art. B5.15.2f)", "(Art. B5.13.2b)"),
        ("(Art. B5.10.3, 2027 version, Art. B5.6.2, 2027 version)", "(Art. B5.6.2, 2027 version)"),
        ("(Appendix A1, Appendix B1)", "(Appendix B1)"),
        # both have one, its section stands for it, or none has: nothing to take out
        ("(Art. B5.6.2, Appendix B1)", None),
        ("(Art. B5.13, Art. B5.6.2)", None),
        ("(Art. B5.10.3, Art. B5.15.2)", None),
        ("(Art. B5.1)", None),  # not the section of B5.13.2
        ("(two of them)", None),
    ):
        assert only_quoted(f"Slow down {said}.", quoted) == f"Slow down {kept or said}."


def test_an_unless_told_the_wrong_way_round_is_mended():
    rule = make_chunk("B8.2.2", "Unless a driver\ndrives for more than one Competitor, use three.")
    said = "Three. This does not apply {} a driver drives for two teams (Art. B8.2.2)."
    assert mend_unless(said.format("unless"), [rule]) == said.format("if")
    assert mend_unless(said.format("if"), [rule]) == said.format("if")
    # the passage has no such exception, or says it in these very words
    other = make_chunk("B9.1.1", "Three, unless the FIA says otherwise.")
    same = make_chunk("B9.1.2", "This does not apply unless it rains.")
    for shown in ([other], [rule, same], []):
        assert mend_unless(said.format("unless"), shown) == said.format("unless")


def test_a_short_answer_that_the_next_sentence_repeats_is_left_out():
    full = "The number of forward gear ratios must be 8 (Art. C9.6.1)."
    for short in ("8.", "8 (Art. C9.6.1).", "8 forward ratios (Art. C9.6.1 a)."):
        assert say_once(f"{short} {full}") == full
        assert say_once(f"{short} {full} One is reverse.") == f"{full} One is reverse."
    long = "No team may have more than sixty people at work on its cars within the circuit, in all."
    for kept in (
        full,
        f"7 or 8. {full}",  # says more than the next sentence
        f"No, 8. {full.replace('must be', 'is no less than')}",
        f"Sixty. {long}",  # the short answer to a long rule is worth having
        "8 (Art. C9.6.1). The number of gears must be 8.",  # else the article would go too
        "",
    ):
        assert say_once(kept) == kept


def test_one_more_for_the_season_is_told_in_the_first_sentence():
    rules = [
        make_chunk("B8.2.2", "Each driver may use no more than three engines and two motors."),
        make_chunk("B8.2.3", "One more of each element listed in Article B8.2.2 in the 2026 ..."),
    ]
    limits = "3 engines and 2 motors, unless a driver drives for more than one (1) Competitor"
    more = (
        "Each driver may use an additional unit for each of the elements listed in Article B8.2.2 "
        "in the 2026 Championship (Art. B8.2.3 a.)."
    )
    assert tell_extra_first(f"{limits} (Art. B8.2.2). It is so. {more}", rules) == (
        f"{limits} (Art. B8.2.2), and one more of each in 2026 (Art. B8.2.3 a.). It is so. {more}"
    )
    assert tell_extra_first(f"2 motors (Art. B8.2.2 f.). {more}", rules) == (
        f"2 motors (Art. B8.2.2 f.), and one more in 2026 (Art. B8.2.3 a.). {more}"
    )
    later = more.replace("2026", "2026, 2027 and 2028")
    assert tell_extra_first(f"2 motors (Art. B8.2.2). {later}", rules).startswith(
        "2 motors (Art. B8.2.2), and one more in 2026, 2027 and 2028 (Art. B8.2.3 a.). Each"
    )
    for kept in (
        f"3 engines (Art. B8.2.2), and one more in 2026 (Art. B8.2.3). {more}",
        f"Yes, 3 engines (Art. B8.2.2). {more}",
        f"Ten grid places (Art. B8.2.8). {more}",  # another rule: nothing is added to that
        f"3 engines. {more}",
        "3 engines (Art. B8.2.2). An additional unit is for new makers (Art. B8.2.3 b.).",
        "3 engines (Art. B8.2.2).",
        "",
    ):
        assert tell_extra_first(kept, rules) == kept


def test_an_answer_names_an_article_it_cites():
    rule, term = make_chunk("C2.3.3", "3400mm"), make_chunk("Appendix C1", "")
    assert name_articles("At most 3400mm.", [rule]) == "At most 3400mm (Art. C2.3.3)."
    assert name_articles("At most 3400mm", [rule, rule, term]) == (
        "At most 3400mm (Art. C2.3.3, Appendix C1)."
    )
    said = "At most 3400mm (Art. C2.3.3)."
    assert name_articles(said, [rule, term]) == said  # naming one is enough
    assert (name_articles("", [rule]), name_articles("Yes.", [])) == ("", "Yes.")


def test_an_appendix_is_not_called_an_article():
    passages = [make_chunk("Appendix C1", "“Engine Cubic Capacity”: The volume swept.")]
    assert check_references("Swept volume (Art. Appendix C1).", passages) == (
        "Swept volume (Appendix C1)."
    )


def test_an_answer_says_how_each_article_was_found():
    index = QdrantIndex(QdrantClient(":memory:"), "test")
    index.build(CHUNKS, HashEmbedder())
    settings = Settings(_env_file=None, retrieval_candidates=3)
    components = RetrievalComponents(settings, chunks=CHUNKS, embedder=HashEmbedder(), index=index)
    answerer = Answerer(
        components.build("hybrid"), ScriptedGenerator(llm()), k=2, context=Context(CHUNKS)
    )
    response = answerer.ask("How many MGU-K units may a driver use in a season?")
    assert response.search_terms == ["Championship"]
    read = {p.entry_id.removeprefix("sporting:"): p for p in response.read}
    assert [f"sporting:{e}" for e in read] == response.read_entry_ids

    found = read["B8.2.2"]  # the words find it, and its place in each list is told
    assert (found.ranks["bm25"], found.ranks["rrf"], found.added) == (1, 1, None)
    assert found.scores.keys() == found.ranks.keys()
    builds_on_it = read["B8.2.3"]  # it is read for naming that one, not for its own place
    assert builds_on_it.added == "related"
    assert builds_on_it.ranks["rrf"] > 2


def test_a_copied_table_row_is_read_out():
    row = "Each driver gets: | Tyres: Soft | Standard: 8 | Alternative: 6 | (Art. B6.2.4)."
    assert read_out_rows(row) == (
        "Each driver gets: Tyres: Soft; Standard: 8; Alternative: 6 (Art. B6.2.4)."
    )
    assert read_out_rows("Soft tyres | Standard: 8 (Art. B6.2.4).") == (
        "Soft tyres; Standard: 8 (Art. B6.2.4)."
    )
    assert read_out_rows("Two: one (Art. B6.2.4).") == "Two: one (Art. B6.2.4)."


def test_brackets_left_empty_by_an_unknown_article_go_with_their_year():
    said = "The price becomes 20.75 million (Art. B9.9.9, 2029 version)."
    assert check_references(said, [BY_ID["B8.2.1"]]) == "The price becomes 20.75 million."
