"""Reading a page the way it is drawn: struck-out text, page furniture and tagged tables. The PDFs
are made here, so each test shows exactly what is on the page."""

import io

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


def pdf(*pages: list[str], table: list[list[tuple[str, int, int]]] | None = None) -> PdfReader:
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

    if table:
        rows = [
            element(
                "TR",
                [element(tag, [NumberObject(m)] if m >= 0 else [], p) for tag, p, m in row],
            )
            for row in table
        ]
        root = element("Document", [element("Table", rows)])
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
