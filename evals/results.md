# Eval results

Generated 2027-01-01 07:04 UTC from commit `ab35951`.
Dataset: `evals/questions.jsonl` (all: 190 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 96.5% | 0.817 | 100.0% | 100.0% | 98.8% | 98.2% | 100.0% | 0 | 5.5 s | 4695 / 1801 | $5.91 |

171 in-scope and 19 out-of-scope questions per setup.

## By kind of question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. |
|---|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 12 | 96.5% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `hybrid` | everyday words | 35 + 4 | 91.4% | 100.0% | 100.0% | 100.0% | 97.1% | 100.0% |
| `hybrid` | naming a season | 22 + 1 | 100.0% | 100.0% | 100.0% | 90.9% | 100.0% | 100.0% |
| `hybrid` | general, financial and operational | 29 + 2 | 100.0% | 100.0% | 100.0% | 100.0% | 93.1% | 100.0% |

**Definitions** (in-scope = questions the regulations answer; out-of-scope = the ones they don't)

- **Hit@5**: share of in-scope questions where an expected article is among the top 5 retrieved chunks. An expected parent (e.g. `B5.11`) matches any clause under it (`B5.11.1`).
- **MRR@5**: mean of 1/rank of the first expected article in the top 5 (0 if absent).
- **Citation accuracy**: share of in-scope questions that are answered (not refused) *and* cite at least one expected article with a verified quote. A refusal counts as a miss.
- **Answer rate**: share of in-scope questions answered rather than refused.
- **Faithfulness**: share of answered in-scope questions the LLM judge rates "supported": every claim backed by the cited passages (partially supported counts as a fail).
- **Completeness**: share of answered in-scope questions whose answer states every fact on the question's list (`must_say` in `questions.jsonl`). The judge names the words that state each fact, and code checks that they are in the answer.
- **Refusal accuracy**: share of out-of-scope questions refused.
- **False changes**: answers that bring up a later year which nothing they cite backs. Counted in code from the approved changes, not by the judge.
- **p50 latency**: median retrieval + generation time per question, measured from the eval machine (CPU retrieval, Gemini over the network).
- **Est. cost / 1k questions**: answer-model tokens priced at paid-tier list prices (`src/pitwall/pricing.py`), excluding the judge. The free tier these runs used is billed $0.

**Caveat**: the questions were drafted from the regulation text by Claude; those marked `"reviewed": true` in `questions.jsonl` have been checked by a person. Questions written while reading an article tend to share its vocabulary, so the "everyday words" questions, which avoid it, are the better guide to real use.

## Misses

<details><summary><code>hybrid</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s012` Can a team appeal a grid penalty given for exceeding the power unit allocation? expected B1.9.7; got B8.2.6, E4.1.1, E9.1.1, E9.1.1, E9.3.1
- `s030` How are teams told that a Virtual Safety Car has been deployed in a race? expected B5.12.1; got B5.13.2, B5.12, Appendix A1, B5.13.1, B7.2.4
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.7.3, B11.2.7, B11.2.7, B10.1.2
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got B2.3.4, B2.5.4, B2.5.4, B2.3.4, B5.10.2
- `e038` A driver cuts a corner and gains a place. What is the penalty? expected B1.8.6; got B1.9.6, B1.9.5, B1.9.6, B1.9.6, B5.11.1
- `e039` What happens if a driver blocks another car in qualifying? expected B4.1.1; got B2.2.3, B2.4.3, B2.4.3, B2.5.4, B2.4.2

**Judged not fully supported**

- `n004` Is there a limit on the wheel rims a car can use after qualifying in 2027? expected B8.3.1@2027; got B8.3.1 (unsupported: The passage specifies the limitation applies from the time a car is in Pre-Sprint or Pre-Race Parc Fermé, not from the time of qualifying.)
- `n020` Is the limit on wheel rims after qualifying new this year? expected B8.3.1@2027; got B8.3.1 (unsupported: The passage states the rule applies from the time a car is in Pre-Sprint or Pre-Race Parc Fermé, not from the time of qualifying.)

**Left something out**

- `e006` What's the punishment for using too many engine parts? Not stated: ten grid places the first time an additional element of a type is used; five grid places the next times
- `r007` What does it cost a team to file an appeal in 2027? Not stated: a non-refundable fee of 30,000 euros
- `r014` Can a team lose championship points for breaking the cost cap? Not stated: a Material Overspend Breach, 2% or more over, brings a deduction of Constructors' Championship points

</details>
