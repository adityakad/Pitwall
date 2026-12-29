"""What people call the usual incidents -> the rule on it, found by its own words.

Someone tells what they saw: a driver blocked another in qualifying, cut the chicane, jumped the
start. The rule on blocking speaks of who "unnecessarily impedes another driver", and a search for
"blocked in qualifying" finds the rules on qualifying instead. For the usual incidents, the rule is
looked up by a phrase of its own text, whatever number it has this season. A test checks that every
phrase still stands in the rulebook.
"""

import re
from collections.abc import Iterable

from pitwall.answer.verify import normalise
from pitwall.ingest.models import Chunk

# everyday words (regex, matched on whole words) -> words of the rule about it
USUAL: tuple[tuple[str, str], ...] = (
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
    (
        r"cut(?:s|ting)? (?:a |the |across the )?(?:chicane|corner)|short ?cuts?|"
        r"(?:off|leaves?|left|leaving) (?:the )?track|runs? wide|ran wide|track limits|"
        r"white lines?",
        "without gaining any lasting advantage",
    ),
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

_RULES = tuple(
    (re.compile(rf"(?<![\w-])(?:{said})(?![\w-])", re.IGNORECASE), phrase) for said, phrase in USUAL
)


def phrases_for(incident: str) -> list[str]:
    """What the rules on the usual incidents in this description say, one phrase for each."""
    return [phrase for rule, phrase in _RULES if rule.search(incident)]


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
