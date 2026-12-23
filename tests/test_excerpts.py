"""Short before-and-after passages for the list of changes."""

from fakes import make_chunk
from pitwall.excerpts import EXCERPTS, LONGEST, excerpts, plain
from pitwall.ingest.changes import mark_edits


def show(old: str, new: str) -> tuple[list[str], int]:
    before, after = make_chunk("B1.1.1", old), make_chunk("B1.1.1", new)
    found, more = excerpts(new, mark_edits(before, old, after, new))
    marks = {"added": "[+{}]", "removed": "[-{}]", None: "{}"}
    return ["".join(marks[w.change].format(w.text) for w in e) for e in found], more


def test_an_edit_keeps_the_words_around_it():
    filler = "word " * 40
    [passage], more = show(
        f"{filler}a distance of 305km, with two exceptions. {filler}",
        f"{filler}a distance of 290km, with two exceptions. {filler}",
    )
    assert "a distance of [-305km][+290km], with two exceptions." in passage
    assert passage.startswith("… word") and passage.endswith("word …")
    assert len(passage) < 200
    assert more == 0


def test_edits_close_together_share_a_passage():
    passages, _ = show(
        "One: Five exceptions for each team b. Two: Four exceptions",
        "One: Four exceptions for each team b. Two: Three exceptions",
    )
    assert passages == [
        "One: [-Five][+Four] exceptions for each team b. Two: [-Four][+Three] exceptions"
    ]


def test_removed_and_added_words_read_as_text():
    assert show("Fitted by hand with a clutch today.", "Fitted by hand today.")[0] == [
        "Fitted by hand [-with a clutch ]today."
    ]
    assert show("It must be round.", "It must be round. It must be red.")[0] == [
        "It must be round. [+It must be red.]"
    ]


def test_long_changes_are_cut_and_the_rest_counted():
    filler = " same" * 40
    old = "".join(f"value {n} old{n}{filler} " for n in range(5))
    passages, more = show(old, old.replace("old", "new"))
    assert (len(passages), more) == (EXCERPTS, 5 - EXCERPTS)
    [passage], _ = show("Start. End.", f"Start. {'much more text ' * 60}End.")
    assert len(passage) < LONGEST + 40 and "…" in passage


def test_tables_read_as_text():
    assert plain("| Tyre | Sets |\n|---|---|\n| Hard | 2 |").strip() == "Tyre Sets Hard 2"
