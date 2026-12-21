"""Follow-up questions (conversation history) and progress events."""

from pitwall.answer import Answerer, Turn
from pitwall.answer.condense import (
    MAX_ASSISTANT_CHARS,
    fallback_question,
    format_conversation,
)
from pitwall.answer.models import Usage
from test_answer import DRIVERS_QUOTE, ScriptedGenerator, StubRetriever, llm

HISTORY = [
    Turn(role="user", content="How many drivers can a team use?"),
    Turn(role="assistant", content="Four drivers in a Championship (Art. B1.7.1)."),
]


class RecordingRetriever(StubRetriever):
    def __init__(self, chunk_ids):
        super().__init__(chunk_ids)
        self.queries: list[str] = []

    def search(self, query, k=5):
        self.queries.append(query)
        return super().search(query, k)


class FakeCondenser:
    model = "gemini-3.1-flash-lite"

    def __init__(self, rewrite="How many drivers can a team use in 2027?", fail=False):
        self.rewrite, self.fail = rewrite, fail
        self.calls: list[tuple[list[Turn], str]] = []

    def condense(self, history, question):
        self.calls.append((history, question))
        if self.fail:
            raise RuntimeError("503 UNAVAILABLE")
        return self.rewrite, Usage(model=self.model, input_tokens=200, output_tokens=20)


def answerer(retriever, condenser=None):
    gen = ScriptedGenerator(llm(citations=[(1, DRIVERS_QUOTE)]))
    return Answerer(retriever, gen, condenser=condenser), gen


def test_format_conversation_keeps_recent_turns_and_trims_long_answers():
    long_answer = "word " * 400
    history = [Turn(role="user", content=f"question {i}") for i in range(10)]
    history.append(Turn(role="assistant", content=long_answer))
    text = format_conversation(history, "and then?")
    assert "question 0" not in text  # only the last few turns
    assert "question 9" in text
    assert text.endswith("Latest message: and then?")
    assistant_line = next(line for line in text.splitlines() if line.startswith("ASSISTANT"))
    assert len(assistant_line) < MAX_ASSISTANT_CHARS + 30
    assert assistant_line.endswith("...")


def test_fallback_prefixes_the_previous_user_question():
    assert fallback_question(HISTORY, "and in 2027?") == (
        "How many drivers can a team use? and in 2027?"
    )
    assert fallback_question([], "and in 2027?") == "and in 2027?"


def test_follow_up_is_rewritten_before_retrieval():
    retriever = RecordingRetriever(["sporting:B1.7.1"])
    condenser = FakeCondenser()
    a, gen = answerer(retriever, condenser)
    response = a.ask("and in 2027?", HISTORY)
    assert condenser.calls == [(HISTORY, "and in 2027?")]
    assert retriever.queries == ["How many drivers can a team use in 2027?"]
    assert "Question: How many drivers can a team use in 2027?" in gen.prompts[0]
    assert response.question == "and in 2027?"  # what the user typed
    assert response.standalone_question == "How many drivers can a team use in 2027?"
    assert response.condense_usage.cost_usd is not None
    assert "condense" in response.timings_ms
    assert response.refused is False


def test_without_history_there_is_no_rewrite():
    retriever = RecordingRetriever(["sporting:B1.7.1"])
    condenser = FakeCondenser()
    response = answerer(retriever, condenser)[0].ask("How many drivers can a team use?")
    assert condenser.calls == []
    assert response.standalone_question is None
    assert response.condense_usage is None


def test_failed_rewrite_falls_back_instead_of_failing():
    retriever = RecordingRetriever(["sporting:B1.7.1"])
    response = answerer(retriever, FakeCondenser(fail=True))[0].ask("and in 2027?", HISTORY)
    assert retriever.queries == ["How many drivers can a team use? and in 2027?"]
    assert response.standalone_question == retriever.queries[0]
    assert response.condense_usage is None
    assert response.refused is False


def test_progress_events_in_order():
    events: list[tuple[str, dict]] = []
    a, _ = answerer(RecordingRetriever(["sporting:B1.7.1"]), FakeCondenser())
    a.ask("and in 2027?", HISTORY, on_event=lambda e, d: events.append((e, d)))
    assert [e if e != "stage" else d["stage"] for e, d in events] == [
        "condensing",
        "rewritten",
        "retrieving",
        "sources",
        "generating",
        "verifying",
    ]
    passages = dict(events)["sources"]["passages"]
    assert passages == [
        {
            "entry_id": "sporting:B1.7.1",
            "article_id": "B1.7.1",
            "title": "Changes Of Driver",
            "document": "sporting",
            "page": 1,
            "applies_from": None,
        }
    ]


def test_citations_carry_the_browser_entry_id():
    gen = ScriptedGenerator(
        llm(citations=[(1, "The Pit Lane exit will be opened thirty (30) minutes")])
    )
    response = Answerer(StubRetriever(["sporting:B5.2.2@2027"]), gen).ask("When?")
    assert response.citations[0].entry_id == "sporting:B5.2.2@2027"
