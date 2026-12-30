"""What people call the usual incidents -> the rule on it, found by its own words.

Someone tells what they saw: a driver blocked another in qualifying, cut the chicane, jumped the
start. The rule on blocking speaks of who "unnecessarily impedes another driver", and a search for
"blocked in qualifying" finds the rules on qualifying instead. For the usual incidents, the rule is
looked up by a phrase of its own text, whatever number it has this season. A test checks that every
phrase still stands in the rulebook.

"Was that legal?" does so for whatever is described. The chat does it for a question about what a
driver did, and what follows from it: "What happens if a driver overtakes off the track?"
"""

import re
from collections.abc import Iterable

from pitwall.answer.penalties import Session
from pitwall.answer.verify import normalise
from pitwall.ingest.models import Chunk

_THE_TRACK = r"(?:the )?(?:(?:actual|proper|race|racing) )?track"
OFF_THE_TRACK = (
    rf"(?:off|outside|beyond|leaves?|left|leaving) (?:of )?{_THE_TRACK}|"
    r"(?:off|outside) (?:of )?the circuit|track limits|white lines?|"
    r"(?:runs?|ran|running|goes|went|going) wide|"
    r"(?:goes|went|slides?|slid|runs?|ran) off (?:at|in|on) (?:the )?"
    r"(?:turn|corner|chicane|hairpin|first|last|exit)|"
    r"cut(?:s|ting)? (?:a |the |across the )?(?:chicane|corner)s?|short ?cuts?"
)

# what drivers do: everyday words (regex, matched on whole words) -> words of the rule about it
DRIVING: tuple[tuple[str, str], ...] = (
    (
        r"block(?:s|ed|ing)?|hold(?:s|ing)? up|held up|in the way|baulk\w*|imped\w+|"
        r"(?:ruin|spoil|wreck)(?:s|ed|ing)? .{0,40}\blaps?",
        "unnecessarily impedes another driver",
    ),
    (
        r"jump\w* (?:the )?start|false start|(?:rolls?|moves?|creeps?|moved|rolled|crept) "
        r".{0,60}\b(?:lights?|start)|(?:lights?|start) .{0,60}\b(?:rolls?|moves?|creeps?|moved)",
        "before the start signal is given by extinguishing all red lights",
    ),
    (OFF_THE_TRACK, "without gaining any lasting advantage"),
    (
        r"unsafe release|let(?:s|ting)? .{0,20}\bgo from|releas\w+ .{0,40}\b(?:pits?|garage|car)|"
        r"(?:leaves|left|leaving) .{0,12}pit ?(?:stop|box)|loose wheel|"
        r"wheel .{0,20}(?:loose|not (?:\w+ )?(?:fastened|tight|on))",
        "must not be released from a garage or Designated Pit Stop Position",
    ),
    (
        r"(?:too fast|speed\w*|\d+ ?km/?h) .{0,30}\bpit ?lane|"
        r"pit ?lane .{0,30}\b(?:too fast|speed\w*|\d+ ?km/?h)",
        "on any driver who exceeds the limit",
    ),
    (
        r"(?:overt(?:akes?|aking|ook)|pass(?:es|ed|ing)?) .{0,60}\bsafety car|"
        r"safety car.{0,60}\b(?:overt(?:akes?|aking|ook)|pass(?:es|ed|ing)?)",
        "no driver may overtake another F1 Car on the track, including the Safety Car",
    ),
    (r"yellow flags?|yellows", "passing through a waved yellow flag marshalling sector"),
    (
        r"crash\w*|collid\w+|collisions?|contact|rammed|(?:cars?|they|wheels?) touch\w*|"
        r"(?:hits?|runs? into|ran into) .{0,20}\b(?:car|driver|rear|back)|"
        r"(?:push\w*|forc\w+|squeez\w+|shov\w+) .{0,30}\b(?:off|wide)",
        "wholly or predominantly to blame",
    ),
)
# and the rest: work on the car, its parts, tyres and weight
USUAL: tuple[tuple[str, str], ...] = (
    *DRIVING,
    (
        r"refuel\w*|(?:puts?|adds?|fills?|pump\w*|tops?) .{0,25}\bfuel",
        "Refuelling is only permitted in",
    ),
    (
        r"(?:after|since|between|night) .{0,20}\bqualifying\b.{0,80}\b(?:chang\w+|fits?|replac\w+|"
        r"swaps?|adjust\w*|new|repairs?|works?)|"
        r"(?:chang\w+|fits?|replac\w+|swaps?|adjust\w*|repairs?|works?)\b.{0,80}\b"
        r"(?:after|since|between) .{0,20}\bqualifying|parc ferm[eé]",
        "no part of the car may be replaced or modified",
    ),
    (
        r"under ?weight|too light|(?:below|under) the .{0,10}weight|minimum weight",
        "disqualified should its weight be less than",
    ),
    (
        r"(?:one|single|same|only) .{0,30}\b(?:type|kind|set|compound|specification)s? of "
        r"(?:\w+ )?tyres?|(?:without|no) (?:a )?pit ?stops?",
        "at least two (2) different specifications of dry-weather tyres",
    ),
    (
        r"(?:more|too many|extra|another|additional) .{0,20}\b(?:engines?|power units?|turbo\w*|"
        r"batter(?:y|ies)|elements?)|(?:engines?|power units?|turbo\w*) .{0,30}\ballow\w*",
        "a grid place penalty will be imposed upon them at the first Competition",
    ),
    (
        r"(?:push\w*|restart\w*|help\w*|assist\w*) .{0,40}\b(?:marshals?|spectators?)|"
        r"marshals? .{0,20}\b(?:push\w*|restart\w*|help\w*|assist\w*)|outside (?:help|assistance)",
        "receives physical assistance will not be permitted",
    ),
    (
        r"(?:push\w*|restart\w*|help\w*|assist\w*) .{0,40}\b(?:marshals?|spectators?)|"
        r"marshals? .{0,20}\b(?:push\w*|restart\w*|help\w*|assist\w*)|outside (?:help|assistance)",
        "receives physical assistance resulting in the F1 Car re-joining",
    ),
    (
        r"red.flag\w*|(?:race|sprint) (?:is|was|has been|had been) (?:stopped|suspended)",
        "F1 Cars may be worked on once they have stopped in the Fast Lane",
    ),
)


def _words(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-])(?:{pattern})(?![\w-])", re.IGNORECASE)


_RULES = tuple((_words(said), phrase) for said, phrase in USUAL)
_OF_DRIVING = frozenset(phrase for _, phrase in DRIVING)


def phrases_for(incident: str) -> list[str]:
    """What the rules on the usual incidents in this description say, one phrase for each."""
    return [phrase for rule, phrase in _RULES if rule.search(incident)]


_WHAT_FOLLOWS = _words(
    r"what (?:happens|happened|would happen|will happen|if)|penal\w+|punish\w*|sanction\w*|"
    r"(?:il)?legal|against the rules|break\w* the rules|allowed to|get away with|"
    r"(?:gives?|giving|hand|hands|handing) .{0,30}\bback|"
    r"(?:can|may|could) (?:a|the|one|any|another) (?:f1 )?(?:driver|car)"
)
_GIVEN_BACK = _words(
    r"(?:have|has|need|needs|must|should|required|obliged)\b.{0,40}\b(?:give|hand|return)"
)


def phrases_asked_about(question: str) -> list[str]:
    """The same for a question to the chat, if it asks what follows from what a driver did, or
    whether that is legal. "What counts as going off the track?" doesn't: search finds that."""
    if not (_WHAT_FOLLOWS.search(question) or asks_to_give_it_back(question)):
        return []
    return [phrase for phrase in phrases_for(question) if phrase in _OF_DRIVING]


def asks_to_give_it_back(question: str) -> bool:
    return bool(_GIVEN_BACK.search(question))


# The rule never says "overtake": it says "lasting advantage".
_A_PLACE = (
    r"overt(?:akes?|aking|ook|aken)|pass(?:es|ed|ing)?|gain(?:s|ed|ing)?|ahead|in front|"
    r"places?|positions?"
)
_PLACE_GAINED = _words(rf"(?:{_A_PLACE})\b.{{0,80}}\b(?:{OFF_THE_TRACK})")
_GAINED_PLACE = _words(rf"(?:{OFF_THE_TRACK})\b.{{0,80}}\b(?:{_A_PLACE})")
_PUSHED_OFF = _words(r"(?:push|forc|squeez|shov|crowd|knock|punt)\w* .{0,40}\b(?:off|wide|outside)")


_QUALIFYING = _words(r"qualifying|quali|practice|fp\d|q\d|fast(?:est)? lap|flying lap|lap times?")
_RACE = _words(r"race|races|sprint|grand prix|start|safety car|first lap|last lap|points|podium")


def session_asked_about(question: str) -> Session | None:
    """Where it happened, as far as the question says. A place is only gained in a race."""
    if _QUALIFYING.search(question):
        return "practice_or_qualifying"
    if _RACE.search(question) or place_gained_off_track(question):
        return "race_or_sprint"
    return None


def place_gained_off_track(text: str) -> str:
    """What gaining a place off the track is in the words of the rule on leaving it."""
    if _PUSHED_OFF.search(text) or not (_PLACE_GAINED.search(text) or _GAINED_PLACE.search(text)):
        return ""
    return (
        "Passing another car while off the track, or re-joining ahead of it, is an advantage "
        "gained by leaving the track. It is a lasting one unless the place is given back, so "
        "keeping the place is against this rule."
    )


def usual_rules(chunks: Iterable[Chunk]) -> dict[str, Chunk]:
    """The rule that each phrase stands in, among the rules of one season."""
    wanted = {phrase: normalise(phrase) for _, phrase in USUAL}
    found: dict[str, Chunk] = {}
    for chunk in chunks:
        if chunk.document != "sporting":
            continue
        text = normalise(chunk.text)
        for phrase, words in wanted.items():
            if phrase not in found and words in text:
                found[phrase] = chunk
    return found
