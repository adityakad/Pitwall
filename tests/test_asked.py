"""Everyday questions written for each rule: kept by its text, and searched with it."""

import json

import pytest
from qdrant_client import QdrantClient

from fakes import CORPUS, HashEmbedder, make_chunk
from pitwall.answer.models import Usage
from pitwall.config import Settings
from pitwall.retrieval import RetrievalComponents
from pitwall.retrieval.asked import (
    MAX_RULES,
    MOST,
    AllQuestions,
    RuleQuestions,
    batches,
    key_of,
    load_asked,
    questions_for,
    save_asked,
    usable,
    write_questions,
)
from pitwall.retrieval.vector import QdrantIndex

STAFF = make_chunk("B9.2.2", "Operational Personnel are those associated with the operation.")
SCALES = make_chunk("B3.2.1", "A driver who fails to stop for weighing starts from the pit lane.")


class Writer:
    """Answers each call with two questions a rule, or fails as often as told."""

    def __init__(self, fail: int = 0, leave_out: int = 0) -> None:
        self.fail, self.leave_out, self.prompts = fail, leave_out, []

    def __call__(self, system, prompt, schema):
        self.prompts.append(prompt)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("busy")
        ids = range(1 + self.leave_out, prompt.count("### id ") + 1)
        rules = [
            RuleQuestions(id=n, questions=[f"what about rule {n} here", "x", "who has to do this?"])
            for n in ids
        ]
        return AllQuestions(rules=rules), Usage(model="w", input_tokens=1, output_tokens=1)


def test_a_question_has_to_be_whole_and_in_plain_letters():
    said = ["Who counts as  staff?", "who counts as staff", "staff?", "서한 about the staff rules"]
    assert usable(said) == ["Who counts as staff?"]
    notes = ["// this is a comment, I will fix it", "Can they be {// a bit more natural:"]
    assert usable([*notes, "how is the chassis_// built?", f"what about the budg{'ia' * 40}"]) == []
    assert usable(["Can a team's car (the T-car) weigh 5% more?"])
    assert len(usable(f"is this question number {n}" for n in range(20))) == MOST


def test_questions_are_written_once_for_each_text(tmp_path):
    path, writer = tmp_path / "asked.json", Writer()
    again = make_chunk("B9.2.9", STAFF.text, chunk_id="sporting:B9.2.9")  # same words, same key
    assert key_of(again) == key_of(STAFF)
    assert write_questions([STAFF, again, SCALES], path, writer, pause=0) == 0
    assert write_questions([STAFF, again, SCALES], path, writer, pause=0) == 0
    assert len(writer.prompts) == 1
    assert writer.prompts[0].count("### id") == 2
    assert load_asked(path)[key_of(SCALES)] == ["what about rule 2 here", "who has to do this?"]
    assert set(questions_for(load_asked(path), [again])) == {"sporting:B9.2.9"}


def test_a_changed_rule_gets_new_questions_and_the_old_ones_go(tmp_path):
    path, writer = tmp_path / "asked.json", Writer()
    write_questions([STAFF, SCALES], path, writer, pause=0)
    changed = STAFF.model_copy(update={"text": "Operational Personnel now include drivers."})
    assert questions_for(load_asked(path), [changed]) == {}
    write_questions([changed, SCALES], path, writer, pause=0)
    assert set(load_asked(path)) == {key_of(changed), key_of(SCALES)}
    assert "### id 2" not in writer.prompts[-1]  # only the one that changed


def test_a_busy_model_costs_nothing_that_was_written_before(tmp_path):
    path = tmp_path / "asked.json"
    rules = [make_chunk(f"B1.1.{n}", f"Rule {n} says this.") for n in range(3 * MAX_RULES)]
    assert write_questions(rules, path, Writer(fail=1), pause=0) == MAX_RULES
    assert write_questions(rules, path, Writer(fail=9), pause=0) == MAX_RULES  # still as it was
    assert write_questions(rules, path, Writer(), pause=0) == 0


def test_a_rule_the_model_skips_is_asked_again_next_time(tmp_path):
    path = tmp_path / "asked.json"
    assert write_questions([STAFF, SCALES], path, Writer(leave_out=1), pause=0) == 1
    assert write_questions([STAFF, SCALES], path, Writer(), pause=0) == 0


def test_a_definition_gets_no_questions(tmp_path):
    path, writer = tmp_path / "asked.json", Writer()
    text = "“Cost Cap” has the meaning given to it in Article D4.1."
    term = make_chunk("Appendix D1", text, chunk_id="financial:Appendix D1:cost-cap")
    appendix = make_chunk("Appendix D2", "Costs to add.", chunk_id="financial:Appendix D2@2027#1")
    assert write_questions([term, appendix], path, writer, pause=0) == 0
    assert set(load_asked(path)) == {key_of(appendix)}


def test_long_rules_make_small_batches():
    rules = [make_chunk(f"B1.1.{n}", "word " * 1000) for n in range(20)]
    sizes = [len(b) for b in batches(rules)]
    assert sum(sizes) == 20 and max(sizes) < MAX_RULES


def test_the_file_has_one_rule_a_line(tmp_path):
    path = tmp_path / "asked.json"
    save_asked(path, {"b": ["How?"], "a": ["Who does it?", "When?"]})
    assert path.read_text().splitlines()[1:3] == [
        '"a": ["Who does it?", "When?"],',
        '"b": ["How?"]',
    ]
    assert json.loads(path.read_text()) == load_asked(path)
    save_asked(path, {})
    assert load_asked(path) == {}


@pytest.mark.parametrize("known", [True, False])
def test_search_finds_a_rule_by_a_question_written_for_it(tmp_path, known):
    path = tmp_path / "asked.json"
    chunks = [*CORPUS, STAFF, SCALES]
    if known:
        save_asked(path, {key_of(STAFF): ["Do lorry drivers count as staff?"]})
    settings = Settings(_env_file=None, retrieval_candidates=4, asked_path=path)
    index = QdrantIndex(QdrantClient(":memory:"), "test")
    parts = RetrievalComponents(settings, chunks=chunks, embedder=HashEmbedder(4096), index=index)
    parts.build_index()
    assert index.count() - len(chunks) == known
    hits = parts.build("vector").search("do lorry drivers count", k=1)
    assert (hits[0].chunk.article_id == "B9.2.2") == known
    assert set(index.vectors()) == {c.chunk_id for c in chunks}  # the rules' own vectors only
