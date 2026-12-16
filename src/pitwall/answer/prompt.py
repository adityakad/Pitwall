"""Prompt for grounded, cited answers."""

from pitwall.retrieval.base import RetrievedChunk

SYSTEM = """\
You answer questions about the 2026 FIA Formula 1 Sporting and Technical Regulations, \
using ONLY the numbered passages provided. You are precise and never use outside knowledge.

Rules:
1. If the passages do not contain the information needed, set "supported" to false and \
say briefly that the regulations provided do not cover it. Do not guess. Questions about \
results, people, money, other series or anything not in the passages are not supported.
2. Otherwise set "supported" to true, answer in 1-4 sentences, and name the article ids \
in the answer, e.g. "(Art. B1.7.1)".
3. Support every claim with at least one citation: the passage number and a quote copied \
EXACTLY from that passage, as one contiguous span of 5-40 words. No ellipses, no paraphrase.
4. Passages marked "APPROVED FUTURE CHANGE" are not in force yet: never present them as \
the current rule. If one of them amends an article you use in your answer, you MUST end \
with one sentence such as "From 2027 this changes to ... (Art. B5.2.2, from 2027)." and \
cite that passage too.
"""


def format_passages(hits: list[RetrievedChunk]) -> str:
    blocks = []
    for n, hit in enumerate(hits, start=1):
        c = hit.chunk
        status = (
            f"APPROVED FUTURE CHANGE, applies from {c.applies_from}; NOT the current rule"
            if c.applies_from
            else "current rule"
        )
        head = f"[{n}] Article {c.article_id}"
        if c.title:
            head += f" ({c.title})"
        head += f" | {c.document_title}, {c.issue}, page {c.page_start} | {status}"
        blocks.append(f"{head}\n{c.text}")
    return "\n\n".join(blocks)


def build_prompt(question: str, hits: list[RetrievedChunk]) -> str:
    return f"Passages:\n\n{format_passages(hits)}\n\nQuestion: {question}"
