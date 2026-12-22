"""Approved changes, worked out by comparing the texts of an article's versions."""

from fakes import make_chunk
from pitwall.ingest.changes import mark_changes


def article(text: str, year: int | None = None, part: int = 0, article_id: str = "B2.5.2"):
    suffix = f"@{year}" if year else ""
    suffix += f"#{part}" if part else ""
    return make_chunk(
        article_id,
        text,
        chunk_id=f"sporting:{article_id}{suffix}",
        applies_from=year,
        part=part or 1,
        total_parts=max(part, 1),
    )


def summary(old: str, new: str) -> str:
    current, _ = mark_changes([article(old), article(new, 2027)])
    [change] = current.changes
    return change.summary


def test_changed_number_is_shown_with_its_words():
    rule = "The Race distance shall be equal to {}km in total."
    words = "“distance shall be equal to {}km in total.”"
    assert summary(rule.format(305), rule.format(290)) == (
        f"{words.format(305)} becomes {words.format(290)}"
    )


def test_added_and_removed_sentences():
    rule = "Overtaking is forbidden and the Pit Lane exit is closed."
    more = f"{rule} The suspension is added to the maximum time."
    assert summary(more, rule) == "“The suspension is added to the maximum time.” is removed"
    assert summary(rule, more) == "“The suspension is added to the maximum time.” is added"


def test_a_version_that_repeats_the_current_rule_is_not_a_change():
    # Other line breaks, quotes, hyphens and punctuation are the same rule.
    current, future = mark_changes(
        [
            article("B2.5.2 The driver's Pit Lane, exit is opened"),
            article("The driver\N{RIGHT SINGLE QUOTATION MARK}s Pit Lane\nexit is opened.", 2027),
        ]
    )
    assert current.changes == [] and current.applies_until is None
    assert future.same_as == "sporting:B2.5.2"


def test_a_one_year_exception_is_restored_the_year_after():
    current, y2027, y2028 = mark_changes(
        [
            article("The distance is 305km."),
            article("The distance is 290km.", 2027),
            article("The distance is 305km.", 2028),
        ]
    )
    assert [(c.year, c.until, c.kind, c.entry_id) for c in current.changes] == [
        (2027, 2027, "amended", "sporting:B2.5.2@2027"),
        (2028, None, "restored", "sporting:B2.5.2"),
    ]
    assert (current.applies_until, y2027.applies_until, y2028.applies_until) == (2026, 2027, None)
    assert y2028.same_as == "sporting:B2.5.2" and y2027.same_as is None
    assert current.changes == y2027.changes == y2028.changes  # every version tells the whole story


def test_new_article():
    [chunk] = mark_changes([article("A cut-off time is set.", 2027)])
    assert [(c.year, c.kind) for c in chunk.changes] == [(2027, "new")]


def test_split_articles_are_compared_whole():
    chunks = [
        article("The first half of the rule", part=1),
        article("and the second half.", part=2),
        article("The first half of the rule and the second half.", 2027),
    ]
    *parts, future = mark_changes(chunks)
    assert future.same_as == "sporting:B2.5.2"
    assert all(p.changes == [] for p in parts)


def test_rewritten_article_is_not_described_word_by_word():
    assert summary("Alpha beta gamma delta epsilon.", "One two three four five six.") == "rewritten"


def test_articles_without_future_versions_are_untouched():
    [chunk] = mark_changes([article("A rule.")])
    assert (chunk.changes, chunk.applies_until, chunk.same_as) == ([], None, None)
