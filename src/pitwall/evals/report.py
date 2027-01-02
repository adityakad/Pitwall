"""Render evals/results.md."""

from datetime import UTC, datetime

from pitwall.evals.completeness import needs_check
from pitwall.evals.metrics import GROUPS, SetupMetrics, compute_metrics, group_of
from pitwall.evals.records import EvalRecord


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _num(value: float | None, fmt: str = "{:.0f}") -> str:
    return "n/a" if value is None else fmt.format(value)


DEFINITIONS = """\
**Definitions** (in-scope = questions the regulations answer; out-of-scope = the ones they don't)

- **Hit@5**: share of in-scope questions where an expected article is among the top 5 retrieved \
chunks. An expected parent (e.g. `B5.11`) matches any clause under it (`B5.11.1`).
- **MRR@5**: mean of 1/rank of the first expected article in the top 5 (0 if absent).
- **Citation accuracy**: share of in-scope questions that are answered (not refused) *and* cite \
at least one expected article with a verified quote. A refusal counts as a miss.
- **Answer rate**: share of in-scope questions answered rather than refused.
- **Faithfulness**: share of answered in-scope questions the LLM judge rates "supported": every \
claim backed by the cited passages (partially supported counts as a fail).
- **Completeness**: share of answered in-scope questions whose answer states every fact on the \
question's list (`must_say` in `questions.jsonl`). The judge names the words that state each fact, \
and code checks that they are in the answer.
- **Refusal accuracy**: share of out-of-scope questions refused.
- **False changes**: answers that bring up a later year which nothing they cite backs. Counted \
in code from the approved changes, not by the judge.
- **p50 latency**: median retrieval + generation time per question, measured from the eval \
machine (CPU retrieval, Gemini over the network).
- **Est. cost / 1k questions**: answer-model tokens priced at paid-tier list prices \
(`src/pitwall/pricing.py`), excluding the judge. The free tier these runs used is billed $0.

**Caveat**: the questions were drafted from the regulation text by Claude; those marked \
`"reviewed": true` in `questions.jsonl` have been checked by a person. Questions \
written while reading an article tend to share its vocabulary, so the "everyday words" \
questions, which avoid it, are the better guide to real use.
"""


def _by_wording(records: dict[str, list[EvalRecord]]) -> list[str]:
    """The same scores for each group of questions."""
    rows = []
    for setup, recs in records.items():
        for key, label in GROUPS.items():
            group = [r for r in recs if group_of(r) == key]
            if not group:
                continue
            m = compute_metrics(setup, group)
            rows.append(
                f"| `{setup}` | {label} | {m.n_in_scope} + {m.n_out_of_scope} | {_pct(m.hit_at_5)} "
                f"| {_pct(m.citation_accuracy)} | {_pct(m.answer_rate)} | {_pct(m.faithfulness)} "
                f"| {_pct(m.completeness)} | {_pct(m.refusal_accuracy)} |"
            )
    return [
        "",
        "## By kind of question",
        "",
        "| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate "
        "| Faithfulness | Completeness | Refusal acc. |",
        "|---|---|---|---|---|---|---|---|---|",
        *rows,
    ]


def render(
    metrics: list[SetupMetrics],
    records: dict[str, list[EvalRecord]],
    *,
    dataset: str,
    model: str | None,
    judge_model: str | None,
    commit: str | None = None,
) -> str:
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Eval results",
        "",
        f"Generated {when}" + (f" from commit `{commit}`" if commit else "") + ".",
        f"Dataset: {dataset}. Answer model: `{model or 'n/a'}`. Judge: `{judge_model or 'n/a'}`.",
        "Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).",
        "",
        "| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Completeness "
        "| Refusal acc. | False changes | p50 latency | Avg tokens in / out "
        "| Est. cost / 1k questions |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for m in metrics:
        tokens = (
            f"{_num(m.avg_input_tokens)} / {_num(m.avg_output_tokens)}"
            if m.avg_input_tokens is not None
            else "n/a"
        )
        lat = f"{m.p50_latency_ms / 1000:.1f} s" if m.p50_latency_ms is not None else "n/a"
        cost = f"${m.avg_cost_usd * 1000:.2f}" if m.avg_cost_usd is not None else "n/a"
        lines.append(
            f"| `{m.setup}` | {_pct(m.hit_at_5)} | {_num(m.mrr_at_5, '{:.3f}')} "
            f"| {_pct(m.citation_accuracy)} | {_pct(m.answer_rate)} "
            f"| {_pct(m.faithfulness)} | {_pct(m.completeness)} | {_pct(m.refusal_accuracy)} "
            f"| {_num(m.false_changes, '{:d}')} | {lat} | {tokens} | {cost} |"
        )
    if model is None:
        lines += ["", "_Answer metrics not run (`--retrieval-only`): no LLM calls were made._"]
    counts = metrics[0] if metrics else None
    if counts:
        lines += [
            "",
            f"{counts.n_in_scope} in-scope and {counts.n_out_of_scope} out-of-scope questions "
            "per setup.",
        ]
    errors = sum(m.n_errors for m in metrics)
    if errors:
        lines.append(f"\n**{errors} question runs errored and are excluded**; re-run to retry.")
    if any(m.n_unchecked for m in metrics if m.completeness is not None):
        ids = ", ".join(
            f"`{r.id}`"
            for recs in records.values()
            for r in recs
            if needs_check(r) and r.left_out is None
        )
        lines.append(f"\n**Answers that weren't checked for what they leave out:** {ids}")
    lines += _by_wording(records)
    lines += ["", DEFINITIONS]

    lines += ["## Misses", ""]
    for setup, recs in records.items():
        misses = [r for r in recs if r.in_scope and r.error is None and r.citation_correct is False]
        wrongly_answered = [r for r in recs if not r.in_scope and r.refused is False]
        unfaithful = [r for r in recs if r.judge and r.judge.verdict != "supported"]
        incomplete = [r for r in recs if r.left_out]
        retrieval_misses = [r for r in recs if r.in_scope and r.error is None and not r.hit_rank]
        false_changes = [r for r in recs if r.false_changes]
        titles = (
            ("Retrieval misses (no expected article in top 5)", retrieval_misses),
            ("Citation misses", misses),
            ("Out-of-scope questions answered", wrongly_answered),
            ("Judged not fully supported", unfaithful),
            ("Left something out", incomplete),
            ("False changes", false_changes),
        )
        if not any(rows for _, rows in titles):
            continue
        lines += [f"<details><summary><code>{setup}</code></summary>", ""]
        for title, rows in titles:
            if not rows:
                continue
            lines.append(f"**{title}**")
            lines.append("")
            for r in rows:
                if rows is incomplete:
                    lines.append(f"- `{r.id}` {r.question} Not stated: {'; '.join(r.left_out)}")
                    continue
                got = ", ".join(r.cited_article_ids) or ("refused" if r.refused else "-")
                if title.startswith("Retrieval"):
                    got = ", ".join(x.article_id for x in r.retrieved[:5])
                extra = (
                    f" ({r.judge.verdict}: {r.judge.explanation})"
                    if (r.judge and title.startswith("Judged"))
                    else ""
                )
                lines.append(
                    f"- `{r.id}` {r.question} expected {', '.join(r.expected_article_ids) or '-'}"
                    f"; got {got}{extra}"
                )
            lines.append("")
        lines += ["</details>", ""]
    return "\n".join(lines).rstrip() + "\n"
