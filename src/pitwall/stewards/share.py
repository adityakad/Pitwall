"""Links to a verdict that carry the verdict, signed: see `pitwall.share`.

The general lists of penalties and the note on who decides aren't in the link. They are the same
for every verdict of a season, so they are read from the regulations again when it is opened.
"""

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from pitwall.ingest.models import Chunk
from pitwall.share import pack_id, quote_now, seal, unpack_id, unseal
from pitwall.stewards.models import Penalty, Verdict
from pitwall.stewards.penalties import Powers, penalties_in
from pitwall.stewards.service import discretion, general_penalties

KIND = "verdict"


class SharedVerdict(BaseModel):
    verdict: Verdict
    judged_on: date
    outdated: bool = Field(
        default=False, description="A quote is no longer in the regulations as published now."
    )


def make_token(verdict: Verdict, secret: str, today: date | None = None) -> str | None:
    def quote(c) -> list:
        return [c.chunk_id, c.page, c.quote]

    content = {
        "i": verdict.incident,
        "s": verdict.season,
        "o": verdict.outcome,
        "r": verdict.reason,
        "w": verdict.when,
        "d": (today or datetime.now(UTC).date()).isoformat(),
        "c": [quote(c) for c in verdict.rules],
        "p": [[p.applies, *quote(p.citation)] for p in verdict.penalties],
        "g": bool(verdict.general),
    }
    if verdict.trace_id:
        content["t"] = pack_id(verdict.trace_id)
    return seal(content, secret, KIND)


def read_token(
    token: str,
    secret: str,
    find_parts: Callable[[str], list[Chunk]],
    chunks: Iterable[Chunk],
) -> SharedVerdict | None:
    """The verdict in a link, or None if PitWall didn't sign it."""
    if (content := unseal(token, secret, KIND)) is None:
        return None
    year = int(content["d"][:4])
    rules = [quote_now(*cited, year, find_parts) for cited in content["c"]]
    penalties = [
        (applies, *quote_now(*cited, year, find_parts)) for applies, *cited in content["p"]
    ]
    cited = [citation for citation, _ in rules]
    powers = Powers(chunks, content["s"])
    verdict = Verdict(
        incident=content["i"],
        season=content["s"],
        outcome=content["o"],
        reason=content["r"],
        when=content["w"],
        rules=cited,
        penalties=[
            Penalty(applies=applies, kinds=penalties_in(citation.quote), citation=citation)
            for applies, citation, _ in penalties
        ],
        general=general_penalties(powers, content["w"], cited) if content["g"] else [],
        discretion=discretion(powers, cited) if content["o"] in ("against", "depends") else None,
        trace_id=unpack_id(content["t"]) if "t" in content else None,
    )
    held = [holds for _, holds in rules] + [holds for *_, holds in penalties]
    return SharedVerdict(verdict=verdict, judged_on=content["d"], outdated=not all(held))
