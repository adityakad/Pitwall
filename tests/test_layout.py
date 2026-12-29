"""Reading a page the way it is drawn: struck-out text, page furniture and tagged tables. The PDFs
are made here, so each test shows exactly what is on the page."""

import io
from itertools import pairwise

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from pitwall.ingest.layout import page_texts, rules_and_struck


def text(words: str, x: float = 50, y: float = 700, mcid: int | None = None) -> str:
    drawn = f"BT /F1 10 Tf 1 0 0 1 {x} {y} Tm ({words}) Tj ET"
    return drawn if mcid is None else f"/P <</MCID {mcid}>> BDC {drawn} EMC"


def line(x: float, y: float, width: float, height: float = 0.6) -> str:
    return f"{x} {y} {width} {height} re f"


Rows = list[list[tuple[str, int, int]]]


def pdf(*pages: list[str], table: Rows | None = None, second: Rows | None = None) -> PdfReader:
    """`table`: rows of (tag, page index, marked-content id); id -1 is an empty cell."""
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    refs = []
    for operations in pages:
        page = writer.add_blank_page(600, 800)
        stream = DecodedStreamObject()
        stream.set_data("\n".join(operations).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        refs.append(page.indirect_reference)

    def element(tag: str, kids: list, page: int | None = None):
        out = DictionaryObject({NameObject("/S"): NameObject(f"/{tag}")})
        out[NameObject("/K")] = ArrayObject(kids)
        if page is not None:
            out[NameObject("/Pg")] = refs[page]
        return writer._add_object(out)

    def row_of(cells):
        return element(
            "TR", [element(tag, [NumberObject(m)] if m >= 0 else [], p) for tag, p, m in cells]
        )

    if table:
        tables = [element("Table", [row_of(r) for r in rows]) for rows in (table, second) if rows]
        root = element("Document", tables)
        writer._root_object[NameObject("/StructTreeRoot")] = writer._add_object(
            DictionaryObject({NameObject("/K"): root})
        )
    buffer = io.BytesIO()
    writer.write(buffer)
    return PdfReader(buffer)


# --- struck-out text and furniture --------------------------------------------------


def test_struck_out_text_is_dropped():
    reader = pdf(
        [text("The limit is"), text("four", x=120), line(119, 703, 22), text("two", x=150)]
    )
    [page] = page_texts(reader)
    assert "limit" in page and "two" in page and "four" not in page
    assert rules_and_struck(reader) == [(page, "four")]  # kept apart, to say what was deleted


def test_underlines_and_table_borders_are_not_strikes():
    reader = pdf(
        [
            text("underlined", y=700),
            line(50, 698.5, 60),  # below the baseline
            text("boxed", y=600),
            line(50, 612, 60),  # above the letters
            text("shaded", y=500),
            line(50, 498, 60, height=12),  # a filled background, not a line
        ]
    )
    assert page_texts(reader)[0].split() == ["underlined", "boxed", "shaded"]


def test_only_the_words_under_the_line_are_struck():
    """The 2027 files draw a deleted word and its replacement in one go: "sixty" goes, the rest
    of the sentence stays. Characters are 5 wide here."""
    rule = "At most sixty fifty people"
    reader = pdf([text(rule), line(50 + 5 * len("At most "), 703, 5 * len("sixty"))])
    [(rules, struck)] = rules_and_struck(reader)
    assert " ".join(rules.split()) == "At most fifty people"
    assert struck.strip() == "sixty"


def test_two_deleted_words_in_one_piece_of_text():
    rule = "one two three four"
    bars = [line(50, 703, 15), line(50 + 5 * len("one two "), 703, 25)]
    [(rules, struck)] = rules_and_struck(pdf([text(rule), *bars]))
    assert rules.split() == ["two", "four"]
    assert struck.split() == ["one", "three"]


def test_a_line_drawn_twice_or_in_pieces_still_deletes():
    """Word processors draw one line per word, or a double line."""
    pieces = [line(50, 702.4, 25), line(50, 704.2, 25), line(75, 703, 35)]
    [(rules, struck)] = rules_and_struck(pdf([text("sixty people"), *pieces]))
    assert (rules, struck.strip()) == ("", "sixty people")


def test_several_pieces_of_text_in_one_block():
    """One text object holds the whole line, each piece placed after the one before."""
    drawn = "BT /F1 10 Tf 1 0 0 1 50 700 Tm (Keep this. ) Tj (Drop this.) Tj ( And this.) Tj ET"
    at = 50 + 5 * len("Keep this. ")
    [(rules, struck)] = rules_and_struck(pdf([drawn, line(at, 703, 5 * len("Drop this."))]))
    assert " ".join(rules.split()) == "Keep this. And this."
    assert struck.strip() == "Drop this."


def test_text_and_lines_on_a_scaled_page():
    """`cm` moves and scales what follows, for the text as for the line through it."""
    page = ["q 0.5 0 0 0.5 100 50 cm", text("Old rule."), line(50, 703, 45, 1.2), "Q", text("New.")]
    [(rules, struck)] = rules_and_struck(pdf(page))
    assert (rules.strip(), struck.strip()) == ("New.", "Old rule.")


def test_letters_drawn_as_one_shape_are_two_letters():
    from pitwall.ingest.layout import _SHAPES

    assert "ﬁve oﬃcial ﬂags \uf0fc".translate(_SHAPES) == "five official flags ✓"


def test_two_byte_characters_have_their_own_widths():
    """The 2027 files use fonts with two bytes a character. `/W` lists the widths."""
    from pypdf.generic import FloatObject

    from pitwall.ingest.layout import _Fonts, _TextState

    numbers = [NumberObject(n) for n in (3, 600, 700)]
    widths = ArrayObject([numbers[0], ArrayObject(numbers[1:])])
    widths += [NumberObject(n) for n in (10, 12, 250)]
    inner = DictionaryObject({NameObject("/W"): widths, NameObject("/DW"): NumberObject(1000)})
    font = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/DescendantFonts"): ArrayObject([inner]),
        }
    )
    page = DictionaryObject(
        {
            NameObject("/Resources"): DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
        }
    )
    state = _TextState(font="/F1", size=FloatObject(10))
    code = b"\x00\x03\x00\x04\x00\x0b\x00\x63"
    steps = [round(step, 3) for _, step in _Fonts(page).characters(code, state)]
    assert steps == [6.0, 7.0, 2.5, 10.0]


def test_headers_and_footers_tagged_as_artifacts_are_dropped():
    header = f"/Artifact BMC {text('Issue 09', y=780)} EMC"
    reader = pdf([header, text("A rule.")])
    assert page_texts(reader) == ["A rule."]


# --- tables -----------------------------------------------------------------------

HEAD = [("TH", 0, 0), ("TH", 0, 1), ("TH", 0, 2)]
CELLS = [
    text("Tyre", 50, 700, 0),
    text("Normal", 150, 700, 1),
    text("Sprint", 250, 700, 2),
    text("Hard", 50, 680, 3),
    text("2", 150, 680, 4),
    text("Soft", 50, 660, 5),
    text("8", 150, 660, 6),
    text("6", 250, 660, 7),
]
ROWS = [
    [("TD", 0, 3), ("TD", 0, 4), ("TD", 0, -1)],
    [("TD", 0, 5), ("TD", 0, 6), ("TD", 0, 7)],
]


def test_table_rows_keep_their_columns_even_with_empty_cells():
    reader = pdf(
        [text("Before.", y=720, mcid=8), *CELLS, text("After.", y=640, mcid=9)],
        table=[HEAD, *ROWS],
    )
    assert page_texts(reader)[0].split("\n") == [
        "Before.",
        "| Tyre | Normal | Sprint |",
        "|---|---|---|",
        "| Hard | 2 |  |",
        "| Soft | 8 | 6 |",
        "After.",
    ]


def test_table_that_runs_on_repeats_its_headings_on_the_next_page():
    reader = pdf(
        CELLS,
        [text("Medium", 50, 700, 0), text("3", 150, 700, 1), text("4", 250, 700, 2)],
        table=[HEAD, *ROWS, [("TD", 1, 0), ("TD", 1, 1), ("TD", 1, 2)]],
    )
    assert page_texts(reader)[1].split("\n") == [
        "| Tyre | Normal | Sprint |",
        "|---|---|---|",
        "| Medium | 3 | 4 |",
    ]


def test_row_cut_by_a_page_break_is_put_back_together():
    reader = pdf(
        CELLS,
        [text("or seven", 250, 700, 0)],
        table=[HEAD, *ROWS, [("TD", 1, -1), ("TD", 1, -1), ("TD", 1, 0)]],
    )
    first, second = page_texts(reader)
    assert first.split("\n")[-1] == "| Soft | 8 | 6 or seven |"
    assert "seven" not in second


def test_layout_tables_without_headings_stay_ordinary_text():
    rows = [[("TD", 0, 3), ("TD", 0, 4)], [("TD", 0, 5), ("TD", 0, 6)], [("TD", 0, 7)]]
    assert "|" not in page_texts(pdf(CELLS[3:], table=rows))[0]


def test_struck_out_cells_are_empty():
    struck = [*CELLS, line(149, 663, 8)]
    reader = pdf(struck, table=[HEAD, *ROWS])
    assert page_texts(reader)[0].split("\n")[-1] == "| Soft |  | 6 |"


def test_a_bar_in_the_margin_is_not_a_column():
    """The FIA marks edited rows with a bar in the margin. Some files tag it as the first cell."""
    bar = "/P <</MCID 9>> BDC EMC"
    marked = [("TD", 0, 9), *ROWS[1]]
    reader = pdf([*CELLS, bar], table=[HEAD, ROWS[0], marked])
    assert page_texts(reader)[0].split("\n")[-1] == "| Soft | 8 | 6 |"


def test_the_rest_of_a_table_on_the_next_page_keeps_its_column_names():
    """Tagged as a table of its own, without headings, its numbers would have no names."""
    rest = [("Medium", 50, 0), ("3", 150, 1), ("4", 250, 2)]
    rest += [("Wet", 50, 3), ("2", 150, 4), ("5", 250, 5)]
    page = [text(words, x, 700 - 20 * (n // 3), n) for n, (words, x, _) in enumerate(rest)]
    more = [[("TD", 1, m) for m in row] for row in ((0, 1, 2), (3, 4, 5))]
    reader = pdf(CELLS, page, table=[HEAD, *ROWS], second=more)
    assert page_texts(reader)[1].split("\n") == [
        "| Tyre | Normal | Sprint |",
        "|---|---|---|",
        "| Medium | 3 | 4 |",
        "| Wet | 2 | 5 |",
    ]


def test_a_table_of_another_width_does_not_run_on():
    page = [text("Kerb", 50, 700, 0), text("90 mm", 150, 700, 1)]
    more = [[("TD", 1, 0), ("TD", 1, 1)]]
    reader = pdf(CELLS, page, table=[HEAD, *ROWS], second=more)
    assert "|" not in page_texts(reader)[1]


# --- merged cells and tables without headings, placed by their borders ----------------


def grid(columns: list[float], rows: list[float], but: tuple[float, float] = (0, 0)) -> list[str]:
    """The borders of a table, drawn as thin filled boxes. `but`: a vertical border (its x) that
    the row with this top doesn't have, so that two of its cells are one."""
    out = [line(columns[0], y, columns[-1] - columns[0], 1) for y in rows]
    for x in columns:
        for top, bottom in pairwise(rows):
            if (x, top) != but:
                out.append(line(x, bottom, 1, top - bottom))
    return out


def test_a_line_drawn_as_a_polygon_deletes_too():
    """One file draws its lines corner by corner: "within 4 hours of midnight" lost "midnight"."""
    bar = "119 703 m 141 703 l 141 703.6 l 119 703.6 l h f"
    [(rules, struck)] = rules_and_struck(pdf([text("The limit is"), text("four", x=120), bar]))
    assert "limit" in rules and struck.strip() == "four"


def test_a_merged_cell_counts_for_every_column_it_covers():
    """Tagged once, it would move the values after it to the left: below the wrong year."""
    words = ["Year", "2026", "2027", "2028", "Hours", "none", "860"]
    places = [(50, 700), (150, 700), (250, 700), (350, 700), (50, 680), (150, 680), (350, 680)]
    page = [text(w, x, y, n) for n, (w, (x, y)) in enumerate(zip(words, places, strict=True))]
    page += [text("Runs", 50, 660, 7), *(text(str(n), 50 + 100 * n, 660, 7 + n) for n in (1, 2, 3))]
    page += grid([45, 145, 245, 345, 445], [715, 695, 675, 655], but=(245, 695))
    rows = [[("TH", 0, n) for n in range(4)], [("TD", 0, n) for n in (4, 5, 6)]]
    rows += [[("TD", 0, n) for n in (7, 8, 9, 10)]]
    assert page_texts(pdf(page, table=rows))[0].split("\n") == [
        "| Year | 2026 | 2027 | 2028 |",
        "|---|---|---|---|",
        "| Hours | none | none | 860 |",
        "| Runs | 1 | 2 | 3 |",
    ]


def test_one_row_of_names_over_one_row_of_numbers_is_a_table():
    """The cost cap in other currencies is tagged without headings: "GBP EUR 170,000 200,000"."""
    page = [text("GBP", 50, 700, 0), text("EUR", 150, 700, 1), text("CHF", 250, 700, 2)]
    page += [
        text("170,000", 50, 680, 3),
        text("200,000", 150, 680, 4),
        text("190,000", 250, 680, 5),
    ]
    rows = [[("TD", 0, n) for n in (0, 1, 2)], [("TD", 0, n) for n in (3, 4, 5)]]
    assert page_texts(pdf(page, table=rows))[0].split("\n") == [
        "| GBP | EUR | CHF |",
        "|---|---|---|",
        "| 170,000 | 200,000 | 190,000 |",
    ]
    words = [text(w, 50 + 100 * (n % 3), 700 - 20 * (n // 3), n) for n, w in enumerate("abcdef")]
    assert "|" not in page_texts(pdf(words, table=rows))[0]  # words over words can be anything


def test_a_table_without_tags_is_read_from_its_borders():
    """One of the twelve files has no tags at all."""
    cells = [["Tyre", "Normal", "Sprint"], ["Hard", "2", "1"], ["Soft", "8", "6"]]
    page = [text("Before.", y=740)]
    for r, row in enumerate(cells):
        page += [text(word, 50 + 100 * c, 700 - 20 * r) for c, word in enumerate(row)]
    page += [*grid([45, 145, 245, 345], [715, 695, 675, 655]), text("After.", y=600)]
    assert page_texts(pdf(page))[0].split("\n") == [
        "Before.",
        "| Tyre | Normal | Sprint |",
        "|---|---|---|",
        "| Hard | 2 | 1 |",
        "| Soft | 8 | 6 |",
        "After.",
    ]


def test_headers_and_footers_of_a_file_without_tags_are_dropped():
    """They stand at the same place on most pages. The page number changes, but is up there too."""
    pages = [
        [text("Section F", y=780), text(f"{n}", x=500, y=785), text(f"Rule {n}.", y=700 - n)]
        for n in range(1, 6)
    ]
    assert [t.strip() for t in page_texts(pdf(*pages))] == [f"Rule {n}." for n in range(1, 6)]


def test_a_word_broken_in_a_narrow_cell_is_put_back_together():
    """Without a hyphen, and only where the document knows the whole word."""
    page = [text("The Championship has a cost cap.", y=760, mcid=8)]
    drawn = "BT /F1 10 Tf 12 TL 1 0 0 1 50 700 Tm ({}) Tj T* ({}) Tj ET"
    page.append(f"/P <</MCID 0>> BDC {drawn.format('Champions', 'hip')} EMC")
    page.append(
        f"/P <</MCID 1>> BDC {drawn.replace('50 700', '150 700').format('cost', 'cap')} EMC"
    )
    page += [text(str(n), 50 + 100 * (n % 2), 660 - 20 * (n // 2), 2 + n) for n in range(4)]
    rows = [
        [("TH", 0, 0), ("TH", 0, 1)],
        [("TD", 0, 2), ("TD", 0, 3)],
        [("TD", 0, 4), ("TD", 0, 5)],
    ]
    assert "| Championship | cost cap |" in page_texts(pdf(page, table=rows))[0]


def test_a_letter_taken_out_of_a_word_leaves_no_gap():
    """ "investigate" became "investigating" by one letter crossed out and three put in."""
    said = text("Before investigating, and when investigating.", y=740)
    page = [said, text("The FIA is investigat"), text("e", x=50 + 5 * 21), text("ing it.", x=165)]
    [(rules, struck)] = rules_and_struck(pdf([*page, line(50 + 5 * 21, 703, 5)]))
    assert "is investigating it." in rules and struck.strip() == "e"
