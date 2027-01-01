"""What the model reads besides the search results, and checks on what it says about them."""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from functools import lru_cache
from itertools import pairwise

from pitwall.answer.incidents import phrases_asked_about, session_asked_about, usual_rules
from pitwall.answer.meanings import Meanings
from pitwall.answer.penalties import Powers, penalties_in
from pitwall.ingest.changes import EARLIEST, current_season, family_of
from pitwall.ingest.chunker import join_parts
from pitwall.ingest.models import Chunk
from pitwall.library import entry_id
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.seasons import in_force, years_asked

PLACES = 6  # results the model reads
TOP = 4  # of those: important enough to be completed
MAX_NEIGHBOURS = 2
MAX_USUAL = 2  # rules on what a driver did that are read although search didn't find them
EXPLAINED = 2  # results whose terms are explained
MAX_MEANINGS = 2
MAX_PARTS = 3  # longer appendices (big tables) are only read by the part that was found
MAX_ARTICLE_PARTS = 5  # an article is one rule: the costs outside the cost cap are one long list
MAX_OVERLAP = 1_000  # characters of the next part, or the one before, that finish its sentences
AROUND = 12_000  # characters of the sections around the results, for a second look
MAX_SECTIONS = 6

BEFORE = "[… more items of this list, not in this passage …]"
AFTER = "[… the list goes on, not in this passage …]"

_HEADING = re.compile(r"(?m)^(?:ARTICLE )?([A-F]\d+(?:\.\d+)?):?\s+(\S.*)$")
_ENDED = re.compile(r"(?:[.;]|[.;] ?(?:and|or)|\|)$")
_LIST_ITEM = re.compile(r"(?:\(?(?:[a-z]|[ivx]+)[.)]|\|)\s")
_NAMED = re.compile(r"\b([A-F]\d+(?:\.\d+)?)(?!\.?\d)")  # "B8" and "B8.2", which have a heading


def mentions(text: str, article_id: str) -> bool:
    # most texts don't have it at all, and looking for that is far quicker
    return article_id in text and bool(re.search(rf"\b{re.escape(article_id)}(?!\.?\d)", text))


def _section(chunk: Chunk) -> tuple[str, str] | None:
    """Art. B8.2.2 is in section B8.2 of the Sporting Regulations."""
    section = chunk.article_id.rpartition(".")[0]
    return (chunk.document, section) if "." in section else None


def _is_appendix(chunk: Chunk) -> bool:
    return chunk.article_id.startswith("Appendix")


def _last_item(lines: list[str]) -> list[str]:
    """The end of a part from the start of its last item, or its last line if that is far."""
    for n in range(len(lines) - 1, -1, -1):
        if sum(map(len, lines[n:])) > MAX_OVERLAP:
            break
        if _LIST_ITEM.match(lines[n]):
            return lines[n:]
    return lines[-1:]


def _to_its_end(lines: list[str], whole_list: bool) -> list[str]:
    """The start of a part, to the end of the sentence or the list that it goes on with."""
    length = item = 0
    for n, line in enumerate(lines, start=1):
        length += len(line)
        if length > MAX_OVERLAP:
            return lines[: item or n - 1]
        if line.endswith("." if whole_list else (".", ";")):
            return lines[:n]
        item = n if line.endswith(";") else item
    return lines


def _opening(lines: list[str]) -> list[str]:
    """What an article that is one long list says before its first item."""
    for n, (line, following) in enumerate(pairwise(lines), start=1):
        if line.endswith(":") and _LIST_ITEM.match(following):
            return lines[:n] if sum(map(len, lines[:n])) <= MAX_OVERLAP else []
    return []


class Context:
    """Adds what search leaves out but an answer needs: the rest of a long article, the articles
    next to a found one that build on it, what its terms mean, and the other years' text of an
    article that changes."""

    def __init__(self, chunks: Iterable[Chunk] = ()) -> None:
        chunks = list(chunks)
        self.now = current_season(chunks)
        self.before = max((c.applies_until or 0 for c in chunks if c.past), default=0) or None
        self._meanings = Meanings(chunks)
        self._usual = lru_cache(maxsize=4)(
            lambda year: usual_rules(c for c in chunks if in_force(c, year))
        )
        self._powers = lru_cache(maxsize=4)(lambda year: Powers(chunks, year))
        self._versions: dict[str, list[Chunk]] = defaultdict(list)
        self._parts: dict[str, list[Chunk]] = defaultdict(list)
        self._long: dict[str, list[Chunk]] = defaultdict(list)
        self._sections: dict[tuple[str, str], list[Chunk]] = defaultdict(list)
        self._headings: dict[int | None, dict[str, str]] = defaultdict(dict)
        sections: dict[tuple[str, str], list[Chunk]] = defaultdict(list)
        for chunk in chunks:
            for number, heading in _HEADING.findall("\n".join(chunk.heading_path)):
                self._headings[chunk.applies_from][number] = heading
            most = MAX_PARTS if _is_appendix(chunk) else MAX_ARTICLE_PARTS
            if 1 < chunk.total_parts <= most:
                self._parts[entry_id(chunk)].append(chunk)
            if chunk.total_parts > MAX_PARTS:
                self._long[entry_id(chunk)].append(chunk)
            if section := _section(chunk):
                self._sections[section].append(chunk)
            if chunk.changes and chunk.same_as is None:
                self._versions[family_of(chunk)].append(chunk)
            if chunk.applies_from is None and chunk.article_id.count(".") >= 2:
                section = chunk.article_id.rpartition(".")[0]
                sections[chunk.document, section].append(chunk)
        self._neighbours: dict[str, list[Chunk]] = defaultdict(list)
        for siblings in sections.values():
            for article_id, name in {(c.article_id, family_of(c)) for c in siblings}:
                self._neighbours[name] = [
                    c
                    for c in siblings
                    if c.article_id != article_id and mentions(c.text, article_id)
                ]

    def complete(
        self, hits: Sequence[RetrievedChunk], places: int = PLACES, past: bool = False
    ) -> list[RetrievedChunk]:
        """The best `places` articles with what belongs to them. `hits` can hold more: from the
        rest comes what fills a place that is left, and what refers to the best result. `past`:
        also what the season before had instead."""
        best = self._whole_articles(hits, places)
        hits = self._add_neighbours(self._add_referring(best, hits))
        return [
            h.model_copy(
                update={
                    "abbreviations": self._meanings.abbreviations(h.chunk),
                    "refers_to": self._refers_to(h.chunk),
                }
            )
            for h in self._add_versions(self._add_meanings(hits), past)
        ]

    def with_the_rule(self, question: str, hits: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """For a question on what follows from something a driver did: the rule on it, if search
        didn't find it. If that rule names no penalty, also what the stewards can impose, because
        "What happens if ...?" isn't answered without it."""
        if not (phrases := phrases_asked_about(question)):
            return hits
        year = max(years_asked(question, self.now), default=self.now)
        usual = self._usual(year)
        rules = [usual[phrase] for phrase in phrases if phrase in usual][:MAX_USUAL]
        have = {family_of(h.chunk) for h in hits}

        def read(chunks: Iterable[Chunk | None]) -> list[RetrievedChunk]:
            new = [c for c in chunks if c and family_of(c) not in have]
            have.update(family_of(c) for c in new)
            found = [(c, RetrievedChunk(chunk=c, score=0.0, added="related")) for c in new]
            return [  # with the other years' text of the article, but not with what builds on it
                h
                for chunk, hit in found
                for h in self.complete([hit], 1)
                if family_of(h.chunk) == family_of(chunk)
            ]

        first = read(rules)
        if not rules or any(penalties_in(rule.text) for rule in rules):
            return first + hits
        powers, session = self._powers(year), session_asked_about(question)
        lists = [c for where, c in powers.lists.items() if session in (None, where)]
        return first + hits + read([powers.discretion, *lists])

    def around(
        self,
        ranked: Sequence[RetrievedChunk],
        read: Sequence[RetrievedChunk],
        year: int,
        most: int = AROUND,
    ) -> list[RetrievedChunk]:
        """The rest of the sections that the best results are from, for a question they don't
        answer: whether a settlement over the cost cap is made public stands in Art. D8.10.5, and
        the search for it found D8.10.1 and D8.10.3. Sections that fit in `most` characters, and
        of a rule only the text for `year`. Of a very long article that is read in part, such as
        the costs that don't count towards the cost cap, the other parts that were found."""
        sections = dict.fromkeys(filter(None, (_section(hit.chunk) for hit in ranked)))
        have = {family_of(h.chunk) for h in read}
        whole = {entry_id(h.chunk) for h in read if h.chunk.total_parts == 1}
        parts = {h.chunk.chunk_id for h in ranked if entry_id(h.chunk) in self._long.keys() - whole}
        parts -= {h.chunk.chunk_id for h in read}
        out: list[RetrievedChunk] = []
        for section in list(sections)[:MAX_SECTIONS]:
            new = self._mended(
                c
                for c in self._sections[section]
                if in_force(c, year) and (family_of(c) not in have or c.chunk_id in parts)
            )
            length = sum(len(c.text) for c in new)
            if length <= most:
                most -= length
                out += [RetrievedChunk(chunk=c, score=0.0, added="section") for c in new]
        return [
            h.model_copy(
                update={
                    "abbreviations": self._meanings.abbreviations(h.chunk),
                    "refers_to": self._refers_to(h.chunk),
                }
            )
            for h in out
        ]

    def _refers_to(self, chunk: Chunk) -> dict[str, str]:
        """What the articles it names are about: "imposed under Article B8.2" says nothing to who
        doesn't know that this is "Power Unit Limitations & Usage". Not for those it belongs to."""
        headings = self._headings[None] | self._headings[chunk.applies_from]
        named = dict.fromkeys(_NAMED.findall(chunk.text))
        return {
            number: headings[number]
            for number in named
            if number in headings and not f"{chunk.article_id}.".startswith(f"{number}.")
        }

    def _whole(self, chunk: Chunk) -> Chunk:
        """The whole article, if it was split for searching into a few parts."""
        parts = sorted(self._parts.get(entry_id(chunk), ()), key=lambda c: c.part)
        if len(parts) < 2:
            return chunk
        return chunk.model_copy(
            update={
                "text": join_parts([p.text for p in parts]),
                "page_start": parts[0].page_start,
                "page_end": parts[-1].page_end,
                "part": 1,
                "total_parts": 1,
            }
        )

    def _unbroken(self, chunk: Chunk) -> Chunk:
        """A part of a very long article, without the cuts in its first and last sentence, and
        with what the article is a list of. Art. E3.1.1 lets an engine maker leave out bonuses
        "subject to a maximum amount of the lower of:", and both amounts are in the next part. That
        its items "must be excluded" is said in the first part only, and whoever reads one part of
        the list has to know that there are others: what isn't in it can still be on the list."""
        parts = {p.part: p.text.split("\n") for p in self._long.get(entry_id(chunk), ())}
        before, lines = parts.get(chunk.part - 1, []), chunk.text.split("\n")
        after = parts.get(chunk.part + 1, [])
        head: list[str] = []
        if before and not _ENDED.search(before[-1]) and not _LIST_ITEM.match(lines[0]):
            head = _last_item(before)
        tail: list[str] = []
        if after and not _ENDED.search(lines[-1]):
            tail = _to_its_end(after, whole_list=lines[-1].endswith(":"))
        # an appendix is many lists
        opening = [] if _is_appendix(chunk) else _opening(parts.get(1, []))
        if opening and (len(tail) < len(after) or chunk.part + 1 < chunk.total_parts):
            tail.append(AFTER)
        opening = [*opening, BEFORE] if opening and before else []
        if not (opening or head or tail):
            return chunk
        return chunk.model_copy(update={"text": "\n".join([*opening, *head, *lines, *tail])})

    def _mended(self, chunks: Iterable[Chunk]) -> list[Chunk]:
        """Parts of very long articles without their cuts, or the article once if it isn't too
        long to be read whole."""
        out: dict[str, Chunk] = {}
        for chunk in chunks:
            eid = entry_id(chunk)
            if eid not in self._long or eid not in self._parts:
                out[chunk.chunk_id] = self._unbroken(chunk)
            elif eid not in out:
                out[eid] = self._whole(chunk)
        return list(out.values())

    def _whole_articles(self, hits: Sequence[RetrievedChunk], places: int) -> list[RetrievedChunk]:
        """The best hits in full: Art. B8.2.2 is a list of seven limits, stored in two parts, and
        an answer from the first part alone leaves out the last one. A whole article takes one
        place, however many of its parts were found: the others go to the next results."""
        out: list[RetrievedChunk] = []
        complete: set[str] = set()
        for hit in hits:
            if len(out) == places:
                break
            eid = entry_id(hit.chunk)
            if eid in complete:
                continue
            if len(out) < TOP and eid in self._parts:
                complete.add(eid)
                hit = hit.model_copy(update={"chunk": self._whole(hit.chunk)})
            elif eid in self._long:
                hit = hit.model_copy(update={"chunk": self._unbroken(hit.chunk)})
            out.append(hit)
        return out

    def _add_referring(
        self, best: list[RetrievedChunk], hits: Sequence[RetrievedChunk]
    ) -> list[RetrievedChunk]:
        """Can a team appeal a grid penalty for using too many engines? The best result, Art.
        B8.2.8, gives the penalty; Art. B1.9.7, some places too low, says that penalties under
        Art. B8.2 can't be appealed. Of the results without a place, the first that names the
        best one, or the section it is in, is read as well."""
        if not best:
            return best
        first = best[0].chunk
        section = first.article_id.rpartition(".")[0]
        named = [first.article_id, *([section] if "." in section else [])]
        present = {family_of(h.chunk) for h in best}
        for hit in hits:
            chunk = hit.chunk
            if chunk.document != first.document or family_of(chunk) in present:
                continue
            if any(mentions(chunk.text, article_id) for article_id in named):
                referring = hit.model_copy(update={"added": "related"})
                return [best[0], referring, *best[1:]]
        return best

    def _add_neighbours(self, hits: Sequence[RetrievedChunk]) -> list[RetrievedChunk]:
        """Art. B8.2.2 allows two MGU-Ks; Art. B8.2.3 next to it adds one more in 2026. Only
        for the best hits, and only a couple: the rest would be noise."""
        out: list[RetrievedChunk] = []
        present = {family_of(h.chunk) for h in hits}
        added = 0
        for rank, hit in enumerate(hits):
            out.append(hit)
            if rank >= TOP:
                continue
            for other in self._neighbours.get(family_of(hit.chunk), ()):
                if added < MAX_NEIGHBOURS and family_of(other) not in present:
                    present.add(family_of(other))
                    out.append(RetrievedChunk(chunk=other, score=hit.score, added="related"))
                    added += 1
        return out

    def _add_meanings(self, hits: Sequence[RetrievedChunk]) -> list[RetrievedChunk]:
        """Art. D7.1.1 wants the accounts "by the Full Year Reporting Deadline"; that this is
        31 March stands in an appendix. Each meaning comes right after the text that needs it."""
        out: list[RetrievedChunk] = []
        present = {entry_id(h.chunk) for h in hits}
        found = [h for h in hits if h.found][:EXPLAINED]
        added = 0
        for hit in hits:
            out.append(hit)
            if not any(hit is h for h in found):
                continue
            for meaning in self._meanings.of(hit.chunk).values():
                if added < MAX_MEANINGS and entry_id(meaning) not in present:
                    present.add(entry_id(meaning))
                    out.append(RetrievedChunk(chunk=meaning, score=hit.score, added="meaning"))
                    added += 1
        return out

    def _add_versions(
        self, hits: Sequence[RetrievedChunk], past: bool = False
    ) -> list[RetrievedChunk]:
        """An answer about 2026 must not rest on the 2027 text alone, or the other way round. What
        applied before this season is left out, unless it was asked for or comes back."""
        present = {h.chunk.chunk_id for h in hits}
        out: list[RetrievedChunk] = []
        for hit in hits:
            out.append(hit)
            for other in self._versions.get(family_of(hit.chunk), ()):
                if other.past and not (past or any(c.kind == "restored" for c in other.changes)):
                    continue
                same_part = other.part == min(hit.chunk.part, other.total_parts)
                if other.chunk_id not in present and same_part:
                    present.add(other.chunk_id)
                    if hit.chunk.total_parts == 1:
                        other = self._whole(other)
                    out.append(RetrievedChunk(chunk=other, score=hit.score, added="other_year"))
        return out


# --- change claims ----------------------------------------------------------------

_SENTENCE_END = re.compile(r"(?<=[.!?)])(?<!Art\.)(?<!No\.)\s+(?=[A-Z“\"(])")
_ANY_YEAR = re.compile(r"\b(20[2-9]\d)\b")
_CHANGES = re.compile(
    r"\b(?:chang|becom|amend|replac|increas|reduc|decreas|rais|lower|remov|introduc|extend|"
    r"shorten|will (?:then )?be|new\b)",
    re.IGNORECASE,
)
_NO_CHANGE = re.compile(
    r"\b(?:no|not|never|without|unchanged|same|remains?|stays?|continues?)\b", re.IGNORECASE
)


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _says_change(sentence: str, cited: Sequence[Chunk]) -> bool:
    """The sentence has a word for a change that isn't the rule's own: the pit lane's speed limit
    "may be amended by the Race Director" in every season. Compared with two words on each side."""
    said = _words(sentence)
    rules = [f" {_words(c.text)} " for c in cited]
    for match in _CHANGES.finditer(said):
        start, end = match.span()
        before = said[:start].split()[-2:]
        after = said[start:].split()[: len(said[start:end].split()) + 2]
        if not any(f" {' '.join([*before, *after])} " in rule for rule in rules):
            return True
    return False


def _unbacked(sentence: str, cited: Sequence[Chunk]) -> list[str]:
    """Other years than this one that the sentence names although no cited article has an approved
    change for them, and none of their texts names them (as the table in Art. C8.1.8 does). Another
    rulebook that repeats the article backs what it says, but not that it changes."""
    season = min((int(c.document_title[:4]) for c in cited), default=0)
    backed = {y for c in cited for ch in c.changes for y in (ch.year, ch.until)}
    backed |= {c.applies_from for c in cited}
    # what an article says since this season, it didn't say before
    backed |= {ch.year - 1 for c in cited for ch in c.changes if ch.year <= season}
    if not _says_change(sentence, cited):
        backed |= {c.same_in for c in cited}
    return [
        year
        for year in dict.fromkeys(_ANY_YEAR.findall(sentence))
        if int(year) != season
        and int(year) >= EARLIEST
        and int(year) not in backed
        and not any(year in c.text for c in cited)
        and not _NO_CHANGE.search(sentence)
    ]


def unbacked_years(answer: str, cited: Sequence[Chunk]) -> list[str]:
    sentences = _SENTENCE_END.split(answer.strip())
    return list(dict.fromkeys(y for s in sentences for y in _unbacked(s, cited)))


def drop_unbacked_changes(answer: str, cited: Sequence[Chunk]) -> tuple[str, list[str]]:
    """Take out sentences saying a rule changes in a later year when nothing cited backs it."""
    kept, dropped = [], []
    for sentence in _SENTENCE_END.split(answer.strip()):
        false_claim = _says_change(sentence, cited) and _unbacked(sentence, cited)
        (dropped if false_claim else kept).append(sentence)
    return " ".join(kept), dropped


# --- article references -----------------------------------------------------------

_REFERENCE = re.compile(r"\b(Art(?:icle)?\.?\s+)([A-F]\d+(?:\.\d+)*)")
_VERSION = re.compile(r"\s*,\s*(?:from |in )?20\d\d")
# the clause after an article's number, to the end of the reference: "a", ".a", " a.", " (o)", "b.i"
_CLAUSE = r"(\.?(?:\s?(?:\([a-z]\)|[a-z])\.?(?:[ivx]+\.?)?)?)(?=[),;])"
_EMPTY_BRACKETS = re.compile(r"\s*\((?:Art(?:icle)?\.?)?\s*(?:,\s*20\d\d version)?\s*\)")


# the article after a claim: "(Art. B6.4.3)", "(Art. B1.6.4b)"
_SOURCE = re.compile(r"\((Art\.\s+)([A-F]\d+(?:\.\d+)+)" + _CLAUSE + r"([^()]*)\)")
_WORD = re.compile(r"[a-z0-9]{3,}")


def right_numbers(answer: str, quotes: Sequence[tuple[Chunk, str]], shown: Sequence[Chunk]) -> str:
    """A claim can carry the number of a neighbouring article: "... returned to the Tyre Supplier
    (Art. B6.4.3)", when these are the words of B6.4.2, which the answer quotes. It gets the
    number of the quoted article if that quote has nearly all its words, and the article it names
    is neither quoted nor named in a quoted one and has far fewer of them."""
    if not quotes:
        return answer
    cited = {c.article_id: c for c, _ in quotes}
    start = 0

    def fix(match: re.Match) -> str:
        nonlocal start
        claim = set(_WORD.findall(answer[start : match.start()].lower()))
        start = match.end()
        word, article_id, clause, rest = match.groups()
        quoted = any(c == article_id or c.startswith(f"{article_id}.") for c in cited)
        if quoted or len(claim) < 5 or any(mentions(c.text, article_id) for c in cited.values()):
            return match.group()

        def share(text: str) -> float:
            return len(claim & set(_WORD.findall(text.lower()))) / len(claim)

        right, best = max(((c, share(quote)) for c, quote in quotes), key=lambda pair: pair[1])
        own = max((share(c.text) for c in shown if c.article_id == article_id), default=0.0)
        if best < 0.8 or best - own < 0.3:
            return match.group()
        letter = re.search(r"[a-z]", clause)
        if letter and not re.search(rf"(?m)^\(?{letter.group()}[.)]\s", right.text):
            clause = ""
        return f"({word}{right.article_id}{clause}{rest})"

    return _SOURCE.sub(fix, answer)


# "not apply unless" and the next three words
_TWISTED = re.compile(r"\b((?:not|n't) apply) unless(\s+(?:\S+\s+){2}[\w-]+)", re.IGNORECASE)


def mend_unless(answer: str, passages: Sequence[Chunk]) -> str:
    """ "Unless the track was declared wet, ..." is easily told the wrong way round: "This does not
    apply unless the track was declared wet". It doesn't apply *if* it was. Only for words that
    follow "unless" in a passage; the rules themselves never say "not apply unless"."""
    texts = [" ".join(c.text.lower().split()) for c in passages]

    def fix(match: re.Match) -> str:
        verb, words = match.groups()
        exception = f"unless {' '.join(words.lower().split())}"
        if not any(exception in t for t in texts) or any("not apply unless" in t for t in texts):
            return match.group()
        return f"{verb} if{words}"

    return _TWISTED.sub(fix, answer)


_SOURCES = re.compile(r"\(((?:Art\.|Appendix)[^()]*)\)")
_ITEM = re.compile(r"(?:Art\.\s+)?((?:Appendix )?[A-F]\d+(?:\.\d+)*)")


def only_quoted(answer: str, quoted: Collection[str]) -> str:
    """Whoever reads "(Art. B5.6.2, B5.10.3)" must be able to check both. If only the first is
    quoted, the second is left out: "(Art. B5.6.2)"."""

    def fix(match: re.Match) -> str:
        sources: list[tuple[bool, str]] = []
        for item in re.split(r",\s*", match.group(1)):
            named = _ITEM.match(item)
            if named:
                article_id = named.group(1)
                backed = any(f"{q}.".startswith(f"{article_id}.") for q in quoted)
                sources.append((backed, item))
            elif sources:  # ", 2027 version" belongs to the article before it
                sources[-1] = (sources[-1][0], f"{sources[-1][1]}, {item}")
        kept = [item for backed, item in sources if backed]
        if not kept or len(kept) == len(sources):
            return match.group()
        if not kept[0].startswith(("Art.", "Appendix")):
            kept[0] = f"Art. {kept[0]}"
        return f"({', '.join(kept)})"

    return _SOURCES.sub(fix, answer)


# not after "one (1) Competitor"
_FULL_STOP = re.compile(r"(?<=[.!?])(?<!Art\.)(?<!No\.)\s+(?=[A-Z“\"(])")
_REFERENCES = re.compile(r"\((?:Art\.|Appendix)(?:[^()]|\([a-z]\))*\)")
SHORT = 15  # words
_ANY_WORD = re.compile(r"[a-z]+|\d+(?:\.\d+)?")


def say_once(answer: str) -> str:
    """The short answer comes first, and sometimes the next sentence is all of it again, hardly
    longer: "8. The number of forward gear ratios must be 8." Then that one is enough. Before a
    long sentence the short answer stays, and so do "Yes" and "No"."""
    first, *rest = _FULL_STOP.split(answer.strip())
    if not rest:
        return answer
    said, again = (_ANY_WORD.findall(_REFERENCES.sub("", s).lower()) for s in (first, rest[0]))
    if not said or {"yes", "no"} & set(said) or not set(said) <= set(again):
        return answer
    if len(again) > SHORT or (_REFERENCES.search(first) and not _REFERENCES.search(rest[0])):
        return answer
    return answer.strip()[len(first) :].strip()


_ONE_MORE = re.compile(
    r"\ban additional (?:unit|element)\b.*"
    r"\bin the ((?:20\d\d, )*20\d\d(?: and 20\d\d)?) Championships?\b",
    re.I,
)
_LAST_REFERENCE = re.compile(r"\(Art\. ([A-F][\d.]*\d)[^()]*\)\.?$")


def tell_extra_first(answer: str, passages: list[Chunk]) -> str:
    """Three engines a season, and one more in 2026: the model often opens with the three alone.
    Who reads only the first sentence then takes a wrong number home."""
    first, *rest = _FULL_STOP.split(answer.strip())
    limit = _LAST_REFERENCE.search(first)
    if not limit or first.lower().startswith(("yes", "no")):
        return answer
    for sentence in rest:
        extra, more = _LAST_REFERENCE.search(sentence), _ONE_MORE.search(sentence)
        if not extra or not more or extra[1] in first:
            continue
        if any(c.article_id == extra[1] and f"Article {limit[1]}" in c.text for c in passages):
            numbers = re.findall(r"\d+", _REFERENCES.sub("", first))
            each = " of each" if len(numbers) > 1 else ""
            source = extra[0].rstrip(".")
            told = f"{first.rstrip('.')}, and one more{each} in {more[1]} {source}."
            return told + answer.strip()[len(first) :]
    return answer


_SEASONS = re.compile(
    r"\bin (?:the )?(20\d\d(?:(?:, | and )20\d\d)*)(?: (?:Championship|season)s?)?\b", re.I
)
_EXTRA = re.compile(r"\b(?:one more|additional|extra|another)\b", re.I)


def tell_everyone(answer: str, years: Collection[int]) -> str:
    """ "One more in the 2027 Championship, or if the manufacturer is new": who asks in 2027 has
    to work out that this is so for every driver. `years` are those in which that is known."""
    if re.search(r"\b(?:every|all) (?:the )?drivers?\b", answer):
        return answer
    for found in _SEASONS.finditer(answer):
        sentence = _FULL_STOP.split(answer[: found.end()])[-1]
        if _EXTRA.search(sentence) and any(str(year) in found[1] for year in years):
            rest = answer[found.end() :]
            comma = "," if re.match(r" (?:and|if|or)\b", rest) else ""
            return f"{answer[: found.end()]}, so for every driver{comma}{rest}"
    return answer


SHORT_LIST = 500  # characters


def finish_lists(answer: str, cited: Sequence[Chunk]) -> str:
    """ "Penalties will be applied according to the following table." And then nothing: the model
    copied the sentence and left out what it announces. A short list is added from the rule."""
    for sentence in _FULL_STOP.split(answer):
        said = _REFERENCES.sub("", sentence).strip(" .")
        if ":" in said or not re.search(r"\bfollowing\b", said):
            continue
        words = r"\s+".join(map(re.escape, said.split()))
        for chunk in cited:
            if not (found := re.search(rf"{words}:\n", chunk.text)):
                continue
            items = _items(chunk.text[found.end() :].split("\n"))
            listed = "; ".join(items)
            if items and len(listed) <= SHORT_LIST and not any(i in answer for i in items):
                return answer.replace(said, f"{said}: {listed}", 1)
    return answer


def _items(lines: list[str]) -> list[str]:
    """The items of the list that `lines` start with, without their letters."""
    items: list[str] = []
    for line in lines:
        if _LIST_ITEM.match(line):
            items.append(_LIST_ITEM.sub("", line, count=1))
        elif not items or _ENDED.search(items[-1]):
            break
        else:
            items[-1] += f" {line}"
    return [re.sub(r"[.;,]?(?: (?:and|or))?$", "", item) for item in items]


_ODD_QUOTES = re.compile(r"(?<!\w)\N{HYPHEN}(\w(?:[^\N{HYPHEN}]*\w)?)\N{HYPHEN}(?!\w)")


def quote_marks(answer: str) -> str:
    """Where the rulebook has “INC”, the models put a hyphen on either side of the word."""
    return _ODD_QUOTES.sub(r"“\1”", answer)


_MOST = re.compile(r"\b(?:maximum|at most|no more than|not more than|not exceed|up to)\b", re.I)
_LEAST = re.compile(r"\b(?:minimum|at least|no less than|not less than)\b", re.I)
_LIMIT = re.compile(rf"{_MOST.pattern}|{_LEAST.pattern}|\b(?:limit|only|cap|between)", re.I)
_AMOUNT = re.compile(r"(?:(?:US Dollars|USD|EUR|€|\$) ?)?(\d[\d.,]*)(?=\D)")
CLOSE = 60  # characters between the word for a limit and its amount


def keep_the_limit(answer: str, quotes: Collection[str]) -> str:
    """ "A maximum price of 22 million euros" is no price of 22 million euros. An answer that
    starts with the amount and never says that it is a limit gets told so by its own quote."""
    amount = _AMOUNT.match(answer)
    if not amount or _LIMIT.search(_REFERENCES.sub("", answer)):
        return answer
    number = re.escape(amount[1].rstrip(".,"))
    for quote in quotes:
        for found in re.finditer(rf"(?<![\d.,]){number}(?![\d.,]*\d)", quote):
            before = re.split(r"[.;]\s", quote[: found.start()])[-1][-CLOSE:]
            for words, said in ((_MOST, "At most"), (_LEAST, "At least")):
                if words.search(before):
                    return f"{said} {answer}"
    return answer


def read_out_rows(answer: str) -> str:
    """The model sometimes copies a table row as it was shown: "| Soft: 8 | Hard: 2 |". Readers
    get "Soft: 8; Hard: 2"."""
    answer = re.sub(r"(^|[:.;(])\s*\|\s*", r"\1 ", answer)  # the bar that opens the row
    answer = re.sub(r"\s*\|\s*(?=$|[(.;])", " ", answer)  # and the one that ends it
    return re.sub(r"\s*\|\s*", "; ", answer).strip()


def name_articles(answer: str, cited: Sequence[Chunk]) -> str:
    """An answer that names none of the articles it cites gets them at its end: "At most 3400mm."
    -> "At most 3400mm (Art. C2.3.3)." The second model sometimes leaves them out."""
    ids = list(dict.fromkeys(c.article_id for c in cited))
    text = answer.rstrip()
    if not text or not ids or any(article_id in text for article_id in ids):
        return answer
    names = ", ".join(i if i.startswith("Appendix") else f"Art. {i}" for i in ids)
    end = text[-1] if text[-1] in ".!?" else "."
    return f"{text.removesuffix(end)} ({names}){end}"


def name_versions(answer: str, cited: Sequence[Chunk]) -> str:
    """Say which year's text a reference means when the only version cited is a future one:
    "(Art. B2.5.2)" -> "(Art. B2.5.2, 2027 version)". And don't name a year whose rulebook no
    longer has the rule: there is no 2027 version of what 2027 removes."""
    years: dict[str, set[int | None]] = defaultdict(set)
    for chunk in cited:
        years[chunk.article_id].add(chunk.applies_from)
    for chunk in cited:
        for gone in (c.year for c in chunk.changes if c.kind == "removed" and not c.merged_into):
            if gone not in years[chunk.article_id]:  # its number can be another rule by then
                unreal = rf"(\b{re.escape(chunk.article_id)}), {gone} version\b"
                answer = re.sub(unreal, r"\1", answer)

    def label(match: re.Match) -> str:
        versions = years.get(match.group(2), {None})
        rest = answer[match.end() :]
        clause = re.match(_CLAUSE, rest)
        named = clause and _VERSION.match(rest[clause.end() :])
        if len(versions) != 1 or None in versions or not clause or named:
            return match.group()
        return f"{match.group()}{{{next(iter(versions))}}}"

    labelled = _REFERENCE.sub(label, answer)
    # the clause letter, if any, stays with the article: "B8.2.3{2027}.a)" -> "B8.2.3.a, 2027 ...)"
    return re.sub(r"\{(\d{4})\}" + _CLAUSE, r"\2, \1 version", labelled)


def name_abbreviations(answer: str, passages: Sequence[RetrievedChunk]) -> str:
    """An abbreviation spelled out must get the rulebook's name for it: "Timed Track Competition
    Session (TTCS)" has the right initials and is made up."""
    for short, full in {k: v for h in passages for k, v in h.abbreviations.items()}.items():
        name = full.partition(" (such as")[0]
        initials = r"\s+".join(rf"{letter}[\w-]*" for letter in short if letter.isalpha())
        if len(name.split()) == len(re.sub(r"\W", "", short)):
            answer = re.sub(rf"\b{initials}(s?) \({short}\1\)", rf"{name}\1 ({short}\1)", answer)
    return answer


def check_references(answer: str, passages: Sequence[Chunk]) -> str:
    """Every article the answer names must be one it was shown, or one named in what it was
    shown, such as the number a rule gets in a later season. A passage number written as an
    article ("Art. B3" for passage 3) is put right; any other unknown article is taken out."""

    later = {eid for c in passages for ch in c.changes for eid in (ch.entry_id, ch.merged_into)}
    numbers = {eid.split(":")[1].partition("@")[0] for eid in later if eid}

    def known(article_id: str) -> bool:
        return (
            article_id in numbers
            or any(c.article_id == article_id or mentions(c.text, article_id) for c in passages)
        ) or (
            "." in article_id and any(c.article_id.startswith(f"{article_id}.") for c in passages)
        )

    def fix(match: re.Match) -> str:
        word, article_id = match.groups()
        if known(article_id):
            return match.group()
        number = article_id[1:]
        if number.isdigit() and 1 <= int(number) <= len(passages):
            return f"{word}{passages[int(number) - 1].article_id}"
        return ""

    checked = _EMPTY_BRACKETS.sub("", _REFERENCE.sub(fix, answer))
    return re.sub(r"\bArt(?:icle)?\.?\s+(?=Appendix\b)", "", checked)  # "(Art. Appendix C1)"
