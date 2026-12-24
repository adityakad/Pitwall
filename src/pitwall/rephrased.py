"""Whether two questions ask the same thing in other words.

The usual way is to compare embeddings and call two questions the same above some similarity. That
fails here: "When does the pit exit open before the race?" and "When does the pit exit close before
the race?" are more alike (0.97) than most real rephrasings (see `make eval-rephrased`).

So the words decide. Each question is reduced to what it asks for: question phrasing goes, words
for the same thing become one ("weight", "how heavy", "mass"), and what is left has to be equal.
A word this doesn't know always counts as a difference. It misses many rephrasings, which costs
one call to the model; it is built not to mix two questions up, which would cost a wrong answer.
"""

import re
from collections.abc import Mapping
from typing import NamedTuple

from pitwall.answer.verify import normalise
from pitwall.retrieval.bm25 import stem
from pitwall.retrieval.seasons import years_asked

# Phrases for the same thing -> one name for it. What stands first is taken first.
_SAME: tuple[tuple[str, str], ...] = (
    # longer names that hold shorter ones
    (r"(?:power unit|pu|engine) (?:manufacturers?|makers?|suppliers?)", "MANUFACTURER"),
    (r"power units?|pu'?s?", "UNIT"),
    (r"licen[cs]e points|penalty points", "PENALTY_POINTS"),
    (r"race bans?|drivers? (?:is |are |gets? )?(?:banned|suspended)", "RACE_BAN"),
    (r"(?:cost|budget|spending) (?:caps?|limits?)", "COST_CAP"),
    (r"how much(?= (?:can|may) .*\bspend\b)", "COST_CAP"),
    (r"(?:false|jump(?:ed)?) starts?", "FALSE_START"),
    (r"(?:go(?:es|ing)?|run(?:s|ning)?) off (?:the )?track|(?:leav(?:e|es|ing)|left) the track"
     r"|track limits", "OFF_TRACK"),
    (r"(?:drag reduction system|drs)", "DRS"),
    (r"(?:reconnaissance|recon) laps?", "RECON_LAP"),
    # what is asked for
    (r"how early|how long before|(?:at )?what time|what (?:are|is) the hours?|when", "WHEN"),
    (r"(?:what|which) materials?|what(?= .*\bmade (?:of|from|out of)\b)|materials?", "MATERIAL"),
    (r"(?:counts?|counted) (?:towards?|in|against)|included in|part of", "PART_OF"),
    (r"how (?:big|large)|size", "SIZE"),
    (r"how far apart|(?:how much )?(?:space|distance|gap|room)(?: is there)? between", "GAP"),
    (r"pick|choose|select", "CHOOSE"),
    (r"decides?|determines?|sets(?! of)", "DECIDE"),
    (r"knocked out|eliminated|knock-?out", "ELIMINATED"),
    (r"(?:enter|com(?:e|es|ing) into|go(?:es|ing)? into|driv(?:e|es|ing) into)(?:s|ed|ing)?"
     r"|entry", "ENTER"),
    (r"what counts as|(?:considered|counts?|counted|classed)(?: to have| to be| as)?", "DEFINE"),
    (r"(?:which|what) (?:drivers?|cars?|teams?)|who", "WHO"),
    (r"how many (?:days|weeks|hours|minutes)(?= .*\blasts?\b)", "LENGTH"),
    (r"how (?:many (?:kilomet(?:re|er)s|kms?)|long|far)|length|distance|duration", "LENGTH"),
    (r"how heavy|how much(?= .*\bweigh)|weigh[st]?|weights?|mass", "MASS"),
    (r"how many (?:cc|litres|liters)|cubic capacity|capacity|displacement", "CAPACITY"),
    (r"how (?:fast|quick(?:ly)?)|speeds?", "SPEED"),
    (r"how thick|thickness", "THICKNESS"),
    (r"how wide|width", "WIDTH"),
    (r"how (?:high|tall)|height", "HEIGHT"),
    (r"how (?:powerful|much power)|power(?! steering)", "POWER"),
    (r"how many|(?:the )?number of", "COUNT"),
    (r"how much|amounts?", "AMOUNT"),
    (r"at least|minimum|min|least|smallest|lowest|shortest", "MIN"),
    (r"at most|up to|maximum|max|most|largest|highest|longest|limits?", "MAX"),
    # what may and what must be
    (r"not allowed|not permitted|forbidden|prohibited|banned|illegal", "BANNED"),
    (r"can|could|may|allowed|permitted|legal|able", "MAY"),
    (r"(?:have|has|had|need|needs|required|obliged) to|must|needs?|required|mandatory"
     r"|compulsory", "MUST"),
    # the event
    (r"sprint qualifying|sprint shootout", "SPRINT_QUALIFYING"),
    (r"(?:sprint|alternative)(?: format)? (?:weekends?|competitions?)", "SPRINT_WEEKEND"),
    (r"(?:standard|normal|regular)(?: format)? (?:weekends?|competitions?)", "NORMAL_WEEKEND"),
    (r"sprints?(?: races?| sessions?)?", "SPRINT"),
    (r"(?:normal |standard )?(?:grands? prix|gps?|races?)", "RACE"),
    (r"virtual safety cars?|vsc", "VSC"),
    (r"safety cars?|sc", "SC"),
    (r"formation laps?", "FORMATION_LAP"),
    (r"pit ?lane exits?|pit exits?", "PIT_EXIT"),
    (r"pit ?lanes?|pits", "PIT_LANE"),
    (r"circuits?|tracks?", "TRACK"),
    (r"(?:grid|starting) (?:drops?|penalt(?:y|ies))", "GRID_PENALTY"),
    (r"punish(?:ments?|ed)?|sanctions?|penalty|penalties", "PENALTY"),
    (r"overtak(?:e|es|en|ing)|pass(?:es|ed|ing)?", "OVERTAKE"),
    (r"refuel(?:l?ed|l?ing)?|add(?:ed|ing)? fuel|fuel (?:be )?added", "REFUEL"),
    (r"winners?|wins?|winning|won|(?:finish(?:es|ing)? )?first place|finish(?:es|ing)? first",
     "WIN"),
    # the car
    (r"internal combustion engines?|combustion engines?|ice'?s?|engines?", "ENGINE"),
    (r"electric motors?|mgu-?k'?s?", "MGU_K"),
    (r"turbos?|turbochargers?", "TURBO"),
    (r"(?:motor octane|mon)(?: numbers?)?", "MOTOR_OCTANE"),
    (r"(?:research )?octane(?: numbers?| ratings?)?(?: range)?|ron", "OCTANE"),
    (r"gearbox(?:es)?", "GEARBOX"),
    (r"compounds?|specifications?|specs?", "KIND"),
    (r"inters?|intermediates?(?: tyres?)?", "INTERMEDIATE"),
    (r"recover(?:s|ed|y|ing)?|harvest(?:s|ed|ing)?|regenerat(?:e|ed|ion)", "RECOVER"),
    # people and money
    (r"personnel|staff|people", "STAFF"),
    (r"teams?|competitors?", "TEAM"),
    (r"salar(?:y|ies)|wages?", "SALARY"),
    (r"(?:summer|august) (?:shut ?down|break|holiday)(?: shut ?down)?", "SUMMER_SHUTDOWN"),
    # "in a season" is how the rules count anyway
    (r"(?:in|over|per|during|for) (?:a|an|the|one)? ?(?:whole )?(?:seasons?|years?|champion"
     r"ships?)|(?:a|per) (?:seasons?|years?)", ""),
)  # fmt: skip
_PATTERN = re.compile(
    "|".join(rf"(?P<g{i}>(?<![\w-])(?:{words})(?![\w-]))" for i, (words, _) in enumerate(_SAME))
)
_NUMBERS = {
    word: str(n)
    for n, word in enumerate("one two three four five six seven eight nine ten".split(), start=1)  # noqa: SIM905
}
# Words that only make it a question, or that every question here could have.
_PHRASING = frozenset(
    """
    a an the of in on at for to by from with during per each every is are was were be been being
    do does did will would should have has had having there it its they their them he his she her
    this that these those what which if while any some you your i me my we our and s
    mean means meaning f1 formula rule rules regulation regulations
    """.split()  # noqa: SIM905
)
_ASKS_YES_OR_NO = re.compile(
    r"(?:is|are|was|were|do|does|did|can|could|may|must|will|would|should|has|have)\b"
)
_INTERROGATIVE = re.compile(r"\b(?:what|which|who|when|where|why|how)\b")
_SIZES = frozenset(
    {"COUNT", "AMOUNT", "LENGTH", "MASS", "SPEED", "THICKNESS", "WIDTH", "HEIGHT", "SIZE"}
)
# A question may have these or leave them out, and still ask the same: verbs that say nothing
# about the rule, and what the rules are about anyway.
_IDLE = frozenset(
    "use run go bring get take make made give receiv score earn wear period tyre differ".split()  # noqa: SIM905
)
_WHOSE = frozenset({"car", "driver", "TEAM"})
# What every other question has too: not enough to tell what one is about.
_COMMON = frozenset("COUNT AMOUNT MIN MAX MAY MUST WHEN WHO YES_OR_NO".split())  # noqa: SIM905
_UNSAID = frozenset({"COUNT", "AMOUNT", "MUST", "MAY"})  # "points for a race win"
_IN_YEAR = re.compile(
    r"(?:\b(?:in|for|from|by|during) )?(?:the )?"
    r"\b(?:20[2-9]\d(?: season| championship)?|next (?:year|season|championship))\b"
)
_WORD = re.compile(r"[a-f]\d+(?:\.\d+)+|[A-Z][A-Z_]+|[a-z0-9]+(?:\.\d+)?")


class Meaning(NamedTuple):
    words: frozenset[str]
    years: tuple[int, ...]
    keywords: bool = False  # not a sentence: "pit lane speed limit"


def meaning(question: str, now: int) -> Meaning:
    """What a question asks for. `now`: the season it is about unless it says otherwise."""
    text = normalise(question).strip(" ?.!")
    years = tuple(years_asked(text, now)) or (now,)
    text = _IN_YEAR.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    yes_or_no = bool(_ASKS_YES_OR_NO.match(text))
    keywords = not yes_or_no and not _INTERROGATIVE.search(text)
    text = _PATTERN.sub(lambda m: f" {_SAME[int(m.lastgroup[1:])][1]} ", text)
    words = {
        w if w.isupper() else _NUMBERS.get(w) or (w if w[-1].isdigit() else stem(w))
        for w in _WORD.findall(text)
        if w not in _PHRASING
    }
    if yes_or_no:
        words.add("YES_OR_NO")
    else:
        if "MAY" in words and words & _SIZES:  # "how many may a driver use" asks for the most
            words.add("MAX")
        if words & {"MIN", "MAX"}:  # "the longest that is allowed"
            words -= {"MAY", "MUST"}
        if "COST_CAP" in words:  # it is an amount, and a limit
            words -= {"AMOUNT", "MAX", "MAY", "spend", "under"}
        if "POWER" in words:  # how powerful something is, is how powerful it can be
            words.discard("MAX")
        if "MATERIAL" in words:
            words.discard("MUST")
        if "LENGTH" in words:
            words.discard("last")
        if "wheelbas" in words:  # it is a length
            words.discard("LENGTH")
    return Meaning(frozenset(words), years, keywords)


def same(a: Meaning, b: Meaning) -> bool:
    if a.years != b.years:
        return False
    if a.words == b.words:
        return len(a.words) >= 2
    differ = (a.words ^ b.words) - _IDLE - _WHOSE
    if a.keywords != b.keywords:
        differ -= _UNSAID
    # One may leave out whose rule it is, but a car's isn't a driver's.
    whose, other = a.words & _WHOSE, b.words & _WHOSE
    if differ or not (whose <= other or other <= whose):
        return False
    # "The minimum mass" could be anybody's: leaving out the driver takes more words in common.
    shared = (a.words & b.words) - _IDLE
    if whose == other and len(shared) >= 3:
        return True
    about = shared - _WHOSE - _COMMON
    return len(whose ^ other) <= 1 and len(about) >= (1 if (whose ^ other) <= {"car"} else 2)


def find(question: str, known: Mapping[str, Meaning], now: int) -> list[str]:
    """The known questions that ask the same, those in the same words first."""
    asked = meaning(question, now)
    alike = [key for key, other in known.items() if same(asked, other)]
    return sorted(alike, key=lambda key: known[key].words != asked.words)
