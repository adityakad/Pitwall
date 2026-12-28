"""Links to an answer that carry the answer themselves: nothing is stored anywhere.

A link holds the question, the answer and its quotes, compressed, and a signature. Without the
signature anyone could write "PitWall says ..." on this site by editing a link, so a link that
PitWall did not make is refused, before anything in it is read.
"""

import hashlib
import hmac
import json
import zlib
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from pitwall.answer.models import AskResponse, Citation
from pitwall.answer.verify import quote_in_text, table_row
from pitwall.ingest.models import Chunk, DeletedRule

MAX_TOKEN_CHARS = 8000
_SIGNATURE_BYTES = 16


class SharedAnswer(BaseModel):
    question: str
    answer: str
    refused: bool
    refusal_reason: str | None = None
    deleted: DeletedRule | None = None
    citations: list[Citation] = Field(default_factory=list)
    answered_on: date
    outdated: bool = Field(
        default=False,
        description="A quote is no longer in the regulations as published now, or was the rule "
        "when the answer was given and isn't any more.",
    )
    trace_id: str | None = Field(default=None, exclude=True)  # ours, to file a rating under


def _encode(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


def _decode(text: str) -> bytes:
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(secret: str, body: str) -> str:
    digest = hmac.new(secret.encode(), b"pitwall-answer:" + body.encode(), hashlib.sha256)
    return _encode(digest.digest()[:_SIGNATURE_BYTES])


def make_token(response: AskResponse, secret: str, today: date | None = None) -> str | None:
    """The part of a link that carries the answer; None if it would be too long for one."""
    content = {
        "q": response.standalone_question or response.question,
        "a": response.answer,
        "d": (today or datetime.now(UTC).date()).isoformat(),
        "c": [[c.chunk_id, c.page, c.quote] for c in response.citations],
    }
    if response.refused:
        content["r"] = response.refusal_reason
    if response.deleted:
        content["x"] = response.deleted.model_dump()
    if response.trace_id:
        content["t"] = _encode(bytes.fromhex(response.trace_id))
    packed = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()
    body = _encode(zlib.compress(packed, level=9, wbits=-15))
    token = f"{body}.{_sign(secret, body)}"
    return token if len(token) <= MAX_TOKEN_CHARS else None


def read_token(
    token: str, secret: str, find_parts: Callable[[str], list[Chunk]]
) -> SharedAnswer | None:
    """The answer in a link, or None if PitWall didn't sign it. Titles, pages and seasons come
    from the regulations as they are now, and each quote is checked against them again."""
    body, _, signature = token.partition(".")
    if len(token) > MAX_TOKEN_CHARS or not token.isascii():
        return None
    if not hmac.compare_digest(signature, _sign(secret, body)):
        return None
    content = json.loads(zlib.decompress(_decode(body), wbits=-15))
    citations, outdated = [], False
    for chunk_id, page, quote in content["c"]:
        # the whole article: how it is split into chunks can change under a link
        parts = find_parts(chunk_id.split("#", 1)[0])
        chunk, row = next(
            (
                (part, row)
                for part in parts
                if (row := table_row(quote, part.text)) or quote_in_text(quote, part.text)
            ),
            (None, None),
        )
        if chunk is None:
            outdated = True
            chunk = parts[0] if parts else None
        elif chunk.past and int(content["d"][:4]) <= chunk.applies_until:
            outdated = True
        citations.append(_citation(chunk_id, page, quote, chunk, row[0] if row else None))
    return SharedAnswer(
        question=content["q"],
        answer=content["a"],
        refused="r" in content,
        refusal_reason=content.get("r"),
        deleted=content.get("x"),
        citations=citations,
        answered_on=content["d"],
        outdated=outdated,
        trace_id=_decode(content["t"]).hex() if "t" in content else None,
    )


def _citation(
    chunk_id: str, page: int, quote: str, chunk: Chunk | None, heading: list[str] | None
) -> Citation:
    if chunk is None:  # the article is gone from the latest issue: show what the link says
        document, article = chunk_id.split("#")[0].split(":")[:2]
        return Citation(
            article_id=article.split("@")[0],
            chunk_id=chunk_id,
            document=document,
            document_title="",
            title=None,
            page=page,
            quote=quote,
        )
    return Citation(
        article_id=chunk.article_id,
        chunk_id=chunk_id,
        document=chunk.document,
        document_title=chunk.document_title,
        title=chunk.title,
        page=chunk.page_start,
        applies_from=chunk.applies_from,
        applies_until=chunk.applies_until,
        same_in=chunk.same_in,
        quote=quote,
        table_heading=heading,
    )
