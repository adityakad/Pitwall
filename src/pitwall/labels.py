"""An answer that is kept when only the number of the issue has changed.

The model is told where every passage is printed: "2026 F1 Regulations, Issue 09, page 12". When the
FIA publishes a new issue, that is another one for every rule in it, also for the many that say
what they said. A stored answer is kept if the model would be sent the same as before but for
those labels (`pitwall.prepared`). Without this, a new issue would throw away most of the answers
the site has ready, and the free quota couldn't bring them back in a day.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from pitwall.answer.models import Citation
from pitwall.answer.verify import where_quoted
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id
from pitwall.retrieval.base import RetrievedChunk, load_chunks


class Label(BaseModel):
    issue: str
    page: int


def labels_of(chunks: Iterable[Chunk]) -> dict[str, Label]:
    """By chunk id."""
    return {c.chunk_id: Label(issue=c.issue, page=c.page_start) for c in chunks}


def save_labels(path: Path, labels: Mapping[str, Label]) -> None:
    path.write_text(json.dumps({cid: label.model_dump() for cid, label in labels.items()}))


def by_entry(chunks: Path) -> dict[str, list[Chunk]]:
    out: dict[str, list[Chunk]] = {}
    for chunk in load_chunks(chunks):
        out.setdefault(entry_id(chunk), []).append(chunk)
    return out


@dataclass(frozen=True)
class Relabelling:
    """The labels before the last update (`pitwall.update`), and the texts now."""

    before: Mapping[str, Label] = field(default_factory=dict)
    texts: Mapping[str, list[Chunk]] = field(default_factory=dict)  # by entry id

    @classmethod
    def load(cls, before: Path, chunks: Path) -> "Relabelling":
        """`before`: missing if there was no update here."""
        old = json.loads(before.read_text()) if before.exists() else {}
        return cls({k: Label.model_validate(x) for k, x in old.items()}, by_entry(chunks))

    def as_before(self, passages: Sequence[RetrievedChunk]) -> list[RetrievedChunk]:
        """The same texts, labelled as they were."""
        out = []
        for hit in passages:
            if label := self.before.get(hit.chunk.chunk_id):
                old = {"issue": label.issue, "page_start": label.page}
                hit = hit.model_copy(update={"chunk": hit.chunk.model_copy(update=old)})
            out.append(hit)
        return out

    def on_its_page(self, citation: Citation) -> Citation:
        """The same quote, with the page it is printed on now. Of a long article that is the page
        of its own part, not the one the article starts on."""
        parts = self.texts.get(citation.entry_id, [])
        parts = [p for p in parts if p.applies_from == citation.applies_from]
        found = where_quoted(citation.quote, parts)
        return citation.model_copy(update={"page": found[0].page_start}) if found else citation


SAME = Relabelling()  # no update
