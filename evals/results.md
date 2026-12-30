# Eval results

Generated 2026-12-30 08:53 UTC from commit `f04ed10`.
Dataset: `evals/questions.jsonl` (all: 184 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 96.4% | 0.820 | 97.6% | 98.2% | 98.8% | 96.9% | 100.0% | 0 | 3.8 s | 4026 / 1719 | $5.51 |

**What this measured.** The run of 26 December (170 of 180 right), brought up to date on 30 December: four new questions (`e036` to `e039`, after a visitor's question got no good answer) and six older ones for which the model now reads something else were asked and judged. The fix was made with the four in view, and judged several times on the way, so they show that this failure is gone, not how PitWall does on questions it hasn't seen. Now 174 of 184 are right.

165 in-scope and 19 out-of-scope questions per setup.

## By kind of question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. |
|---|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 12 | 96.5% | 100.0% | 100.0% | 100.0% | 97.6% | 100.0% |
| `hybrid` | everyday words | 35 + 4 | 91.4% | 94.3% | 97.1% | 100.0% | 94.1% | 100.0% |
| `hybrid` | about 2027 | 16 + 1 | 100.0% | 100.0% | 100.0% | 93.8% | 100.0% | 100.0% |
| `hybrid` | general, financial and operational | 29 + 2 | 100.0% | 93.1% | 93.1% | 96.3% | 96.3% | 100.0% |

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

- `s012` Can a team appeal a grid penalty given for exceeding the power unit allocation? expected B1.9.7; got B8.2.8, E4.1.1, E9.1.1, E9.1.1, E9.3.1
- `s030` How are teams told that a Virtual Safety Car has been deployed in a race? expected B5.12.1; got B5.13.2, B5.12, Appendix A1, B5.13.1, B7.2.4
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.2.7, B11.7.3, B11.2.7, B11.2.7
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got B2.3.4, B2.5.4, B2.5.4, B2.3.4, B5.10.2
- `e038` A driver cuts a corner and gains a place. What is the penalty? expected B1.8.6; got B1.9.6, B1.9.5, B1.9.6, B1.9.6, B1.9.3
- `e039` What happens if a driver blocks another car in qualifying? expected B4.1.1; got B2.2.3, B2.4.3, B2.4.3, B2.5.4, B2.4.2

**Citation misses**

- `e016` How much battery energy can be recovered per lap? expected C5.2.10; got C5.2.18
- `e022` How much fuel has to be left in the tank for testing? expected C6.5.2; got refused
- `r006` What is the maximum number of races in a season? expected A2.1.2; got refused
- `r018` Which costs can a power unit manufacturer leave out of its cost cap for staff bonuses? expected E3.1.1; got refused

**Judged not fully supported**

- `n016` Can PU-ANC components be swapped between sealed elements without a penalty in 2027? expected B8.2.4; got B8.2.4 (unsupported: The passages state that the rule is not in the 2027 rulebook, but they do not state that the practice is prohibited or that a penalty would be incurred in 2027.)
- `r025` How many test benches can a power unit manufacturer use? expected F5.1.9; got F5.1.9, F5.1.7, F5.1.5 (partially_supported: The claim that a manufacturer may have an additional ES test bench is redundant and misleading because the ES test bench is already included in the total count of eleven benches defined in Article F5.1.9.e/f, rather than being an extra allowance outside of that limit.)

**Left something out**

- `s021` If a qualifying session is interrupted, is the lost running time made up? Not stated: not necessarily if no car could still have started a timed lap
- `s032` What happens around the track when the Safety Car is deployed? Not stated: the message SAFETY CAR DEPLOYED
- `e013` How many sets of intermediates does each driver get on a sprint weekend? Not stated: a sixth only if intermediates were used in FP1, Sprint Qualifying or the Sprint
- `e016` How much battery energy can be recovered per lap? Not stated: 8.5 MJ; up to 0.5 MJ more under conditions; the limit may be lower at some Competitions
- `r021` How much wind tunnel time does the team that won the championship get? Not stated: the base limits are 320 runs, 80 hours of wind-on time and 400 hours of occupancy (or the results: 224, 56 and 280)

</details>
