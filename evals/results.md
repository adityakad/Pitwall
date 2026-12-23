# Eval results

Answers generated 2026-12-22 10:49 UTC, just before commit `8a4c95f`.
Dataset: `evals/questions.jsonl` (all: 135 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 96.5% | 0.862 | 95.7% | 97.4% | 98.2% | 100.0% | 0 | 1.5 s | 2528 / 224 | $1.32 |

**What this measured.** The answers come from the version just before the last fixes, which were made for misses listed below: words cut at a line break failed the quote check (`t082`), three glossary terms were missing or too broad (`s051`, `e010`, `e016`), and an answer could leave out what a second article adds (`e005`). Gemini's free quota for the day ran out before the final version could answer all 135 questions again. The next table has its search scores.

115 in-scope and 19 out-of-scope questions per setup.

**1 question runs errored and are excluded**; re-run to retry.

## By wording of the question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. |
|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 15 | 97.6% | 96.5% | 97.6% | 98.8% | 100.0% |
| `hybrid` | everyday words | 30 + 4 | 93.3% | 93.3% | 96.7% | 96.6% | 100.0% |

## Search alone, final version

Hit@5 by wording of the question; no LLM calls.

| Setup | Rulebook's words | Everyday words | All 116 | MRR@5 |
|---|---|---|---|---|
| `bm25` | 79 / 85 | 22 / 31 | 87.1% | 0.713 |
| `vector` | 81 / 85 | 26 / 31 | 92.2% | 0.804 |
| `hybrid`, without the glossary | 83 / 85 | 22 / 31 | 90.5% | 0.814 |
| `hybrid` (deployed) | **84 / 85** | **30 / 31** | **98.3%** | **0.871** |
| `hybrid_rerank` | 83 / 85 | 28 / 31 | 95.7% | 0.857 |

Since their review, three everyday questions (`e033` to `e035`) also accept Art. B8.2.3. That gave `bm25` one more hit, and `bm25` and `hybrid` without the glossary a higher MRR; the deployed setup's scores didn't move.

**Definitions** (in-scope = questions the regulations answer; out-of-scope = the ones they don't)

- **Hit@5**: share of in-scope questions where an expected article is among the top 5 retrieved chunks. An expected parent (e.g. `B5.11`) matches any clause under it (`B5.11.1`).
- **MRR@5**: mean of 1/rank of the first expected article in the top 5 (0 if absent).
- **Citation accuracy**: share of in-scope questions that are answered (not refused) *and* cite at least one expected article with a verified quote. A refusal counts as a miss.
- **Answer rate**: share of in-scope questions answered rather than refused.
- **Faithfulness**: share of answered in-scope questions the LLM judge rates "supported": every claim backed by the cited passages (partially supported counts as a fail).
- **Refusal accuracy**: share of out-of-scope questions refused.
- **False changes**: answers that bring up a later year which nothing they cite backs. Counted in code from the approved changes, not by the judge.
- **p50 latency**: median retrieval + generation time per question, measured from the eval machine (CPU retrieval, Gemini over the network).
- **Est. cost / 1k questions**: answer-model tokens priced at paid-tier list prices (`src/pitwall/pricing.py`), excluding the judge. The free tier these runs used is billed $0.

**Caveat**: the questions were drafted from the regulation text by Claude; those marked `"reviewed": true` in `questions.jsonl` have been checked by a person. Questions written while reading an article tend to share its vocabulary, so the "everyday words" questions, which avoid it, are the better guide to real use.

## Misses

<details><summary><code>hybrid</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s051` How many cars can a team use on a day of testing previous cars (TPC)? expected B11.3.4; got Appendix B1, B11.2.7, Appendix B1, B11.2.7, B11.2.7
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.2.7, B11.2.7, B11.2.7, B11.2.7
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got B2.3.4, B2.5.4, B2.5.4, B5.10.2, B2.3.4
- `e016` How much battery energy can be recovered per lap? expected C5.2.10; got C5.2.18, C5.2.16, Appendix C1, C5.11.2, C5.17.6

**Citation misses**

- `s051` How many cars can a team use on a day of testing previous cars (TPC)? expected B11.3.4; got refused
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2
- `t082` What samples must be submitted before a fuel can be used? expected C16.4.3; got refused
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got refused
- `e016` How much battery energy can be recovered per lap? expected C5.2.10; got C5.2.18

**Judged not fully supported**

- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2 (unsupported: The provided answer restates the distance limitation per event but fails to answer the specific question regarding the number of events allowed.)
- `e005` How many engines can a driver go through in a season before getting a penalty? expected B8.2.2, B8.2.3, B8.2.8; got B8.2.3, B8.2.8 (partially_supported: The provided passages do not contain the text of Article B8.2.2a, so the claim regarding the base limit of three engines is unsupported by the provided text.)

</details>
