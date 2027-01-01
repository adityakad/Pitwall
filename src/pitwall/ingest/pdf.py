"""PDF -> page text, plus document identity from the cover page."""

import re
from pathlib import Path

from pypdf import PdfReader

from pitwall.ingest.layout import rules_and_struck
from pitwall.ingest.models import DocumentInfo, Page
from pitwall.ingest.sections import SECTIONS

_SECTION_RE = re.compile(
    "(\\d{4}) (?:FIA )?F(?:ormula )?1 Regulations [-\N{EN DASH}] Section ([A-F]) \\["
)
# The first issues of 2024 and 2025 only have their running head: "SECTION B : SPORTING"
_HEAD_RE = re.compile(r"\s*SECTION ([A-F]) ?:")
_FILE_SEASON_RE = re.compile(r"^fia_(\d{4})_f1_regulations")
_ISSUE_RE = re.compile(r"Version:\s*(Issue \d+)")
_DATE_RE = re.compile(r"Date:\s*(\d{2}/\d{2}/\d{4})")


def read_pages(path: Path) -> list[Page]:
    return [
        Page(number=i + 1, text=text, struck=struck)
        for i, (text, struck) in enumerate(rules_and_struck(PdfReader(path)))
    ]


def detect_document(pages: list[Page], filename: str) -> DocumentInfo:
    """Read section, issue and date from the first page."""
    cover = pages[0].text if pages else ""
    # The cover names the issue it was compared with, which can be last season's ("unchanged from
    # 2026 ..."). The FIA's file name says which season it is for.
    named = max(_SECTION_RE.finditer(cover), key=lambda m: m.group(1), default=None)
    head, in_name = _HEAD_RE.match(cover), _FILE_SEASON_RE.match(filename)
    if not named and not (head and in_name):
        raise ValueError(f"{filename}: cover page does not look like an FIA F1 regulations section")
    issue = _ISSUE_RE.search(cover)
    date = _DATE_RE.search(cover)
    season = in_name.group(1) if in_name else named.group(1)
    letter = named.group(2) if named else head.group(1)
    return DocumentInfo(
        key=SECTIONS[letter].key,
        section=letter,
        title=f"{season} F1 Regulations - Section {letter} [{SECTIONS[letter].name}]",
        issue=issue.group(1) if issue else "unknown",
        date=date.group(1) if date else None,
        filename=filename,
    )
