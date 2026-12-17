# Eval results

Generated 2026-12-17 07:42 UTC from commit `f936fd8`.
Dataset: `evals/questions.jsonl` (all: 100 questions). Answer model: `n/a`. Judge: `n/a`.
Re-run with `make eval` (all questions) or `make eval-ci` (20-question CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. | p50 latency | Avg tokens in / out |
|---|---|---|---|---|---|---|---|---|
| `bm25` | 91.8% | 0.759 | n/a | n/a | n/a | n/a | n/a | n/a |
| `vector` | 94.1% | 0.844 | n/a | n/a | n/a | n/a | n/a | n/a |
| `hybrid` | 94.1% | 0.850 | n/a | n/a | n/a | n/a | n/a | n/a |
| `hybrid_rerank` | 95.3% | 0.864 | n/a | n/a | n/a | n/a | n/a | n/a |

_Answer metrics not run (`--retrieval-only`): no LLM calls were made._

85 in-scope and 15 out-of-scope questions per setup.

**Definitions** (in-scope = questions the regulations answer; out-of-scope = the 15 that they don't)

- **Hit@5**: share of in-scope questions where an expected article is among the top 5 retrieved chunks. An expected parent (e.g. `B5.11`) matches any clause under it (`B5.11.1`).
- **MRR@5**: mean of 1/rank of the first expected article in the top 5 (0 if absent).
- **Citation accuracy**: share of in-scope questions that are answered (not refused) *and* cite at least one expected article with a verified quote. A refusal counts as a miss.
- **Answer rate**: share of in-scope questions answered rather than refused.
- **Faithfulness**: share of answered in-scope questions the LLM judge rates "supported": every claim backed by the cited passages (partially supported counts as a fail).
- **Refusal accuracy**: share of out-of-scope questions refused.
- **p50 latency**: median retrieval + generation time per question, measured from the eval machine (CPU retrieval, Gemini over the network).

**Caveat**: the questions were drafted from the regulation text by Claude and are being reviewed by a person (`reviewed` field in `questions.jsonl`). Questions written while reading an article tend to share its vocabulary, so these scores are likely optimistic for real users.

## Misses

<details><summary><code>bm25</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s017` Can scrutineers make a team take its car apart? expected B3.1.4; got B3.1.2, B3.1.7, B3.1.3, B3.1.8, C8.4.1
- `s027` How is the start of the race signalled? expected B5.7.2; got C8.3.1, B2.5.2, B2.5.2, B2.5.3, B2.5.2
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got Appendix C1, Appendix C1, Appendix C1, Appendix C1, C5.13.12
- `s046` When is Restricted Period One? expected B9.5.1; got B9.5.6, B9.5.2, B9.5.3, B9.5.3, B9.5.3
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, Appendix B1, Appendix C4, Appendix B1, Appendix B1
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got Appendix C1, Appendix C1, C4.1, Appendix C1, Appendix C1
- `t081` What research octane number range must the fuel have? expected C16.2; got C16.8.2, C16.10.2, C17.4.4, C3.17.5, C6.5.3

</details>

<details><summary><code>vector</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s022` Can a driver whose car stopped on track and was pushed back into the race be disqualified? expected B5.1.6; got B5.15.3, B1.9.5, B1.5.2, B1.8.6, B1.7.5
- `s036` What signal ends the race, and when is it shown? expected B5.16.1; got B2.5.3, B2.3.3, B2.5.3, B5.13.8, B5.16.2
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got B1.7.1, C5.1.1, C16.4.2, B1.5.9, C14.6.7
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B10.1.2, B11.2.7, B11.7.2, Appendix C4, B11.2.7
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C4.1, C5.5.2, C5.12.3, C5.1.13, C16.3.2

</details>

<details><summary><code>hybrid</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got C16.4.2, C5.11.3, Appendix C1, B1.7.1, Appendix C1
- `s046` When is Restricted Period One? expected B9.5.1; got B9.5.6, B9.5.5, B9.5.3, B9.5.2, B9.5.3
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, Appendix C4, B10.1.2, B11.2.7, B11.7.3
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C4.1, C5.5.2, C5.8.3, C5.12.3, C4.2
- `t081` What research octane number range must the fuel have? expected C16.2; got C16.8.2, C16.4.3, C16.3.1, C16.10.2, C6.5.3

</details>

<details><summary><code>hybrid_rerank</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s027` How is the start of the race signalled? expected B5.7.2; got C8.3.1, B2.5.2, B2.5.3, B2.5.2, B5.8.1
- `s033` When may lapped cars overtake the Safety Car? expected B5.13.4; got B5.13.5, B5.15.3, B5.6.4, B5.13.2, B5.10.6
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got Appendix C5, B1.7.1, C16.4.2, C5.3.1, C5.1.1
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C5.8.3, C5.5.2, C4.1, C5.17.9, C5.5.4

</details>
