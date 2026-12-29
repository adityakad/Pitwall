"""A visitor's verdict on an answer: "Was this right?"

It is kept in Langfuse, on the trace of the answer it is about, so a wrong answer can be followed
from the question to the passages the model read. `python -m pitwall.evals ratings` turns the wrong
ones into drafts of eval questions.

Only an answer that PitWall gave can be rated: the request has to bring its signed copy (see
`pitwall.share`), or the name of an answer prepared ahead of time. Who rated it isn't kept. The
rating's id is a one-way mix of the address and the answer, so that a second click by the same
person corrects the first one.
"""

import hashlib
import hmac
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from pitwall.share import MAX_TOKEN_CHARS, SharedAnswer
from pitwall.tracing import Tracer

SCORE = "right"  # the score's name in Langfuse: 1 or 0, so its average is the share that was right
INCIDENT = "Was this legal? "  # before what someone described, where questions are listed
Reason = Literal["wrong_rule", "wrong_fact", "incomplete", "should_answer", "other"]


class Rating(BaseModel):
    share: str = Field(
        max_length=MAX_TOKEN_CHARS,
        description="`share` of the answer it is about, or a prepared answer's name.",
    )
    right: bool
    reason: Reason | None = None
    note: str = Field(default="", max_length=300, description="What it should have said.")

    @model_validator(mode="after")
    def _only_a_wrong_answer_has_a_reason(self) -> "Rating":
        if self.right and (self.reason or self.note):
            raise ValueError("reason and note are for an answer that isn't right")
        return self


def rating_id(secret: str, client: str, share: str) -> str:
    """The same for one visitor and one answer. It can't be traced back to the address without
    the server's secret."""
    text = f"pitwall-rating:{client}:{share}".encode()
    return hmac.new(secret.encode(), text, hashlib.sha256).hexdigest()[:32]


def keep(tracer: Tracer, rating: Rating, answer: SharedAnswer, score_id: str) -> bool:
    """Whether it was handed to Langfuse. The score holds the question and the answer too, so
    that the ratings can be read without looking up each trace."""
    about = {
        "question": answer.question,
        "answer": answer.answer,
        "refused": answer.refused,
        "cited": list(dict.fromkeys(c.entry_id for c in answer.citations)),
    }
    # an answer prepared ahead of time has no trace of its own
    seed = f"{answer.question}:{answer.answered_on}"
    trace_id = answer.trace_id or tracer.file("prepared answer", seed, about)
    return trace_id is not None and tracer.rate(
        trace_id,
        name=SCORE,
        right=rating.right,
        score_id=score_id,
        comment=rating.note.strip() or None,
        metadata=about | {"reason": rating.reason},
    )
