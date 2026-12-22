"""The items of a long list, for searching them one by one.

Art. B8.2.2 limits seven parts of the power unit in one article. As a whole it is about none of
them in particular, so "how many MGU-Ks?" doesn't find it. Each item is therefore also embedded
on its own, with the article's opening words, and a match on an item counts for its article.
"""

import re

from pitwall.ingest.chunker import is_table_row, is_table_rule, table_heading
from pitwall.ingest.models import Chunk

MIN_ITEMS = 3
MAX_LEAD, MAX_ITEM = 400, 900  # characters; the embedding model reads about 2,000

_LETTERED = re.compile(r"^([a-z])\.\s")


def list_items(chunk: Chunk) -> list[str]:
    """One text per lettered item or table row, or nothing if the chunk isn't a list."""
    lines = chunk.text.split("\n")
    lead: list[str] = []
    items: list[list[str]] = []
    open_item: list[str] | None = None
    expected = "a"
    for i, line in enumerate(lines):
        if is_table_rule(line):
            continue
        if is_table_row(line):
            if heading := table_heading(lines[:i]):
                items.append([heading[0], line])
            continue
        letter = _LETTERED.match(line)
        # A later part of a split article can start in the middle of the alphabet.
        if letter and (letter[1] == expected or (open_item is None and chunk.part > 1)):
            open_item = [line]
            items.append(open_item)
            expected = chr(ord(letter[1]) + 1)
        elif open_item is not None:
            open_item.append(line)
        else:
            lead.append(line)
    if len(items) < MIN_ITEMS:
        return []
    title = f"{chunk.article_id} {chunk.title}" if chunk.title else chunk.article_id
    opening = " ".join(lead)[:MAX_LEAD]
    return [f"{title}\n{opening}\n{'\n'.join(item)[:MAX_ITEM]}" for item in items]
