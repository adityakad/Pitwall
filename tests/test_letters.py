"""Letters a PDF draws but doesn't name. The files are made here, with a font whose table leaves out
the shape for "ff", as many of the FIA's do."""

import io

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from pitwall.ingest.layout import page_texts
from pitwall.ingest.letters import joined_letters, mark_nameless, spell

WIDTHS = {c: 500 for c in "acdehmnoprsuvwy A"} | {"f": 301, "i": 239, "l": 239, "t": 338, "r": 340}


def pdf(*lines: str, shapes: dict[str, float]) -> PdfReader:
    """`shapes`: a code (as its bare letter) that the font draws, but has no name for."""
    letters = WIDTHS | shapes
    codes = range(32, 123)
    names = "\n".join(
        f"<{c:02x}> <{c:04x}>" for c in codes if chr(c) in WIDTHS and chr(c) not in shapes
    )
    table = DecodedStreamObject()
    table.set_data(f"1 beginbfchar\n{names}\nendbfchar\n".encode())
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/TrueType"),
            NameObject("/BaseFont"): NameObject("/AAAAAE+Aptos"),
            NameObject("/FirstChar"): NumberObject(codes.start),
            NameObject("/LastChar"): NumberObject(codes.stop - 1),
            NameObject("/Widths"): ArrayObject(NumberObject(letters.get(chr(c), 0)) for c in codes),
            NameObject("/ToUnicode"): writer._add_object(table),
        }
    )
    page = writer.add_blank_page(600, 800)
    stream = DecodedStreamObject()
    drawn = [f"BT /F1 10 Tf 1 0 0 1 50 {700 - 20 * n} Tm ({x}) Tj ET" for n, x in enumerate(lines)]
    stream.set_data("\n".join(drawn).encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    out = io.BytesIO()
    writer.write(out)
    return PdfReader(out)


def test_a_shape_without_a_letter_is_named_by_its_width():
    reader = pdf("This does not agect the digerent ogicials", shapes={"g": 603})
    [text] = page_texts(reader)
    assert text.endswith("not affect the different officials")


def test_the_code_can_be_that_of_any_letter():
    """Each file numbers its shapes anew: "ff" is "b" in one and "a" in the next."""
    assert page_texts(pdf("ebect", shapes={"b": 603})) == ["effect"]
    assert page_texts(pdf("e`ect", shapes={"`": 603})) == ["effect"]


def test_the_words_of_the_document_decide_between_letters_of_a_similar_width():
    """In one font "ft" is drawn narrower than its letters, and "ff" would fit it better."""
    assert joined_letters(616, {"f": 305, "t": 335}) == ["ff", "ft"]
    reader = pdf("The car leaves after the others", "Shortly agter it", shapes={"g": 610})
    assert "Shortly affter" in page_texts(reader)[0]  # neither is a word it knows
    reader = pdf("The car leaves after the others", "Shortly ager it", shapes={"g": 610})
    assert "Shortly after it" in page_texts(reader)[0]


def test_shapes_with_one_possibility_help_the_others():
    shapes = {"\ue100": ["ff", "ft"], "\ue101": ["ti"]}
    letters = spell(["Practice \ue101mes", "o\ue100en prac\ue101ce", "not often"], shapes)
    assert letters == {0xE100: "ft", 0xE101: "ti"}


def test_a_shape_as_wide_as_nothing_known_is_left_alone():
    reader = pdf("a g b", shapes={"g": 1200})
    assert mark_nameless(reader) == {}
    assert spell(["any text"], {}) == {}


def test_a_document_that_names_all_its_letters_is_not_touched():
    reader = pdf("affect", shapes={})
    before = reader.pages[0]["/Resources"]["/Font"]["/F1"]["/ToUnicode"].get_data()
    assert mark_nameless(reader) == {}
    assert reader.pages[0]["/Resources"]["/Font"]["/F1"]["/ToUnicode"].get_data() == before
    assert page_texts(reader) == ["affect"]
