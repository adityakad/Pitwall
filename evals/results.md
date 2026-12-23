# Eval results

Generated 2026-12-23 10:42 UTC from commit `04a1cb5`.
Dataset: `evals/questions.jsonl` (all: 151 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 98.5% | 0.854 | 96.9% | 98.5% | 98.4% | 100.0% | 0 | 1.4 s | 3744 / 237 | $1.72 |

**What this measured.** Every question was asked with both seasons' rulebooks. Three answers were first wrongly refused or incomplete (`n008`, `e028`, `e035`); after the fixes in `04a1cb5`, only the questions whose prompt or checks had changed were asked again.

130 in-scope and 21 out-of-scope questions per setup.

## By kind of question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. |
|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 15 | 98.8% | 98.8% | 100.0% | 97.6% | 100.0% |
| `hybrid` | everyday words | 31 + 4 | 96.8% | 93.5% | 96.8% | 100.0% | 100.0% |
| `hybrid` | about 2027 | 14 + 2 | 100.0% | 92.9% | 92.9% | 100.0% | 100.0% |

## Search alone, same version

Hit@5 by kind of question; no LLM calls.

| Setup | Rulebook's words | Everyday words | About 2027 | All 130 | MRR@5 |
|---|---|---|---|---|---|
| `bm25` | 80 / 85 | 24 / 31 | 13 / 14 | 90.0% | 0.738 |
| `vector` | 81 / 85 | 26 / 31 | 12 / 14 | 91.5% | 0.795 |
| `hybrid`, without the glossary | 83 / 85 | 21 / 31 | 13 / 14 | 90.0% | 0.795 |
| `hybrid` (deployed) | **84 / 85** | **30 / 31** | **14 / 14** | **98.5%** | 0.854 |
| `hybrid_rerank` | 83 / 85 | 28 / 31 | **14 / 14** | 96.2% | **0.856** |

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

- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.2.7, B11.2.7, B11.2.7, B11.6.1
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got B2.3.4, B2.5.4, B2.5.4, B2.3.4, B5.10.2

**Citation misses**

- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.6.1, B11.7.2
- `e013` How many sets of intermediates does each driver get on a sprint weekend? expected B6.2.4; got B6.3.4, B6.3.9
- `e022` How much fuel has to be left in the tank for testing? expected C6.5.2; got refused
- `n016` Can PU-ANC components be swapped between sealed elements without a penalty in 2027? expected B8.2.4; got refused

**Judged not fully supported**

- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.6.1, B11.7.2 (unsupported: Article B11.6.1 refers to 'PE' (Promotional Events), not 'DE' (Demonstration Events). The provided passages do not state the number of demonstration events permitted.)
- `t058` What manufacturing tolerance is accepted when checking bodywork against the CAD model? expected C3.3.2; got C3.3.2 (partially_supported: The answer contains a typo, stating the tolerance is 'q 3hm' instead of '±3mm' as specified in the passage.)

</details>
