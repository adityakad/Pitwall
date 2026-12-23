"""PDF -> page text, plus document identity from the cover page."""

import re
from pathlib import Path

from pypdf import PdfReader

from pitwall.ingest.layout import rules_and_struck
from pitwall.ingest.models import DocumentInfo, Page

_SECTION_RE = re.compile(r"(\d{4} (?:FIA )?F(?:ormula )?1 Regulations - Section ([A-F]) \[(\w+)\])")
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
    # The cover can name the season before ("unchanged from 2026 ..."): the latest is its own.
    section = max(_SECTION_RE.finditer(cover), key=lambda m: m.group(1)[:4], default=None)
    if not section:
        raise ValueError(f"{filename}: cover page does not look like an FIA F1 regulations section")
    issue = _ISSUE_RE.search(cover)
    date = _DATE_RE.search(cover)
    # Normalise "2026 Formula 1 Regulations" / "2026 F1 Regulations" spellings.
    title = re.sub(r"Formula 1", "F1", section.group(1))
    return DocumentInfo(
        key=section.group(3).lower(),
        section=section.group(2),
        title=title,
        issue=issue.group(1) if issue else "unknown",
        date=date.group(1) if date else None,
        filename=filename,
    )
