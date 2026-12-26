"""Prompt for grounded, cited answers."""

import json
import re
from hashlib import sha256

from pitwall.answer.context import mentions
from pitwall.answer.models import LLMAnswer
from pitwall.ingest.changes import family_of, season
from pitwall.ingest.chunker import spell_out_tables
from pitwall.ingest.models import Change, Chunk
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.glossary import translations
from pitwall.retrieval.seasons import in_force, years_asked

SYSTEM = """\
You answer questions about the FIA Formula 1 Regulations (general, sporting, technical, \
financial and operational): those in force in 2026, and those already approved for later seasons. \
You use ONLY the passages provided. You are precise and never use outside knowledge.

Start with "notes": the passages that bear on the question and what each one contributes. For a \
passage that adds to another, write what it adds, on what condition, and whether that condition \
is met today, in the 2026 season.
Then fill "exceptions": read each passage you will answer from once more, to its last line, \
and list what it says that limits, extends or lifts the rule in the situation asked about: who \
or what is excepted, when the limit doesn't apply or is a different one, another value in the \
same list or in the next column of the same table row, and what must be done as well. A rule \
about another moment or procedure is not an exception to this one. Then answer from both. An \
answer that gives the rule without its exceptions is wrong, and so is one that gives \
exceptions and not the rule itself.

Rules:
1. If the passages do not contain the information needed, set "supported" to false and \
say briefly that the regulations provided do not cover it. Do not guess. Questions about \
results, named people, what a team or person really earns or spends, other series or anything not \
in the passages are not supported. People ask in everyday words, and "how long" can mean a \
distance or a time. If a passage answers the question in the rulebook's words, it is supported. \
If a passage's limit excepts the very thing asked about, it is not the answer: look for the limit \
that applies to it.
2. Otherwise set "supported" to true, write the shortest answer in "direct", and answer in 1-6 \
short, plain sentences. The first one says what "direct" says: "Yes, ..." or "No, ..." if the \
question can be answered so, also when the rulebook words it as "may not" or "must not"; \
otherwise the amount, date or people asked for. If the question is about one case, such as a \
certain circuit, session or format, answer for that case and leave out the general rule that it \
replaces. Then give the rest of that rule: each signal, step, amount, condition, date and group \
of people by which its passage answers the question, not only the first. Then each of the \
exceptions, in a few words that keep the sense it has in the passage. Leave out rules about \
anything the question doesn't ask. When a passage says what a term means, give the date, amount \
or percentage in it, not only the term. After each claim name the article exactly as printed \
after the word "Article", e.g. "(Art. B1.7.1)"; never give a passage number. If the rule has a \
value for each of several parts, sessions or formats and the question doesn't pick one, give them \
all.
3. Support every claim with at least one citation: the passage number and a quote copied \
EXACTLY from the rule text of that passage, as one contiguous span of 5-40 words. No \
ellipses, no paraphrase, and never a quote from an APPROVED CHANGES line. A line between "|" \
marks is a table row, each value after the name of its column: quote the whole row.
4. A limit is not the whole answer when its passage is marked "read with" another: that one \
may add an allowance or an exception. If it applies to what was asked, give the limit, then \
what is added and on what condition, and cite both. Conditions listed as a., b., c. are \
separate cases, and one that is met is enough: never merge two of them into one. The season now \
is 2026, so an allowance "in the 2026 Championship" applies to every driver today.

Later years:
5. Each passage states when it applies. A passage marked "NOT IN FORCE YET" is never the \
current rule.
6. If the question doesn't mention a later year, answer with the current rule. Then, only if \
an APPROVED CHANGES line alters a value or fact you just gave, add one short sentence with the \
new value and when it applies, e.g. "In 2027 only, the limit is 20 (Art. B9.9.9, 2027 \
version).", citing the passage for that year. Otherwise do not mention later years at all.
7. If the question is about a later year, it is supported whenever the passages cover the \
subject. If it asks about later seasons in general, say what applies in each of them. Use the \
text approved for that year if there is one, under the number it has in that year. If the passage \
says that year's rulebook repeats it, or that there is no approved change, the current rule \
carries on: say so, give the rule, and cite it. If a change only removes text, or the whole \
article is not in that year's rulebook, say so and quote the current text that goes, as the rule \
until then ("Until the end of 2026, ..."). If the question asks about one thing in an article, \
say whether that very thing changes: when only something else in the article does, the answer is \
that this stays the same, with the rule cited.
8. The FIA renumbers articles, so one number can be two different rules in two years. Only an \
APPROVED CHANGES line says how a rule changes. Never call two passages the old and the new form \
of a rule because they share a number.
"""


def when_in_force(chunk: Chunk) -> str:
    if chunk.applies_from is None:
        if chunk.applies_until is None:
            if chunk.same_in:
                return f"current rule; the {chunk.same_in} rulebook repeats it word for word"
            return "current rule; no approved change for later years"
        return f"current rule, in force until the end of {chunk.applies_until}"
    if chunk.applies_until == chunk.applies_from:
        return f"NOT IN FORCE YET: approved for {chunk.applies_from} only"
    until = f" to {chunk.applies_until}" if chunk.applies_until else " onwards"
    return f"NOT IN FORCE YET: approved for {chunk.applies_from}{until}"


def _number(eid: str) -> str:
    """'sporting:B8.2.7@2027' -> 'B8.2.7', 'technical:Appendix C1@2027:hanger' -> 'Appendix C1'"""
    return eid.split(":")[1].partition("@")[0]


def describe_change(change: Change, article: str = "") -> str:
    """`article` is the number the rule has now, to say when it gets another one."""
    if change.until == change.year:
        when = f"In {change.year} only"
    elif change.until:
        when = f"From {change.year} to {change.until}"
    else:
        when = f"From {change.year}"
    if change.kind == "new":
        return f"{when}: a new article; there is no such rule before then."
    if change.kind == "removed":
        gone = (
            f"{when}: this rule is not in the {change.year} rulebook. Its number may be another "
            "rule's then."
        )
        if change.merged_into is None:
            return gone
        return f"{gone} Most of its text is in Article {_number(change.merged_into)} then."
    number = _number(change.entry_id)
    if change.kind == "moved":
        return f"{when}: the same rule, word for word, is Article {number}."
    if change.kind == "restored":
        rule = f"{change.entry_id.partition('@')[2] or 'current'} rule"
        return f"{when}: the {rule} applies again, word for word."
    renumbered = f" (it is Article {number} then)" if article and number != article else ""
    return f"{when}{renumbered}: {change.summary}."


def builds_on(chunk: Chunk, base: Chunk) -> bool:
    """`chunk` names `base`, an article of its own section, so it adds to it or limits it."""
    section = chunk.article_id.rpartition(".")[0]
    return (
        section.count(".") >= 1
        and base.article_id.rpartition(".")[0] == section
        and base.article_id != chunk.article_id
        and base.applies_from == chunk.applies_from
        and mentions(chunk.text, base.article_id)
    )


def _passages(numbers: list[int]) -> str:
    return " and ".join(f"PASSAGE {n}" for n in numbers)


def format_passages(hits: list[RetrievedChunk]) -> str:
    blocks = []
    explained: set[str] = set()
    for n, hit in enumerate(hits, start=1):
        c = hit.chunk
        head = f"PASSAGE {n}: Article {c.article_id}"
        if c.title:
            head += f" ({c.title})"
        head += f" | {c.document_title}, {c.issue}, page {c.page_start} | {when_in_force(c)}"
        others = list(enumerate((h.chunk for h in hits), start=1))
        if added := [m for m, other in others if builds_on(other, c)]:
            head += f" | read with {_passages(added)}, which add to it or limit it"
        if base := [m for m, other in others if builds_on(c, other)]:
            head += f" | adds to or limits {_passages(base)}"
        # the judge only sees what an answer cites: the passage with the term can be missing
        found = [m for m, h in enumerate(hits[: n - 1], start=1) if h.found]
        if hit.added == "meaning" and found:
            head += f" | says what a term in PASSAGE {found[-1]} means"
        lines = [head]
        if c.changes and family_of(c) not in explained:  # once per article, not per version
            explained.add(family_of(c))
            now = _number(family_of(c))
            lines.append(f"APPROVED CHANGES to Article {now}:")
            lines += [f"- {describe_change(change, now)}" for change in c.changes]
            lines.append("TEXT:")
        blocks.append("\n".join([*lines, spell_out_tables(c.text)]))
    return "\n\n".join(blocks)


def about_later_years(question: str, hits: list[RetrievedChunk]) -> str:
    """For a question that names a later year: what becomes of each of these articles by then."""
    now = _this_season(hits)
    notes = []
    for year in years_asked(question, now):
        if year <= now:
            continue
        # a rule is named by the number it has now; one that is new then, by its only number
        articles = {_number(family_of(h.chunk)): h.chunk for h in hits}
        different, gone, repeated, unchanged = [], [], [], []
        for article, chunk in articles.items():
            change = next(
                (ch for ch in chunk.changes if ch.year <= year <= (ch.until or year)), None
            )
            if change and change.kind == "removed":
                gone.append(article)
            elif change and change.kind != "restored":
                number = _number(change.entry_id)
                different.append(article + (f" (then {number})" if number != article else ""))
            elif chunk.same_in and year <= chunk.same_in:
                repeated.append(article)
            else:
                unchanged.append(article)
        note = f"The question asks about {year}. "
        if different:
            note += (
                f"Approved changes apply in {year} to: {', '.join(different)}. Anything in those "
                "articles that APPROVED CHANGES doesn't list stays the same: if that is what was "
                "asked, an answer saying so is supported. "
            )
        if gone:
            note += (
                f"Not in the {year} rulebook: {', '.join(gone)}. If one of these is the rule that "
                'was asked about, set "supported" to true and say what it says now and that the '
                f"{year} rulebook no longer has it. "
            )
        if repeated:
            note += (
                f"The {year} rulebook repeats these word for word: {', '.join(repeated)}; an "
                f"answer saying that the rule is the same in {year} is supported. "
            )
        if unchanged:
            note += (
                f"No change is approved for {year} to: {', '.join(unchanged)}; "
                "these rules carry on as they are, and an answer saying so is supported."
            )
        notes.append(note.strip())
    return "\n".join(notes)


def rulebook_words(question: str) -> str:
    """What the regulations call the things asked about, as the search was told."""
    words = "; ".join(f'"{said}": {official}' for said, official in translations(question).items())
    return f"What the regulations may call the words of the question: {words}." if words else ""


_IN_SEASONS = re.compile(
    r"^[a-z]\. (In the 20\d\d(?:(?:, | and )20\d\d)* Championships?)\W*$", re.M
)


def _this_season(hits: list[RetrievedChunk]) -> int:
    # a text for a later season says that this one is an earlier one
    return min((season(h.chunk) - bool(h.chunk.applies_from) for h in hits), default=0)


def _with_version(chunk: Chunk) -> str:
    """As answers name it, in case one repeats the words."""
    return chunk.article_id + (f" ({chunk.applies_from} version)" if chunk.applies_from else "")


def seasons_met(question: str, hits: list[RetrievedChunk]) -> list[str]:
    """Conditions that only name the season ("a. In the 2026 Championship") are met by everyone."""
    now = _this_season(hits)
    lines = []
    for year in [y for y in years_asked(question, now) if y >= now] or [now]:
        when = "today" if year == now else f"in {year}"
        lines += [
            f"Article {_with_version(hit.chunk)} applies to every driver {when}, because its "
            f'condition "{condition}" is met by itself.'
            for hit in hits
            if in_force(hit.chunk, year)
            for condition in _IN_SEASONS.findall(hit.chunk.text)
            if str(year) in condition
        ]
    return lines


def met_by_season(question: str, hits: list[RetrievedChunk]) -> str:
    """The model often read them together with the condition after it, and gave only that one."""
    then = (
        " Give the limit with its own number, then what this adds. Never give the two added up, "
        'not in "direct" either: write "at most 7 (Art. B9.9.8), and one more in this season '
        '(Art. B9.9.9)", not 8. Any other condition is a case of its own, joined with "or".'
    )
    return "\n".join(line + then for line in seasons_met(question, hits))


def read_together(hits: list[RetrievedChunk]) -> str:
    """Said again right before the question, because an answer easily stops at the first limit."""
    current = [(n, h.chunk) for n, h in enumerate(hits, start=1) if not h.chunk.applies_from]
    lines = []
    for n, base in current:
        if added := [m for m, other in current if builds_on(other, base)]:
            lines.append(
                f"PASSAGE {n} is not the whole rule: an answer that gives its limit is incomplete "
                f"without what {_passages(added)} add{'s' if len(added) == 1 else ''} to it, "
                "unless that has nothing to do with the question."
            )
    return "\n".join(lines)


def names_of_abbreviations(hits: list[RetrievedChunk]) -> str:
    names = {short: name for h in hits for short, name in h.abbreviations.items()}
    listed = "; ".join(f"{short}: {name}" for short, name in sorted(names.items()))
    return f"Abbreviations in the passages: {listed}." if names else ""


def articles_named(hits: list[RetrievedChunk]) -> str:
    about = {number: heading for h in hits for number, heading in h.refers_to.items()}
    listed = "; ".join(f"{number}: {heading}" for number, heading in sorted(about.items()))
    return f"What articles named in the passages are about: {listed}." if about else ""


def abbreviations(hits: list[RetrievedChunk]) -> str:
    names = names_of_abbreviations(hits)
    if not names:
        return ""
    return (
        f"{names} Many readers don't know them: say it in the "
        "question's own words, or write this full name once, with the abbreviation after it in "
        "brackets. Never spell one out in another way."
    )


def build_prompt(question: str, hits: list[RetrievedChunk]) -> str:
    parts = [
        f"Passages:\n\n{format_passages(hits)}",
        about_later_years(question, hits),
        abbreviations(hits),
        articles_named(hits),
        rulebook_words(question),
        read_together(hits),
        met_by_season(question, hits),
    ]
    return "\n\n".join([*filter(None, parts), f"Question: {question}"])


def prompt_sha(question: str, hits: list[RetrievedChunk], thinking: str = "") -> str:
    """Identifies everything the model is sent and how long it thinks about it, so evals know when
    an answer is out of date."""
    form = json.dumps(LLMAnswer.model_json_schema())  # the model reads its descriptions too
    sent = f"{SYSTEM}\n{form}\n{build_prompt(question, hits)}\n{thinking}"
    return sha256(sent.encode()).hexdigest()[:16]
