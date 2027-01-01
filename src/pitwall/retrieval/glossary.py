"""Everyday words -> the regulations' words, added to a question before searching.

People ask what a car weighs, how many engines a driver gets in a season, or what happens on a
sprint weekend. The regulations say Car Mass, Power Unit, Championship and Alternative Format
Competition, so neither word search nor embeddings reliably connect the two. The question keeps
its own words; the rulebook's are appended. The answer model still sees the original question.

A term belongs here if it is common F1 vocabulary and the regulations use another word for it.
"""

import re

from pitwall.retrieval.base import RetrievedChunk, Retriever
from pitwall.tracing import span

# everyday words (regex, matched on whole words) -> words the regulations use
GLOSSARY: tuple[tuple[str, str], ...] = (
    # the event
    (r"season|years?|annual(?:ly)?", "Championship"),
    (r"sprint weekends?", "Alternative Format Competition"),
    (r"(?:race |normal )?weekends?|grands? prix|gps?", "Competition"),
    (r"sprint races?", "Sprint session"),
    (r"practice|fp\d", "free practice session"),
    (r"quali", "Qualifying"),
    (
        r"knocked out|eliminated|knock-?out",
        "eliminated slowest cars prohibited from taking further part",
    ),
    (
        r"how (?:long|far|many (?:km|kilomet(?:re|er)s|miles)) (?:\w+ ){0,3}"
        r"(?:races?|grands? prix|gps?)",
        "Race distance",
    ),
    (r"how long|time limit", "duration"),
    (
        r"(?:space|gap|room) (?:\w+ ){0,3}between|how far apart|spacing|spaced|"
        r"distance between (?:the |two )?cars",
        "separated by metres",
    ),
    (r"called off|cancel(?:led)?", "cancelled postponed"),
    (r"curfew", "Restricted Period"),
    # people
    (r"teams?|constructors?", "Competitor"),
    (r"pit ?crews?|mechanics?|staff|crew", "team personnel Operational Personnel"),
    (
        r"rookies?|young drivers?",
        "driver who has not participated in more than two Championship Races",
    ),
    (
        r"(?:reserve|replacement|substitute|stand-?in) drivers?",
        "additional driver change of driver",
    ),
    (
        r"(?:chang|swap|replac|switch)(?:e|es|ed|ing) (?:\w+ ){0,2}drivers?|"
        r"drivers? (?:\w+ ){0,2}(?:swapped|dropped|sacked)",
        "driver is replaced replacement",
    ),
    (
        r"who (?:will|is going to|gets to|can) drive|driver line-?ups?",
        "drivers nominated change of driver",
    ),
    # on track
    (
        r"off (?:the )?track|track limits|cut(?:ting)? (?:a |the )?corners?",
        "leave the track white lines",
    ),
    (r"(?:warm-?up|parade) laps?", "formation lap"),
    (r"jump(?:ed|ing)? (?:the )?start|false start", "moved before the start signal"),
    (
        r"back(?:s|ed|ing)? up(?! the (?:field|pack|cars))|backwards",
        "reversed",
    ),
    (r"lined? up|starting grid|grid slots?", "grid formation position rows"),
    (r"grid drops?", "drop of grid positions grid penalty"),
    (r"punish(?:ment|ed)?|sanctions?", "penalty"),
    (r"tellings?[- ]off|told off", "reprimand"),
    (r"crash(?:es|ed)?|collisions?", "incident accident"),
    (r"vsc", "Virtual Safety Car"),
    (r"push[- ]to[- ]pass|overtaking (?:mode|button|aid)", "Overtake mode ERS-K"),
    # tyres
    (r"inters?|intermediates?", "Intermediate Tyres"),
    (r"full wets?|wets|rain tyres?|wet tyres?", "Wet-Weather Tyres"),
    (r"slicks?|dry tyres?|softs?|mediums?|hards?", "Dry-Weather Tyres specification"),
    (r"tyre (?:warmers?|blankets?)", "tyre heating devices"),
    # the car
    (r"weighs?|weights?|weighed|heavy|heavier|light(?:er|est)?", "mass"),
    (r"engines?|motors?", "Power Unit engine ICE"),
    (r"pu'?s?", "Power Unit elements engine ICE"),
    (r"electric motors?|hybrid", "MGU-K ERS-K"),
    (r"mgu-?ks?", "MGU-K"),
    (  # its power is limited as that of the ERS-K, in an article that doesn't say MGU-K
        r"(?:electric motor|mgu-?k|ers-?k|hybrid)\b.{0,40}\b(?:power(?:ful)?(?! units?)|kw)|"
        r"(?:power(?:ful)?(?! units?)|kw)\b.{0,40}\b(?:electric motor|mgu-?k|ers-?k|hybrid)",
        "electrical DC power of the ERS-K",
    ),
    (r"batter(?:y|ies)", "Energy Store ES ERS"),
    (r"turbos?", "turbocharger TC"),
    (r"horsepower|bhp|hp|powerful", "power kW"),
    (r"displacement", "cubic capacity"),
    (
        r"regen(?:eration)?|harvest(?:ing|ed)?|energy .{0,20}recover\w*|recover\w* .{0,20}energy",
        "Recharge energy harvested in each lap ERS-K",
    ),
    (r"petrol|gas(?:oline)?", "fuel"),
    (r"octane(?: number| rating)?", "RON MON"),
    (r"refuel(?:led|ling)?", "fuel added to the car"),
    (r"chassis|monocoque|tub", "Survival Cell"),
    (r"halo", "Secondary Roll Structure"),
    (r"roll hoop", "Principal Roll Structure"),
    (r"head ?rest", "Cockpit Padding"),
    (r"seat ?belts?|belts", "safety harness"),
    (r"black box", "Accident Data Recorder"),
    (r"wheel nuts?", "Wheel Fastener"),
    (r"nose ?cone|crash structure", "Front Impact Structure"),
    (
        r"drs|active aero(?:dynamics)?|straight mode",
        "State of Deployment Front Wing Rear Wing",
    ),
    (
        r"(?:open|opens|opened|opening|flatten) (?:\w+ ){0,3}wings?",
        "activate the Driver Adjustable Bodywork",
    ),
    (r"throttle|gas pedal", "accelerator pedal"),
    (r"sparks?|titanium", "Skid plank"),
    (r"drinks?|water bottles?|drinking", "drinking fluid"),
    (
        r"(?:same|identical) for (?:everyone|every team|all(?: teams)?)|"
        r"(?:spec|standard) parts?|standardi[sz]ed",
        "Standard Supply Component SSC",
    ),
    (r"gears", "gear ratios"),
    # the championship
    (r"(?:car|race|racing|driver'?s?|start) numbers?|numbers? \d+", "Competition Numbers"),
    (r"tie[ds]?|level on points|equal points", "Dead heat"),
    (r"race bans?|bann?ed", "Super Licence suspended"),
    # money
    (r"(?:budget|spending) (?:caps?|limits?)", "Cost Cap"),
    (
        r"(?:how (?:much|high|big)|what) (?:is|are|was|will) (?:\w+ ){0,3}"
        r"(?:cost|budget|spending) (?:cap|limit)",
        "amount of the Cost Cap US Dollars",
    ),
    (r"how much (?:\w+ ){0,5}spend", "amount of the Cost Cap US Dollars"),
    (r"over ?spen(?:d(?:s|ing)?|t)", "Overspend Breach"),
    (
        r"charg(?:e|es|ed) (?:\w+ ){0,2}(?:teams?|customers?)|"
        r"(?:price|cost)s? (?:of|for) (?:an? |the )?(?:power units?|engines?)",
        "Power unit maximum supply price",
    ),
    (
        r"(?:counts?|counted|includ\w+|exclud\w+|exempt\w*|part|inside|outside|left out)\b.{0,30}\b"
        r"(?:cost|budget|spending) (?:caps?|limits?)",
        "Excluded Costs must be excluded in calculating Relevant Costs",
    ),
    (r"advert(?:s|ising|isements?)?|marketing", "Marketing Activities"),
    (r"salar(?:y|ies)|wages?|pay|paid", "Consideration"),
    (r"fine[sd]?", "Financial Penalty"),
    # how a case is heard
    (r"biased|(?:has|have|having|with) ties to|friends? (?:of|with)", "conflict of interest"),
    (
        r"(?:made|make|go|goes|become) public|open to the (?:public|press|media)|"
        r"in (?:private|secret)|behind closed doors",
        "publish confidential",
    ),
    # the factory
    (r"(?:summer|winter|factory|august) (?:shut ?down|break|holiday)s?", "Shutdown Period"),
    (r"dynos?|dynamometers?", "Power Unit Test Bench"),
    (r"engine (?:makers?|manufacturers?|suppliers?)", "Power Unit Manufacturer"),
    (
        r"offices?|shar(?:e|es|ed|ing) (?:an? |the |its |their )?(?:building|factory|workspace)",
        "Physical segregation requirements premises working space",
    ),
    # testing and shows
    (r"testing|test days?", "Testing of Current Car TCC"),
    (r"old(?:er)? cars?", "Previous Car TPC"),
    (r"filming days?", "Promotional Event"),
    (r"demo(?: run)?s?|show runs?", "Demonstration Event"),
)

# A term is left out when the question says it is about something else.
UNLESS = {
    "Testing of Current Car TCC": re.compile(r"\b(?:previous|older|old|historic|mule|tpc)\b", re.I),
    # an advert on a car is about what may be on it
    "Marketing Activities": re.compile(
        r"^(?!.*\b(?:costs?|budget|spen[dt]\w*|money)\b)", re.I | re.S
    ),
}

_RULES = tuple(
    (re.compile(rf"(?<![\w-])(?:{everyday})(?![\w-])", re.IGNORECASE), official)
    for everyday, official in GLOSSARY
)


def translations(question: str) -> dict[str, str]:
    """Everyday words in a question -> the rulebook's words, without those it already uses."""
    found = {}
    for rule, official in _RULES:
        already = re.search(rf"(?<![\w-]){re.escape(official)}(?![\w-])", question, re.IGNORECASE)
        if (unless := UNLESS.get(official)) and unless.search(question):
            continue
        if not already and (match := rule.search(question)):
            found.setdefault(official, match[0])
    return {everyday: official for official, everyday in found.items()}


def official_terms(question: str) -> list[str]:
    return list(translations(question).values())


# "MGU-Ks", "PU's", "ICEs": word search would not match them with MGU-K, PU and ICE
_PLURAL_ABBREVIATION = re.compile(
    r"\b([A-Z]{2,}(?:-[A-Z]+)*)(?:'|\N{RIGHT SINGLE QUOTATION MARK})?s\b"
)


def expand(question: str) -> str:
    """The question followed by the rulebook's words for what it asks about."""
    terms = official_terms(question)
    question = _PLURAL_ABBREVIATION.sub(r"\1", question)
    return f"{question} ({', '.join(terms)})" if terms else question


class GlossaryRetriever:
    """Searches with the rulebook's words added to the question."""

    def __init__(self, base: Retriever) -> None:
        self.base = base
        self.name = base.name

    def added_terms(self, query: str) -> list[str]:
        """The rulebook's words that a search for this also looks for."""
        return official_terms(query)

    def search(self, query: str, k: int = 5) -> list[RetrievedChunk]:
        with span("glossary", input={"query": query}) as obs:
            expanded = expand(query)
            obs.update(output={"query": expanded})
        return self.base.search(expanded, k=k)
