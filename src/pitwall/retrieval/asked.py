"""Everyday questions that each rule answers, written ahead of time.

Art. B9.2.2 says which "Operational Personnel" count towards a limit. Someone who asks about lorry
drivers shares no word with it, and an embedding sees little likeness either. So a language model
has read every rule once and written down what fans would type to find it. A question from a
visitor is compared with these as well as with the rules.

They are searched, never shown, and no answer is made from them: the model that answers gets the
rule itself. They are kept in data/asked.json by the text of the rule, so an update of the rulebook
needs new ones only for what changed (`make asked`), and a rule without any is found as before.

Definitions get none. "What is the cost cap?" is what anyone would ask of that term, and the meaning
of the words then came before the article with the amount.
"""

import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path

from pydantic import BaseModel

from pitwall.answer.models import Usage
from pitwall.ingest.models import Chunk

logger = logging.getLogger(__name__)

MAX_TEXT = 2_600  # characters of a rule that the model reads
MAX_RULES, MAX_BATCH = 14, 14_000  # rules and characters in one call
MOST = 8  # questions kept for one rule
WORDS = range(3, 26)  # a question has this many, or something went wrong
# Free models now and then add notes to themselves ("// a bit more natural:") or one endless word.
_PLAIN = re.compile(r"(?!.*//)(?!.*[A-Za-z]{26})[A-Za-z0-9 '\",.?!%&/()$+:;=-]*[A-Za-z0-9?)%]")

SYSTEM = """\
You help people find rules in the FIA Formula 1 Regulations. Fans don't know the rulebook's words, \
so a search for what they type often misses the rule.

You get some rules, each with an id. For each one, write the questions that a fan would type and \
that this rule answers.
- Use the words of people who watch races on television, never the rulebook's own terms. Say team, \
not Competitor; weigh, not mass; engine, not Power Unit; race weekend, not Competition; season, \
not Championship; rain tyres, warm-up lap, budget cap, old car, and so on.
- Be specific: someone who reads only the question should find this rule and not the one next to it.
- Short, as typed in a search box: 5 to 14 words each.
- Each question is about another point of the rule, or says it in quite different words. \
3 questions for a short rule, up to 8 for one that says many things.
- Ask only what the rule answers. Don't invent facts and don't put the answer in the question. \
No article numbers.

Reply with a JSON list, one object for every id you were given, in order: \
[{"id": 1, "questions": ["...", "..."]}, ...]"""

Asked = dict[str, list[str]]  # what fans would type, by the key of the rule's text


class RuleQuestions(BaseModel):
    id: int
    questions: list[str]


class AllQuestions(BaseModel):
    rules: list[RuleQuestions]


def shown(chunk: Chunk) -> str:
    """What the model reads of a rule: where it stands, its title and its text."""
    path = chunk.heading_path[2:] if chunk.announced else chunk.heading_path
    return f"{' > '.join(path)} | {chunk.title}\n{chunk.text[:MAX_TEXT]}"


def key_of(chunk: Chunk) -> str:
    return hashlib.sha256(shown(chunk).encode()).hexdigest()[:12]


def load_asked(path: Path) -> Asked:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save_asked(path: Path, asked: Asked) -> None:
    """One rule a line, so that a change shows as a change of that rule."""
    lines = (f"{json.dumps(k)}: {json.dumps(asked[k], ensure_ascii=False)}" for k in sorted(asked))
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def questions_for(asked: Mapping[str, list[str]], chunks: Iterable[Chunk]) -> dict[str, list[str]]:
    """The same by chunk id, for the chunks that have any."""
    return {c.chunk_id: found for c in chunks if (found := asked.get(key_of(c)))}


def usable(questions: Iterable[str]) -> list[str]:
    """Whole questions in plain letters, each once."""
    kept: dict[str, str] = {}
    for question in questions:
        text = " ".join(question.split())
        if len(text.split()) in WORDS and _PLAIN.fullmatch(text):
            kept.setdefault(text.lower().rstrip("?"), text)
    return list(kept.values())[:MOST]


def batches(chunks: Iterable[Chunk]) -> Iterator[list[Chunk]]:
    batch: list[Chunk] = []
    size = 0
    for chunk in chunks:
        length = len(shown(chunk))
        if batch and (size + length > MAX_BATCH or len(batch) == MAX_RULES):
            yield batch
            batch, size = [], 0
        batch.append(chunk)
        size += length
    if batch:
        yield batch


Ask = Callable[[str, str, type[AllQuestions]], tuple[AllQuestions, Usage]]


def write_questions(
    chunks: Iterable[Chunk], path: Path, ask: Ask, pause: float = 4.0, tries: int = 3
) -> int:
    """Fills in the rules that have no questions yet and drops those whose text is gone. Saved
    after every call, so a spent quota loses nothing. Returns how many rules are still without."""
    now = {key_of(c): c for c in chunks if not c.is_definition}
    asked = {k: v for k, v in load_asked(path).items() if k in now}
    save_asked(path, asked)
    failures = 0
    for batch in batches(c for k, c in now.items() if k not in asked):
        if failures == tries:
            break
        prompt = "\n\n".join(f"### id {n}\n{shown(c)}" for n, c in enumerate(batch, start=1))
        try:
            reply, _ = ask(SYSTEM, prompt, AllQuestions)
        except Exception as exc:  # the free models are often busy: the next batch may get through
            logger.warning("no questions for %d rules: %s", len(batch), type(exc).__name__)
            failures += 1
            time.sleep(pause)
            continue
        failures = 0
        for rule in reply.rules:
            if 1 <= rule.id <= len(batch) and (found := usable(rule.questions)):
                asked[key_of(batch[rule.id - 1])] = found
        save_asked(path, asked)
        time.sleep(pause)
    return len(now.keys() - asked.keys())
