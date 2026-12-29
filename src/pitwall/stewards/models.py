from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from pitwall.answer.models import Citation, LLMCitation, ReadPassage, Usage
from pitwall.stewards.penalties import PenaltyKind, Session

Outcome = Literal["against", "allowed", "depends", "not_covered"]
When = Literal["practice_or_qualifying", "race_or_sprint", "not_said", "other"]

MIN_INCIDENT_CHARS, MAX_INCIDENT_CHARS = 10, 600


class IncidentRequest(BaseModel):
    incident: str = Field(
        min_length=MIN_INCIDENT_CHARS,
        max_length=MAX_INCIDENT_CHARS,
        description="What happened, in everyday words.",
    )

    @field_validator("incident")
    @classmethod
    def _one_line(cls, incident: str) -> str:
        return " ".join(incident.split())


class Penalty(BaseModel):
    """A penalty that the rules name for this very offence."""

    applies: str = Field(description="When it applies, in a few words.")
    kinds: list[PenaltyKind] = Field(description="The penalties that the quote names.")
    citation: Citation


class ListedPenalty(BaseModel):
    kind: PenaltyKind
    text: str = Field(description="The rule's own words for it.")


class GeneralPenalties(BaseModel):
    """What the stewards choose from when the rule itself names no penalty."""

    session: Session
    penalties: list[ListedPenalty]
    citation: Citation


class OpenFact(BaseModel):
    """Something the description doesn't say and the outcome or the penalty turns on."""

    question: str
    answers: list[str] = Field(description="Each can be added to the description as it is.")


class Verdict(BaseModel):
    incident: str
    season: int = Field(description="The season whose rules it was judged by.")
    outcome: Outcome = Field(
        description="against: the rules forbid it. allowed: they permit it. depends: on something "
        "the description leaves out. not_covered: no rule about it was found."
    )
    reason: str
    when: When = "not_said"
    rules: list[Citation] = Field(
        default_factory=list, description="The words of the rules that decide it."
    )
    penalties: list[Penalty] = Field(
        default_factory=list, description="What the rules name for this very offence."
    )
    general: list[GeneralPenalties] = Field(
        default_factory=list,
        description="Set when it is against the rules and they name no penalty of its own.",
    )
    discretion: Citation | None = Field(
        default=None,
        description="That the stewards decide, and only if it is clear who is to blame.",
    )
    open: list[OpenFact] = Field(default_factory=list)
    read: list[ReadPassage] = Field(
        default_factory=list, description="The articles the model was given to judge it by."
    )
    searches: list[str] = Field(
        default_factory=list, description="What was searched for in the rulebook's words, too."
    )
    dropped_quotes: list[str] = Field(
        default_factory=list, description="Quotes that aren't in the rules, or prove nothing."
    )
    usage: Usage | None = None
    latency_ms: float | None = None
    timings_ms: dict[str, float] = Field(default_factory=dict)
    trace_id: str | None = None
    cached: bool = False
    prepared_on: date | None = Field(
        default=None, description="Set for an example that was judged ahead of time."
    )
    share: str | None = Field(
        default=None, description="Signed copy for a link: GET /verdicts/{share} opens it."
    )


# --- what the LLM must return -----------------------------------------------------


class LLMPenalty(BaseModel):
    applies: str = Field(
        description='When this penalty applies, in under 10 everyday words, e.g. "in the race" or '
        '"at a sprint weekend".'
    )
    source: int = Field(description="Number of the passage, e.g. 2 for PASSAGE 2.")
    quote: str = Field(
        description="Exact contiguous text copied from that passage, with the penalty's name in it."
    )


class LLMOpenFact(BaseModel):
    question: str = Field(description="What isn't said and would decide it, in under 12 words.")
    answers: list[str] = Field(
        description="The 2 or 3 possible answers. Each is a short full sentence that could be "
        'added to the description, e.g. "It happened in qualifying."'
    )


class LLMVerdict(BaseModel):
    notes: str = Field(
        default="",
        description="Written first, in under 90 words: which passage has the rule for this, what "
        "it forbids, requires, excepts or punishes letter by letter, and whether the description "
        "meets it.",
    )
    outcome: Outcome
    reason: str = Field(
        description="1 to 3 short, plain sentences that apply the rule to what happened, each "
        'with its article before the full stop, e.g. "(Art. B1.7.1)". No names of people or teams. '
        "No penalties."
    )
    when: When = Field(
        description="When it happened. other: outside practice, qualifying, sprint and race, or "
        "about something that isn't part of a session, such as money, staff or the podium."
    )
    rules: list[LLMCitation] = Field(
        description="The words that decide it: the prohibition or requirement that was broken, or "
        "the exception or limit that makes it allowed. If not_covered: the words that send the "
        "reader to the ISC, or empty."
    )
    penalties: list[LLMPenalty] = Field(
        description="What the passages say the driver or team gets, loses or must do for this very "
        "offence. Empty if they name nothing."
    )
    open: list[LLMOpenFact] = Field(
        description="What the description leaves open and would change the outcome or the penalty, "
        "at most 2. Usually empty, unless the outcome is depends."
    )
