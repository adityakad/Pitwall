"""The rulebook for other AI assistants: an MCP server with four read-only tools.

An assistant that connects brings its own model, so nothing here calls one: the tools only look
things up, and cost none of the Gemini quota. The API serves them at `/mcp`. The same server runs
on your own machine, without any key:

    python -m pitwall.mcp_server

The tools answer in plain text, as a model reads it: the rule word for word, its number, the
season it holds for, and a link to the FIA's own page.
"""

import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from pitwall import __version__
from pitwall.answer.context import mentions
from pitwall.atlas import source_hashes
from pitwall.headlines import headlines
from pitwall.ingest.models import Chunk
from pitwall.ingest.sections import SECTIONS
from pitwall.library import ChangedEntry, Entry, Library, Season, entry_id
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.seasons import without_years

logger = logging.getLogger("pitwall.mcp")

INSTRUCTIONS = """\
The official FIA Formula 1 Regulations, word for word: all six sections (A General Provisions, \
B Sporting, C Technical, D Financial for F1 teams, E Financial for power unit manufacturers, \
F Operational), for 2027, the season in force, and 2026, with the changes already approved for \
later years.

Look a rule up before you state it: many changed for 2026 and again for 2027, and what you \
remember may be an older season's. Start with search_rules, or read_rule if you know the article \
number. A rule often has an exception in the same article or the next one, so read the whole \
article before you answer. Name the article you rely on, such as "Art. B5.2.2", and say which \
season it holds for.

These are the rules, not results, standings or news."""

MAX_CHARS = 24_000  # one tool result; only the longest appendices are cut
MAX_LISTED = 60
MAX_TERMS = 12
MAX_NAMING = 20
# What a browser must be allowed to send, for the web app's own page about this.
MCP_HEADERS = ("Accept", "MCP-Protocol-Version", "Mcp-Method", "Mcp-Name")
LETTERS = {section.key: letter for letter, section in SECTIONS.items()}

Season_ = Annotated[
    int | None,
    Field(description="The season asked about, such as 2027. Leave out for the season in force."),
]
Article = Annotated[
    str,
    Field(
        description='An article number ("B5.2.2"), an appendix ("Appendix C4"), or an id from '
        'search_rules ("sporting:Appendix B1:race").',
        min_length=2,
        max_length=120,
    ),
]

Search = Callable[[str, int], Sequence[RetrievedChunk]]


def _named(article_id: str) -> str:
    return article_id if article_id.startswith("Appendix") else f"Art. {article_id}"


def _section(document: str) -> str:
    letter = LETTERS.get(document)
    return f"Section {letter}, {SECTIONS[letter].name}" if letter else document


def _cut(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    left_out = len(text) - MAX_CHARS
    return (
        f"{text[:MAX_CHARS].rsplit(' ', 1)[0]} …\n\n[{left_out:,} characters left out. "
        "search_rules finds passages anywhere in the text.]"
    )


def _when(year: int, until: int | None) -> str:
    """ "2027 only", "2026 to 2027" or "2028 on"."""
    if until is None:
        return f"{year} on"
    return f"{year} only" if until == year else f"{year} to {until}"


class Rulebook:
    """What the tools say. Plain functions of the library and the search, so that they can be
    tested without a protocol around them."""

    def __init__(self, library: Library, search: Search, site: str | None = None) -> None:
        self.library, self._search = library, search
        self.site = site.rstrip("/") if site else None
        self.now, self.first = library.now, library.first

    def _year(self, season: int | None) -> int:
        if season is not None and season < self.first:
            raise ToolError(f"Only the rules from {self.first} on are here, not those of {season}.")
        return season or self.now

    def _links(self, entry: Entry) -> list[str]:
        links = [f"The FIA's PDF: {entry.pdf_url}"] if entry.pdf_url else []
        if self.site:
            document, _, rest = entry.id.partition(":")
            page = rest.replace(" ", "%20").replace(":", "%3A")
            links.append(f"On PitWall: {self.site}/regulations/{document}/{page}")
        return links

    def _rules(self, article: str, year: int) -> list[str]:
        name = " ".join(article.split())
        if self.library.entry(name):  # an id
            return [self.library.in_force(name, year)]
        number = name.lower().removeprefix("article").removeprefix("art").strip(" .")
        if found := self.library.rules(number, year):
            return found
        if elsewhere := self.library.find_article(name):
            first = elsewhere[0]
            raise ToolError(
                f"The {year} rulebook has no {_named(first.article_id)}, but another season's has: "
                f"use {first.id!r}."
            )
        raise ToolError(f"There is no {article!r} in the rules. search_rules finds rules by topic.")

    # --- the tools ----------------------------------------------------------------------

    def search_rules(self, query: str, season: int | None = None, limit: int = 5) -> str:
        year = self._year(season)
        words = f"{without_years(query)} in {year}" if season else query
        found: dict[str, Chunk] = {}
        for hit in self._search(words, limit * 2):  # a long article can fill several places
            found.setdefault(entry_id(hit.chunk), hit.chunk)
        if not found:
            return "Nothing in the rules is close to that."
        blocks = []
        for eid, chunk in list(found.items())[:limit]:
            entry = self.library.entry(eid)
            lines = [f"## {self._heading(entry)}", self._holds(entry), "", chunk.text.strip()]
            if chunk.total_parts > 1:
                lines.append(f"[part {chunk.part} of {chunk.total_parts}: read_rule has it whole]")
            blocks.append("\n".join([*lines, "", f"id: {eid}", *self._links(entry)]))
        return _cut("\n\n".join(blocks))

    def read_rule(self, article: str, season: int | None = None) -> str:
        year = self._year(season)
        found = self._rules(article, year)
        if len(found) > 1:
            return self._listed(article, found, year)
        entry = self.library.entry(found[0])
        gone = next(
            (s for s in entry.seasons if s.kind == "removed" and s.year <= max(year, self.now)),
            None,
        )
        lines = [f"# {self._heading(entry)}"]
        if gone:
            lines.append(f"Not in the rules any more from {gone.year} on. This is its last text.")
        lines += [self._holds(entry), "", _cut(entry.text.strip())]
        if seasons := self._seasons(entry):
            lines += ["", "## Season by season", *seasons]
        if entry.terms:
            lines += ["", "## Words the rules define", *self._terms(entry)]
        if entry.references:
            lines += ["", "## Rules it names", ", ".join(map(_named, entry.references))]
        if naming := self._named_by(entry, year):
            lines += ["", "## Rules that name it (an exception may be there)", naming]
        return "\n".join([*lines, "", *self._links(entry)])

    def compare_seasons(self, article: str) -> str:
        found = self._rules(article, self.now)
        if len(found) > 1:
            return self._listed(article, found, self.now)
        entry = self.library.entry(found[0])
        lines = [f"# {self._heading(entry)}", *self._seasons(entry)]
        if len(lines) == 1:
            book = entry.repeated
            says = "has" if book and book.season < self.now else "repeats"
            lines.append(
                f"No change: the {book.season} rulebook ({book.issue}) {says} it word for word."
                if book
                else "No change is approved."
            )
        for version in entry.seasons:
            if version.kind != "removed":
                when = _when(version.year, version.until)
                text = self.library.text(version.entry_id).strip()
                lines += ["", f"## The text for {when} ({_named(version.article_id)})", text]
        return _cut("\n".join([*lines, "", *self._links(entry)]))

    def list_changes(self, season: int | None = None, part: str | None = None) -> str:
        year = season or self.library.latest
        found = [c for c in self.library.changes() if c.season.year == year]
        if not found:
            years = sorted({c.season.year for c in self.library.changes()})
            raise ToolError(f"No changes for {year}. There are some for: {years}.")
        if part is None:
            return self._overview(found, year)
        wanted = part.strip().removeprefix("Section ").removeprefix("Art. ")
        inside = [c for c in found if _is_in(c.entry.article_id, wanted)]
        if not inside:
            raise ToolError(f"Nothing in {part!r} changes in {year}.")
        lines = [f"# {len(inside)} rules in {part} change in {year}"]
        lines += [self._listed_change(c) for c in inside[:MAX_LISTED]]
        if len(inside) > MAX_LISTED:
            more = len(inside) - MAX_LISTED
            lines.append(f"\n{more} more: ask for one chapter, such as {_chapter(inside[-1])}.")
        return _cut("\n".join([*lines, "", "compare_seasons shows a rule's full texts."]))

    # --- wording ------------------------------------------------------------------------

    def _heading(self, entry: Entry) -> str:
        title = f": {entry.title}" if entry.title else ""
        return f"{_named(entry.article_id)}{title} ({_section(entry.document)})"

    def _holds(self, entry: Entry) -> str:
        """Which season's rule this is, and what becomes of it."""
        first = self.library.parts(entry.id)[0]
        page = f"{entry.document_title}, {entry.issue}, page {entry.page}"
        if first.past:
            ended = any(s.kind == "removed" for s in entry.seasons)
            after = "the rules no longer have it" if ended else "it has changed since"
            when = _when(entry.applies_from or self.first, entry.applies_until)
            return f"Held for {when}; {after}. {page}."
        after = ""
        if any(s.kind == "removed" for s in entry.seasons):
            after = "; it isn't in the rules after that"
        elif entry.applies_until:
            after = "; it changes after that"
        elif entry.repeated and entry.repeated.season < self.now:
            after = f"; it was the same, word for word, in {entry.repeated.season}"
        elif entry.repeated:
            after = f"; the {entry.repeated.season} rulebook repeats it word for word"
        when = _when(entry.applies_from or self.now, entry.applies_until)
        return f"Holds for {when}{after}. {page}."

    def _seasons(self, entry: Entry) -> list[str]:
        """The rule through the years, if it changes: "- 2027 only: “305km” becomes “290km”"."""
        if all(version.kind == "current" for version in entry.seasons):
            return []
        return [self._version(entry, version) for version in entry.seasons]

    def _version(self, entry: Entry, version: Season) -> str:
        first = self.library.parts(entry.seasons[0].entry_id)[0]
        change = next((c for c in first.changes if c.year == version.year), None)
        name = _named(version.article_id)
        if version.kind == "current":
            what = name
        elif version.kind == "new":
            what = f"new, as {name}"
        elif version.kind == "moved":
            what = f"the same words, as {name}"
        elif version.kind == "removed":
            what = "no longer in the rules"
            if version.merged_into:
                into = self.library.entry(version.merged_into)
                what += f"; most of it is now in {_named(into.article_id)}"
        else:
            edits = change.summary if change and change.summary else "reworded"
            before = next(s for s in reversed(entry.seasons) if s.year < version.year)
            what = edits if version.article_id == before.article_id else f"now {name}; {edits}"
        return f"- {_when(version.year, version.until)}: {what}"

    def _named_by(self, entry: Entry, year: int) -> str:
        """Rules that point to this one: an exception to it often stands in one of them."""
        if ":" in entry.id.partition(":")[2]:  # a definition: its article is the whole appendix
            return ""
        names = {}
        for eid in self.library.rulebook(year):
            text = self.library.text(eid)
            if entry.article_id in text and mentions(text, entry.article_id):
                names[_named(self.library.parts(eid)[0].article_id)] = eid
        names.pop(_named(entry.article_id), None)
        more = f" and {len(names) - MAX_NAMING} more" if len(names) > MAX_NAMING else ""
        return ", ".join(list(names)[:MAX_NAMING]) + more

    def _terms(self, entry: Entry) -> list[str]:
        terms = [f"- {' '.join(t.text.split())}" for t in entry.terms[:MAX_TERMS]]
        more = [t.forms[0] for t in entry.terms[MAX_TERMS:]]
        return terms + ([f"- also defined: {', '.join(more)}"] if more else [])

    def _listed(self, article: str, found: Sequence[str], year: int) -> str:
        entries = [self.library.entry(eid) for eid in found]
        lines = [f"# {article} in {year}: {len(entries)} rules. Read one by its number."]
        for entry in entries:
            title = f"{entry.title}: " if entry.title else ""
            lines.append(f"- {entry.article_id} {title}{entry.lead}")
        return _cut("\n".join(lines))

    def _listed_change(self, change: ChangedEntry) -> str:
        entry, version = change.entry, change.season
        was = f" (was {change.before})" if change.before else ""
        title = f" {entry.title}" if entry.title else ""
        if version.kind in ("new", "removed"):
            what = f"{'new' if version.kind == 'new' else 'gone'}: {entry.lead}"
        else:
            what = self._version(self.library.entry(entry.id), version).split(": ", 1)[1]
        return f"- {entry.article_id}{was}{title}: {what}"

    def _overview(self, found: Sequence[ChangedEntry], year: int) -> str:
        lines = [f"# {len(found)} rules change in {year}"]
        if numbers := [n for n in headlines(self.library) if _changes_in(n, year)]:
            lines += ["", "## Numbers people know"]
            for n in numbers:
                values = ", ".join(f"{v.value} in {v.year}" for v in n.values)
                unit = f", in {n.unit}" if n.unit else ""
                lines.append(f"- {n.label} ({n.limit}{unit}; {_named(n.article_id)}): {values}")
        lines += ["", "## By chapter (list_changes with `part` shows them)"]
        chapters = Counter((c.entry.document, _chapter(c), c.chapter) for c in found)
        for document in sorted({d for d, _, _ in chapters}, key=lambda d: LETTERS.get(d, d)):
            inside = {key: n for key, n in chapters.items() if key[0] == document}
            lines.append(f"\n### {_section(document)}: {sum(inside.values())}")
            for (_, chapter, heading), count in inside.items():
                lines.append(f"- {chapter} {heading.split(':', 1)[-1].strip()}: {count}")
        return "\n".join(lines)


def _chapter(change: ChangedEntry) -> str:
    return change.entry.article_id.split(".")[0]


def _is_in(article_id: str, part: str) -> bool:
    """Whether a rule is in a section ("B"), a chapter ("B8", "Appendix C1") or under a heading."""
    name, wanted = article_id.upper(), part.upper()
    if len(wanted) == 1:
        return name.removeprefix("APPENDIX ").startswith(wanted)
    return name == wanted or name.startswith(f"{wanted}.")


def _changes_in(number, year: int) -> bool:
    values = {v.year: v.value for v in number.values}
    return year in values and values[year] != values.get(year - 1)


# --- the server ---------------------------------------------------------------------------

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


def make_server(rulebook: Callable[[], Rulebook]) -> MCPServer:
    """`rulebook` is called for each request, as the rules may still be loading when the server
    starts."""
    server = MCPServer(
        "PitWall",
        title="PitWall: the F1 rulebook",
        description="The FIA Formula 1 Regulations, word for word, for 2026 and 2027.",
        instructions=INSTRUCTIONS,
        version=__version__,
        log_level=None,
    )

    def ready() -> Rulebook:
        try:
            return rulebook()
        except (FileNotFoundError, RuntimeError) as exc:
            logger.warning("not ready: %s", exc)
            raise ToolError("The rules aren't loaded. Please try again in a minute.") from exc

    @server.tool(title="Search the F1 rules", annotations=READ_ONLY, structured_output=False)
    def search_rules(
        query: Annotated[
            str,
            Field(
                description="A topic or a question in plain words, such as "
                '"how many engines may a driver use".',
                min_length=2,
                max_length=300,
            ),
        ],
        season: Season_ = None,
        limit: Annotated[int, Field(description="How many rules.", ge=1, le=10)] = 5,
    ) -> str:
        """Find the F1 rules about a topic. Gives the closest rules word for word, with their
        article numbers, best first."""
        return ready().search_rules(query, season, limit)

    @server.tool(title="Read an F1 rule", annotations=READ_ONLY, structured_output=False)
    def read_rule(article: Article, season: Season_ = None) -> str:
        """Read one article in full: its text, the words in it that the rules define, the rules
        it names, and what becomes of it in later seasons. For a chapter or a heading, such as
        "B5", it lists the rules under it."""
        return ready().read_rule(article, season)

    @server.tool(
        title="Compare an F1 rule between seasons", annotations=READ_ONLY, structured_output=False
    )
    def compare_seasons(article: Article) -> str:
        """Compare one rule between seasons: what exactly changes, and the full text for each."""
        return ready().compare_seasons(article)

    @server.tool(title="List F1 rule changes", annotations=READ_ONLY, structured_output=False)
    def list_changes(
        season: Annotated[
            int | None,
            Field(
                description="The season the changes are for. Left out: the latest with rulebooks."
            ),
        ] = None,
        part: Annotated[
            str | None,
            Field(
                description='A section ("B"), a chapter ("B8", "Appendix C1") or a heading '
                '("C5.2"). Left out: how many rules change in every chapter.',
                max_length=60,
            ),
        ] = None,
    ) -> str:
        """List which F1 rules change in a season, compared with the season before."""
        return ready().list_changes(season, part)

    return server


class _Door:
    """What stands in front of the server. A website may only call it from its visitors' browsers
    if the API trusts that site; assistants aren't websites and name no origin. Someone who opens
    the address in a browser gets the page that explains it."""

    def __init__(self, inner: ASGIApp, trusted: Callable[[str], bool], page: str | None) -> None:
        self.inner, self.trusted, self.page = inner, trusted, page

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if origin and not self.trusted(origin):
            await PlainTextResponse("This website may not call PitWall.", 403)(scope, receive, send)
        elif self.page and scope["method"] == "GET" and "text/html" in headers.get("accept", ""):
            await RedirectResponse(self.page)(scope, receive, send)
        else:
            await self.inner(scope, receive, send)


def route(server: MCPServer, trusted: Callable[[str], bool], page: str | None = None) -> Route:
    """The server at `/mcp`, to add to the API. Each request stands alone, as the free host may
    stop between two of them. The host name isn't checked: that protects private servers, and
    these rules are public."""
    [inner] = server.streamable_http_app(
        json_response=True,
        stateless_http=True,
        max_request_body_size=64 * 1024,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    ).routes
    return Route("/mcp", endpoint=_Door(inner.app, trusted, page))


# The calls that the web app's page about this starts with.
EXAMPLES = (
    ("search_rules", {"query": "how fast may a car go in the pit lane"}),
    ("read_rule", {"article": "B8.2.2"}),
    ("compare_seasons", {"article": "B2.5.2"}),
    ("list_changes", {}),
)


def examples(rules: Rulebook, sources: Mapping[str, str]) -> dict:
    calls = [
        {"tool": tool, "arguments": arguments, "text": getattr(rules, tool)(**arguments)}
        for tool, arguments in EXAMPLES
    ]
    return {"sources": dict(sources), "calls": calls}


def main() -> None:
    """Serve one assistant on this machine, over stdin and stdout. With a path, write the web
    app's examples there instead."""
    from pitwall.config import get_settings
    from pitwall.retrieval import RetrievalComponents

    settings = get_settings()
    components = RetrievalComponents(settings)
    retriever = components.build(settings.retrieval_setup)
    library = Library.load(settings.chunks_path, settings.sources_path, components.chunks)
    rules = Rulebook(library, lambda q, k: retriever.search(q, k=k), settings.web_app_url)
    if sys.argv[1:]:
        found = examples(rules, source_hashes(settings.sources_path))
        Path(sys.argv[1]).write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n")
    else:
        make_server(lambda: rules).run()


if __name__ == "__main__":
    main()
