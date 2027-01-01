"""Prompt for grounded, cited answers."""

import json
import re
from collections.abc import Collection
from hashlib import sha256
from itertools import pairwise

from pitwall.answer.context import mentions
from pitwall.answer.incidents import (
    asks_to_give_it_back,
    phrases_asked_about,
    place_gained_off_track,
    session_asked_about,
)
from pitwall.answer.models import LLMAnswer
from pitwall.answer.penalties import general_list, penalties_in
from pitwall.answer.verify import normalise
from pitwall.ingest.changes import current_season, family_of, season
from pitwall.ingest.chunker import cells, is_table_rule, spell_out_tables
from pitwall.ingest.models import Change, Chunk
from pitwall.retrieval.base import RetrievedChunk
from pitwall.retrieval.glossary import translations
from pitwall.retrieval.seasons import asks_about_the_past, in_force, years_asked

_SYSTEM = """\
You answer questions about the FIA Formula 1 Regulations (general, sporting, technical, \
financial and operational): those in force in {now}, and those already approved for later \
seasons.{past} \
You use ONLY the passages provided. You are precise and never use outside knowledge.

Start with "notes": the passages that bear on the question and what each one contributes. For a \
passage that adds to another, write what it adds, on what condition, and whether that condition \
is met today, in the {now} season.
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
is {now}, so an allowance "in the {now} Championship" applies to every driver today.

Later years:
5. Each passage states when it applies. A passage marked "NOT IN FORCE YET" is never the \
current rule.
6. If the question doesn't mention a later year, answer with the current rule. Then, only if \
an APPROVED CHANGES line alters a value or fact you just gave, add one short sentence with the \
new value and when it applies as that line says it, e.g. "From {next}, the limit is 20 \
(Art. B9.9.9, {next} version).", citing the passage for that year. Otherwise do not mention \
later years at all.
7. If the question is about a later year, it is supported whenever the passages cover the \
subject. If it asks about later seasons in general, say what applies in each of them. Use the \
text approved for that year if there is one, under the number it has in that year. If the passage \
says that year's rulebook repeats it, or that there is no approved change, the current rule \
carries on: say so, give the rule, and cite it. If a change only removes text, or the whole \
article is not in that year's rulebook, say so and quote the current text that goes, as the rule \
until then ("Until the end of {now}, ..."). If the question asks about one thing in an article, \
say whether that very thing changes: when only something else in the article does, the answer is \
that this stays the same, with the rule cited.
8. The FIA renumbers articles, so one number can be two different rules in two years. Only an \
APPROVED CHANGES line says how a rule changes. Never call two passages the old and the new form \
of a rule because they share a number.
"""

_PAST = """
Earlier seasons:
9. A passage marked "NO LONGER IN FORCE" is the rule of an earlier season. It is never the \
current rule, and never a limit that applies today. Use it if the question asks about that \
season: then answer with the rule it had, under the number it had, and say the year ("In \
{before}, the limit was 20 (Art. B9.9.9, {before} version)."). Use it also if the question asks \
what has changed: "WHAT CHANGED" lines say exactly that, and if a rule is the same word for word \
as in {before}, say that it didn't change. If only such a passage has the rule that was asked \
about, say that the rule ended with the {before} season, and what it said. Otherwise don't \
mention earlier seasons at all.
"""


def system_prompt(now: int, before: int | None = None) -> str:
    """`now`: the season in force. `before`: the earlier one whose rules are here as well."""
    past = f" You are also given some rules of {before}, which have ended." if before else ""
    text = _SYSTEM.format(now=now, next=now + 1, past=past)
    return text + (_PAST.format(before=before) if before else "")


SYSTEM = system_prompt(2026)


def when_in_force(chunk: Chunk) -> str:
    if chunk.past:
        again = [c.year for c in chunk.changes if c.kind == "restored"]
        returns = f", and again from {again[0]}" if again else ""
        return f"NO LONGER IN FORCE: the rule in {chunk.applies_until}{returns}"
    if chunk.applies_from is None:
        was = ""
        if chunk.same_in:
            if chunk.same_in > (now := current_season([chunk])):
                if chunk.applies_until is None:
                    return f"current rule; the {chunk.same_in} rulebook repeats it word for word"
            elif chunk.same_in < now:
                was = f", word for word the same as in {chunk.same_in}"
        elif new := [c.year for c in chunk.changes if c.kind == "new"]:
            was = f", new in {new[0]}"
        if chunk.applies_until is None:
            return f"current rule{was}; no approved change for later years"
        return f"current rule{was}, in force until the end of {chunk.applies_until}"
    if chunk.applies_until == chunk.applies_from:
        return f"NOT IN FORCE YET: approved for {chunk.applies_from} only"
    until = f" to {chunk.applies_until}" if chunk.applies_until else " onwards"
    return f"NOT IN FORCE YET: approved for {chunk.applies_from}{until}"


def _number(eid: str) -> str:
    """'sporting:B8.2.7@2027' -> 'B8.2.7', 'technical:Appendix C1@2027:hanger' -> 'Appendix C1'"""
    return eid.split(":")[1].partition("@")[0]


def _entry_now(chunk: Chunk, now: int) -> str:
    """The rule as it is this season, whatever season the text is from."""
    done = [c for c in chunk.changes if c.year <= now]
    return done[-1].entry_id if done else family_of(chunk)


def describe_past_change(change: Change, before: str = "") -> str:
    """What this season made of a rule. `before`: the number it had."""
    number, year = _number(change.entry_id), change.year
    if change.kind == "new":
        return f"New in {year}: there was no such rule before."
    if change.kind == "removed":
        gone = f"The {year} rulebook no longer has this rule. Its number may be another rule's now."
        into = change.merged_into and _number(change.merged_into)
        return f"{gone} Most of its text is in Article {into} now." if into else gone
    if change.kind == "moved":
        return f"Since {year}: the same rule, word for word; it was Article {before} before."
    renumbered = f" (it was Article {before} before)" if before not in ("", number) else ""
    summary = change.summary
    for now, then in (
        ("becomes “", "became “"),
        ("is removed", "was removed"),
        ("is added", "was added"),
    ):
        summary = summary.replace(f"” {now}", f"” {then}")
    return f"Since {year}{renumbered}: {summary}."


def describe_change(change: Change, article: str = "", current: str | None = None) -> str:
    """`article` is the number the rule has now, to say when it gets another one. `current`: its
    entry now, to tell an earlier season's rule that comes back from this season's."""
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
        if current and change.entry_id != current:
            return f"{when}: {change.summary}. This goes back to an earlier rule."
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
    now = current_season([h.chunk for h in hits])
    ended = {family_of(h.chunk) for h in hits if h.chunk.past}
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
            entry, before = _entry_now(c, now), _number(family_of(c))
            done = [ch for ch in c.changes if ch.year <= now]
            if done and family_of(c) in ended:
                lines.append(f"WHAT CHANGED in Article {_number(entry)}:")
                lines += [f"- {describe_past_change(change, before)}" for change in done]
            if later := [ch for ch in c.changes if ch.year > now]:
                lines.append(f"APPROVED CHANGES to Article {_number(entry)}:")
                lines += [f"- {describe_change(ch, _number(entry), entry)}" for ch in later]
            if len(lines) > 1:
                lines.append("TEXT:")
        blocks.append("\n".join([*lines, spell_out_tables(c.text)]))
    return "\n\n".join(blocks)


def about_later_years(question: str, hits: list[RetrievedChunk]) -> str:
    """For a question that names a later year: what becomes of each of these articles by then."""
    now = current_season([h.chunk for h in hits])
    notes = []
    for year in years_asked(question, now):
        if year <= now:
            continue
        # a rule is named by the number it has now; one that is new then, by its only number
        articles = {_number(_entry_now(h.chunk, now)): h.chunk for h in hits if not _over(h, now)}
        different, gone, repeated, unchanged = [], [], [], []
        for article, chunk in articles.items():
            change = next(
                (ch for ch in chunk.changes if now < ch.year <= year <= (ch.until or year)), None
            )
            if change and change.kind == "removed":
                gone.append(article)
            elif change and (
                change.kind != "restored" or change.entry_id != _entry_now(chunk, now)
            ):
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


def _over(hit: RetrievedChunk, now: int) -> bool:
    """The rule itself has ended, not just this text of it."""
    return any(ch.kind == "removed" and ch.year <= now for ch in hit.chunk.changes)


def about_the_season_before(question: str, hits: list[RetrievedChunk]) -> str:
    """For a question about an earlier season, or about what is different now: which of these
    articles changed, and which stayed as they were."""
    now = current_season([h.chunk for h in hits])
    before = max((h.chunk.applies_until or 0 for h in hits if h.chunk.past), default=0)
    before = before or min((season(h.chunk) for h in hits), default=now)
    if before >= now:
        return ""
    if not asks_about_the_past(question, now):
        if over := {_number(family_of(h.chunk)): None for h in hits if _over(h, now)}:
            return (
                f"Rules that ended with {before}: {', '.join(over)}. If one of these is the rule "
                'that was asked about, set "supported" to true, and say what it said until then '
                f"and that the {now} rulebook no longer has it. "
            ).strip()
        return ""
    articles = {family_of(h.chunk): h for h in hits}
    different, gone, new, same = [], [], [], []
    to_come = {family_of(h.chunk) for h in hits if h.chunk.applies_from and not h.chunk.past}
    to_come -= {family_of(h.chunk) for h in hits if h.chunk.past or not h.chunk.applies_from}
    for family, hit in articles.items():
        if family in to_come:
            continue
        done = [ch for ch in hit.chunk.changes if ch.year <= now]
        article, number = _number(_entry_now(hit.chunk, now)), _number(family)
        if _over(hit, now):
            gone.append(number)
        elif not done or done[-1].kind == "moved":
            same.append(article + (f" ({number} in {before})" if number != article else ""))
        elif done[-1].kind == "new":
            new.append(article)
        else:
            different.append(article + (f" ({number} in {before})" if number != article else ""))
    if any(year < now for year in years_asked(question, now)):
        note = (
            f"The question asks about {before}, which is over. Say what applied then, from the "
            f"rules of {before} and those that are the same now. "
        )
    else:
        note = (
            f"The question asks what is different in {now} from {before}. What follows was found "
            "by comparing both rulebooks, so an answer saying it is supported. "
        )
    if different:
        note += f"Changed from {before} to {now}: {', '.join(different)}. "
    if gone:
        note += f"In the rules of {before} and no longer in those of {now}: {', '.join(gone)}. "
    if new:
        note += f"New in {now}, so not a rule in {before}: {', '.join(new)}. "
    if same:
        note += f"Word for word the same in both seasons: {', '.join(same)}. "
    return note.strip()


def what_changed(question: str, hits: list[RetrievedChunk]) -> list[str]:
    """For the judge of an answer about what is different now. The answer model read the texts of
    both seasons and what changed between them, but an answer may cite only the one in force."""
    now = current_season([h.chunk for h in hits])
    if not asks_about_the_past(question, now):
        return []
    told = {family_of(h.chunk) for h in hits if h.chunk.past}  # beside their texts
    current = {family_of(h.chunk): h.chunk for h in hits if family_of(h.chunk) not in told}
    return [f"This year is {now}, and last year was {now - 1}."] + [
        f"What changed in Article {_number(_entry_now(chunk, now))}: "
        + describe_past_change(change, _number(family))
        for family, chunk in current.items()
        for change in chunk.changes
        if change.year <= now
    ]


def rulebook_words(question: str) -> str:
    """What the regulations call the things asked about, as the search was told."""
    words = "; ".join(f'"{said}": {official}' for said, official in translations(question).items())
    return f"What the regulations may call the words of the question: {words}." if words else ""


_OPEN = re.compile(r"(?:^|[.!?]\s+)\W*(?:what|which|how|so what)\b", re.IGNORECASE)


def about_the_incident(question: str, hits: list[RetrievedChunk]) -> str:
    """For a question on what follows from something a driver did: which passage has the rule on it
    and, if that names no penalty, which ones say what the stewards can impose."""
    passages = [(n, hit.chunk) for n, hit in enumerate(hits, start=1)]
    rules = {}
    for phrase in phrases_asked_about(question):
        with_it = [(n, c) for n, c in passages if phrase_in(phrase, c)]
        if with_it:
            rules[phrase] = with_it[0]
    if not rules:
        return ""
    lines = [
        f'PASSAGE {n} has the rule on what the question describes, where it says "{phrase}".'
        for phrase, (n, _) in rules.items()
    ]
    lines.append(place_gained_off_track(question))
    session = session_asked_about(question)
    lists = {
        where: n
        for n, c in reversed(passages)
        if (where := general_list(c)) and session in (None, where)
    }
    if lists and not any(penalties_in(c.text) for _, c in rules.values()):
        choices = " and ".join(
            f"in {where.replace('_', ' ')} those in PASSAGE {n}"
            for where, n in sorted(lists.items(), reverse=True)
        )
        lines.append(
            "That rule names no penalty of its own: the stewards decide. A reader wants to know "
            "four things, in this order: whether it is allowed, what the rule forbids or requires, "
            "what the driver can still do about it if a passage says so, and what it can cost. "
            "For the last, say that "
            f"the stewards can give a penalty and which ones they can choose from, {choices}: "
            "name up to five of them in the answer, the mildest first, each only for the session "
            'whose passage lists it, and never write "the penalties below". Never say that a '
            "certain one follows, and leave out who can appeal. Write "
            '"practice or qualifying" for LTCS and "the race or sprint" for TTCS, '
            "without those letters."
        )
        lines.append(_opening(question, rules))
    return "\n".join(filter(None, lines))


def _opening(question: str, rules: Collection[str]) -> str:
    """How the answer has to begin: with the rule itself, and as what it is. The rule on leaving
    the track forbids keeping a place but orders nothing; the one on blame forbids nothing."""
    kept = "driver may not gain a lasting advantage by leaving the track"
    if place_gained_off_track(question):
        if asks_to_give_it_back(question):
            return (
                "No rule orders it, and none lets the driver keep the place, so answer with "
                f'neither yes nor no. Begin the answer with "A {kept}".'
            )
        if _OPEN.search(question):
            return f'Begin the answer with "That is not allowed: a {kept}".'
    if not _OPEN.search(question):  # a question for yes or no
        return ""
    if all("to blame" in phrase for phrase in rules):
        return (
            'Begin the answer with "The stewards can give a penalty if it is clear that the '
            'driver was wholly or predominantly to blame".'
        )
    return 'Begin the answer with "That is not allowed: " and a sentence on what the rule forbids.'


def phrase_in(phrase: str, chunk: Chunk) -> bool:
    return normalise(phrase) in normalise(chunk.text)


_IN_SEASONS = re.compile(
    r"^[a-z]\. (In the 20\d\d(?:(?:, | and )20\d\d)* Championships?)\W*$", re.M
)


def _with_version(chunk: Chunk) -> str:
    """As answers name it, in case one repeats the words."""
    return chunk.article_id + (f" ({chunk.applies_from} version)" if chunk.applies_from else "")


def conditions_met(question: str, hits: list[RetrievedChunk]) -> list[tuple[Chunk, str, int]]:
    """Conditions that only name the season ("a. In the 2026 Championship") are met by everyone.
    With the rule they are in, and the season asked about."""
    now = current_season([h.chunk for h in hits])
    first = now - any(h.chunk.past for h in hits)
    return [
        (hit.chunk, condition, year)
        for year in [y for y in years_asked(question, now) if y >= first] or [now]
        for hit in hits
        if in_force(hit.chunk, year)
        for condition in _IN_SEASONS.findall(hit.chunk.text)
        if str(year) in condition
    ]


def seasons_met(question: str, hits: list[RetrievedChunk]) -> list[str]:
    now = current_season([h.chunk for h in hits])
    return [
        f"The conditions listed in Article {_with_version(chunk)} are alternatives: one is "
        f"enough. It {'applied' if year < now else 'applies'} to every driver "
        f'{"today" if year == now else f"in {year}"}, because "{condition}" is met by itself.'
        for chunk, condition, year in conditions_met(question, hits)
    ]


def met_by_season(question: str, hits: list[RetrievedChunk]) -> str:
    """The model often read them together with the condition after it, and gave only that one."""
    then = (
        " Give the limit with its own number, then what this adds. Never give the two added up, "
        'not in "direct" either: write "at most 7 (Art. B9.9.8), and one more in this season '
        '(Art. B9.9.9)", not 8. Name the other conditions too, joined with "or".'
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


def about_cases_of_a_column(hits: list[RetrievedChunk]) -> str:
    """A table can have a column for "Standard Format Competition" and one for the "Standard
    Format Competition with ICTT": who asks about a standard weekend has to hear both."""
    notes = []
    for n, hit in enumerate(hits, start=1):
        lines = hit.chunk.text.split("\n")
        for heading, rule in pairwise(lines):
            if not is_table_rule(rule):
                continue
            names = [name for name in cells(heading) if name]
            notes += [
                f'In the table of PASSAGE {n}, "{case}" is a case of "{name}" with a column of its '
                f'own. If the question is about "{name}", also give the value for "{case}" '
                "if it is another one."
                for name in names
                for case in names
                if case.startswith(f"{name} ")
            ]
    return "\n".join(notes)


def build_prompt(question: str, hits: list[RetrievedChunk]) -> str:
    parts = [
        f"Passages:\n\n{format_passages(hits)}",
        about_later_years(question, hits),
        about_the_season_before(question, hits),
        abbreviations(hits),
        articles_named(hits),
        rulebook_words(question),
        about_the_incident(question, hits),
        read_together(hits),
        about_cases_of_a_column(hits),
        met_by_season(question, hits),
    ]
    return "\n\n".join([*filter(None, parts), f"Question: {question}"])


def prompt_sha(
    question: str, hits: list[RetrievedChunk], thinking: str = "", system: str = SYSTEM
) -> str:
    """Identifies everything the model is sent and how long it thinks about it, so evals know when
    an answer is out of date."""
    form = json.dumps(LLMAnswer.model_json_schema())  # the model reads its descriptions too
    sent = f"{system}\n{form}\n{build_prompt(question, hits)}\n{thinking}"
    return sha256(sent.encode()).hexdigest()[:16]
