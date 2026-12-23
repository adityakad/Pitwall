"""Defined terms and references found in an article's text."""

from fakes import make_chunk
from pitwall.annotations import Definitions, names, reference_ids, written_forms


def definition(term: str, text: str, document: str = "sporting", year: int | None = None):
    suffix = f"@{year}" if year else ""
    letter = "B" if document == "sporting" else "C"
    slug = term.lower().replace(" ", "-")
    chunk = make_chunk(
        f"Appendix {letter}1",
        text,
        term,
        chunk_id=f"{document}:Appendix {letter}1{suffix}:{slug}",
        applies_from=year,
    )
    return chunk.model_copy(update={"document": document})


def definitions(*chunks) -> Definitions:
    return Definitions({c.chunk_id: (c, c.text) for c in chunks})


PIT_LANE = definition("Pit Lane", "“Pit Lane” is defined as the controlled area.")
TTCS = definition(
    "Total Time Classified Session", "“Total Time Classified Session” (or “TTCS”) is any session."
)


def test_names_are_the_term_its_abbreviation_and_second_terms():
    assert names("“Mule Car” (or “MC”) is defined as a car") == ["Mule Car", "MC"]
    assert names("“Concave Curvature”, “Convex Curvature”: When") == [
        "Concave Curvature",
        "Convex Curvature",
    ]
    # quotes later in the definition are not names for it
    assert names("“PU component”: means any listed as “ICE”, or “EXH”") == ["PU component"]
    assert names("No name here") == []


def test_forms_include_plurals():
    assert written_forms("Pit Lane") == ["Pit Lane", "Pit Lanes"]
    assert written_forms("Grid Light Panel(s)") == ["Grid Light Panel", "Grid Light Panels"]
    assert written_forms("Ancillary") == ["Ancillary", "Ancillaries"]
    assert written_forms("Aerodynamic Surfaces") == ["Aerodynamic Surfaces"]


def test_terms_used_in_a_text_in_order_with_how_they_are_written():
    text = "For each TTCS the Pit\nLane exit opens. A Total Time Classified Session …"
    found = definitions(PIT_LANE, TTCS).used_in(text, "sporting", 2026)
    assert [(t.entry_id, t.forms) for t in found] == [
        (TTCS.chunk_id, ["TTCS", "Total Time Classified Session"]),
        (PIT_LANE.chunk_id, ["Pit Lane"]),
    ]
    assert found[1].text == PIT_LANE.text


def test_only_whole_capitalised_words_count():
    found = definitions(PIT_LANE, TTCS)
    for text in ("the pit lane", "Pit Lane-side", "XTTCS", "nothing"):
        assert found.used_in(text, "sporting", 2026) == []


def test_longest_term_wins():
    engine = definition("Engine", "“Engine” (“ICE”): x", "technical")
    plenum = definition("Engine Plenum", "“Engine Plenum”: y", "technical")
    [term] = definitions(engine, plenum).used_in("the Engine Plenum", "technical", 2026)
    assert term.entry_id == plenum.chunk_id


def test_definition_of_the_same_document_comes_first():
    ours = definition("Clutch", "“Clutch”: ours")
    theirs = definition("Clutch", "“Clutch”: theirs", "technical")
    found = definitions(ours, theirs)
    assert found.used_in("the Clutch", "sporting", 2026)[0].text == ours.text
    assert found.used_in("the Clutch", "technical", 2026)[0].text == theirs.text


def test_definition_in_force_that_year():
    now = definition("Current Car", "“Current Car” is a car.")
    later = definition("Current Car", "“Current Car” is an F1 car.", year=2027)
    found = definitions(now, later)
    assert found.used_in("a Current Car", "sporting", 2026)[0].text == now.text
    assert found.used_in("a Current Car", "sporting", 2028)[0].text == later.text


def test_a_definition_does_not_explain_itself():
    assert definitions(PIT_LANE).used_in(PIT_LANE.text, "sporting", 2026, PIT_LANE.chunk_id) == []


def test_ordinary_words_are_not_terms_of_the_other_document():
    chemistry = definition(
        "Advanced Sustainable Component", "“Advanced Sustainable Component” (“AS”): x", "technical"
    )
    found = definitions(chemistry)
    assert found.used_in("START TIME (AS AGREED)", "sporting", 2026) == []
    assert found.used_in("all AS products", "technical", 2026) != []


def test_section_a_defines_terms_for_every_section():
    everywhere = definition("Competition", "“Competition” means an event.", "general")
    technical = definition("Competition", "“Competition”: the FIA's own", "technical")
    found = definitions(technical, everywhere)
    for document in ("sporting", "operational", "financial"):
        assert found.used_in("a Competition", document, 2026)[0].text == everywhere.text
    assert found.used_in("a Competition", "technical", 2026)[0].text == technical.text


def test_a_word_section_a_defines_is_an_ordinary_one_elsewhere():
    control = definition("Control", "“Control” means the power to conduct.", "general")
    found = definitions(control)
    assert found.used_in("they cross the Control Line", "sporting", 2026) == []
    assert found.used_in("under common Control", "general", 2026) != []


def test_the_financial_sections_define_business_words_for_themselves():
    testing = definition("Testing", "“Testing” means all testing.", "financial")
    turbo = definition("Turbo Charger", "“Turbo Charger” (“TC”): a compressor.", "technical")
    found = definitions(testing, turbo)
    assert found.used_in("Wind Tunnel Testing", "operational", 2026) == []
    assert found.used_in("Testing", "pu-financial", 2026) != []
    assert found.used_in("the TC", "pu-financial", 2026) != []  # they pay for the turbo
    assert found.used_in("TCR/TC, where TC is a cost", "financial", 2026) == []


def test_references():
    text = "see Article B5.14.2, B2.3.3b, Appendix\nC4 and Articles B9.5: XB1.2 or 5.1.2. B5.14.2."
    assert reference_ids(text) == ["B5.14.2", "B2.3.3", "Appendix C4", "B9.5"]
