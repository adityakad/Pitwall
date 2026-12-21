"""Turn a follow-up ("and from 2027?") into a standalone question before retrieval.

Retrieval only sees one query, so a follow-up has to carry its own subject. The rewrite never
answers: the answer still comes only from the retrieved passages, and is still quote-checked.
"""

from typing import Protocol

from pydantic import BaseModel, Field

from pitwall.answer.models import Turn, Usage

MAX_TURNS = 6  # the last few turns are enough to resolve "it", "that", "the same"
MAX_ASSISTANT_CHARS = 600  # answers are long; their first sentences carry the subject

SYSTEM = """\
You rewrite the user's latest message in a conversation about the FIA Formula 1 Sporting and \
Technical Regulations into ONE standalone question that can be understood without the \
conversation.

Rules:
- Use the conversation only to resolve references such as "it", "that", "them", "the same", \
"what about ...", "and in 2027?".
- Keep the user's own wording and article numbers where you can. Do not answer the question \
and do not add facts, numbers or article ids that the user did not mention or that do not \
appear in the conversation.
- If the latest message is already standalone, or is not about the regulations, return it \
unchanged.
"""


class Standalone(BaseModel):
    question: str = Field(description="The latest message as one standalone question.")


class Condenser(Protocol):
    model: str

    def condense(self, history: list[Turn], question: str) -> tuple[str, Usage]: ...


def format_conversation(history: list[Turn], question: str) -> str:
    lines = []
    for turn in history[-MAX_TURNS:]:
        text = " ".join(turn.content.split())
        if turn.role == "assistant" and len(text) > MAX_ASSISTANT_CHARS:
            text = text[:MAX_ASSISTANT_CHARS].rsplit(" ", 1)[0] + " ..."
        lines.append(f"{turn.role.upper()}: {text}")
    return "Conversation:\n" + "\n".join(lines) + f"\n\nLatest message: {question}"


def fallback_question(history: list[Turn], question: str) -> str:
    """Without the LLM: prefix the follow-up with the previous user question, so retrieval at
    least sees the subject."""
    previous = next((t.content for t in reversed(history) if t.role == "user"), "")
    return f"{previous.strip()} {question}".strip() if previous else question


class GeminiCondenser:
    def __init__(self, api_key: str, model: str) -> None:
        from pitwall.answer.generator import GeminiJSON

        self.model = model
        # The cap includes any thinking tokens; a rewrite is one short sentence.
        self._call = GeminiJSON(api_key, model, max_output_tokens=1024)

    def condense(self, history: list[Turn], question: str) -> tuple[str, Usage]:
        result, usage = self._call(SYSTEM, format_conversation(history, question), Standalone)
        return result.question.strip() or question, usage
