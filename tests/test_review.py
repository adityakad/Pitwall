"""What a new issue changes, word by word, for the person who approves it."""

from pitwall.ingest.review import compare, marked, plain, unknown_words
from test_editions import FUEL, GRID, SEALS, TYRES, rulebook


def differences(old: dict[str, str], new: dict[str, str], **future):
    found = compare(rulebook(old), rulebook(new, page=11, **future))
    return {d.article_id: d for d in found}


def test_an_issue_that_says_the_same_changes_nothing():
    rules = {"B5.1.1": GRID, "B5.1.2": FUEL}
    assert differences(rules, rules) == {}


def test_an_edit_is_shown_among_the_words_around_it():
    found = differences({"B5.1.1": TYRES}, {"B5.1.1": TYRES.replace("two", "three")})
    [tyres] = found.values()
    assert (tyres.kind, tyres.page, tyres.was) == ("amended", 11, None)
    assert tyres.text == (
        "Every driver must use at least ~~two~~ **three** specifications of dry-weather tyres in "
        "the …"
    )


def test_words_that_only_come_or_only_go():
    old = FUEL.split()
    assert marked(old, [*old, "Never."]).endswith("the Race has been given. **Never.**")
    assert marked(old, old[1:]).startswith("~~No~~ fuel may be added")
    assert marked(old, old) == ""


def test_two_edits_close_together_share_the_words_between_them():
    old = [
        "a",
        "b",
        "c",
        "d",
        "e",
        "f",
        "g",
        "h",
        "i",
        "j",
        "k",
        "l",
        "m",
        "n",
        "o",
        "p",
        "q",
        "r",
        "s",
        "t",
        "u",
        "v",
        "w",
        "x",
        "y",
        "z",
    ]
    new = [w.upper() + "x" if w in "ej" else w for w in old]
    assert marked(old, new) == "a b c d ~~e~~ **Ex** f g h i ~~j~~ **Jx** k l m n o p …"
    far = [w.upper() + "x" if w in "ex" else w for w in old]
    assert marked(old, far) == ("a b c d ~~e~~ **Ex** f g h i j k … r s t u v w ~~x~~ **Xx** y z")


def test_a_rewritten_rule_is_shown_before_and_after():
    text = marked(GRID.split(), SEALS.split())
    assert text == f"~~{GRID}~~ **{SEALS}**"


def test_a_rule_that_moves_keeps_its_story():
    """B5.1.1 goes, and the rules after it move up. The rule after next also changes."""
    old = {"B5.1.1": GRID, "B5.1.2": FUEL, "B5.1.3": TYRES}
    new = {"B5.1.1": FUEL, "B5.1.2": TYRES.replace("two", "three")}
    found = compare(rulebook(old), rulebook(new))
    assert [(d.kind, d.was, d.article_id) for d in found] == [
        ("moved", "B5.1.2", "B5.1.1"),
        ("amended", "B5.1.3", "B5.1.2"),
        ("removed", None, "B5.1.1"),
    ]
    assert found[-1].text == f"~~{GRID}~~"


def test_a_new_rule_is_shown_whole_and_a_long_one_cut():
    found = differences({"B5.1.1": GRID}, {"B5.1.1": GRID, "B5.1.2": SEALS})
    assert found["B5.1.2"].kind == "new" and found["B5.1.2"].text == f"**{SEALS}**"
    long = " ".join(f"word{n}" for n in range(200))
    found = differences({"B5.1.1": GRID}, {"B5.1.1": GRID, "B5.1.2": long})
    assert found["B5.1.2"].text.endswith("word79 …**")


def test_what_is_announced_for_a_later_season_is_compared_with_itself():
    old = rulebook({"B5.1.1": TYRES}, in_2028={"B5.1.1": TYRES.replace("two", "three")})
    new = rulebook({"B5.1.1": TYRES}, in_2028={"B5.1.1": TYRES.replace("two", "four")})
    [found] = compare(old, new)
    assert (found.kind, found.season) == ("amended", 2028)
    assert "~~three~~ **four**" in found.text


def test_the_rules_cannot_format_the_page_or_call_people():
    assert plain("a*b_c [d] <e> @f #1 g|h") == (r"a\*b\_c \[d\] &lt;e&gt; &#64;f &#35;1 g\|h")


def test_a_misread_letter_shows_among_the_new_words():
    old = rulebook({"B5.1.1": "This does not affect the start."})
    new = rulebook({"B5.1.1": "This does not agect the Sprint start."})
    assert unknown_words(old, new) == ["agect", "sprint"]
    assert unknown_words(old, new, known="The Sprint is short.") == ["agect"]


def test_a_table_read_as_plain_lines_is_the_same_table():
    """One issue draws its lines, the next doesn't. And a tick is a letter of a symbol font."""
    table = "Sizes: | Part | Width | |---|---| | Wing | ✓ |"
    assert differences({"B5.1.1": table}, {"B5.1.1": "Sizes: Part Width Wing ü"}) == {}
    found = differences({"B5.1.1": table}, {"B5.1.1": "Sizes: Part Width Wing û"})
    assert found["B5.1.1"].text == "Sizes: Part Width Wing ~~✓~~ **✗**"


def test_a_cell_read_before_its_neighbour_is_no_change():
    cells = "Front Wing, Rear Wing, Floor Body, Gearbox Case, Brake Ducts, Wheel Nuts, Fuel Cell"
    other = "Front Wing, Brake Ducts, Rear Wing, Floor Body, Gearbox Case, Wheel Nuts, Fuel Cell"
    assert differences({"B5.1.1": f"| {cells} |"}, {"B5.1.1": f"| {other} |"}) == {}
    # in a sentence, the place of a word matters
    assert differences({"B5.1.1": cells}, {"B5.1.1": other})["B5.1.1"].kind == "amended"


def test_a_difference_knows_its_chapter_and_its_earlier_id():
    found = compare(rulebook({"B5.1.1": GRID, "B5.1.2": FUEL}), rulebook({"B5.1.1": FUEL}))
    [moved, removed] = found
    assert (moved.entry_id, moved.before_id) == ("sporting:B5.1.1", "sporting:B5.1.2")
    assert (removed.entry_id, removed.before_id) == ("sporting:B5.1.1", None)
    assert all(d.chapter for d in found)
