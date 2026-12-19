# Eval results

Generated 2026-12-19 18:19 UTC from commit `2f8d408`.
Dataset: `evals/questions.jsonl` (all: 100 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (20-question CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|
| `hybrid_rerank` | 95.3% | 0.864 | 91.8% | 94.1% | 96.2% | 100.0% | 2.2 s | 1736 / 128 | $0.81 |
| `hybrid` | 94.1% | 0.852 | 92.9% | 92.9% | 94.9% | 100.0% | 5.4 s | 1748 / 126 | $0.84 |
| `vector` | 94.1% | 0.844 | 94.1% | 96.5% | 96.3% | 100.0% | 3.7 s | 1699 / 128 | $0.83 |
| `bm25` | 91.8% | 0.762 | 90.6% | 90.6% | 98.7% | 100.0% | 5.5 s | 1647 / 127 | $0.79 |

85 in-scope and 15 out-of-scope questions per setup.

**Definitions** (in-scope = questions the regulations answer; out-of-scope = the 15 that they don't)

- **Hit@5**: share of in-scope questions where an expected article is among the top 5 retrieved chunks. An expected parent (e.g. `B5.11`) matches any clause under it (`B5.11.1`).
- **MRR@5**: mean of 1/rank of the first expected article in the top 5 (0 if absent).
- **Citation accuracy**: share of in-scope questions that are answered (not refused) *and* cite at least one expected article with a verified quote. A refusal counts as a miss.
- **Answer rate**: share of in-scope questions answered rather than refused.
- **Faithfulness**: share of answered in-scope questions the LLM judge rates "supported": every claim backed by the cited passages (partially supported counts as a fail).
- **Refusal accuracy**: share of out-of-scope questions refused.
- **p50 latency**: median retrieval + generation time per question, measured from the eval machine (CPU retrieval, Gemini over the network).
- **Est. cost / 1k questions**: answer-model tokens priced at paid-tier list prices (`src/pitwall/pricing.py`), excluding the judge. The free tier these runs used is billed $0.

**Caveat**: the questions were drafted from the regulation text by Claude and then reviewed by a person (`reviewed` field in `questions.jsonl`). Questions written while reading an article tend to share its vocabulary, so these scores are likely optimistic for real users.

## Misses

<details><summary><code>hybrid_rerank</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s027` How is the start of the race signalled? expected B5.7.2; got C8.3.1, B2.5.2, B2.5.3, B2.5.2, B5.8.1
- `s033` When may lapped cars overtake the Safety Car? expected B5.13.4; got B5.13.5, B5.15.3, B5.6.4, B5.13.2, B5.10.6
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got Appendix C5, B1.7.1, C16.4.2, C5.3.1, C5.1.1
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C5.8.3, C5.5.2, C4.1, C5.17.9, C5.5.4

**Citation misses**

- `s027` How is the start of the race signalled? expected B5.7.2; got refused
- `s032` What happens around the track when the Safety Car is deployed? expected B5.13.1; got refused
- `s033` When may lapped cars overtake the Safety Car? expected B5.13.4; got B5.13.5
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got refused
- `s053` How wide can the fast lane in the pit lane be? expected Appendix B1; got refused
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got refused
- `t082` What samples must be submitted before a fuel can be used? expected C16.4.3; got C16.4.1

**Judged not fully supported**

- `s003` When are the team manager and driver meetings held at a standard weekend? expected B1.4.2; got B1.4.2, B1.4.3 (partially_supported: The answer correctly identifies the meeting times and attendance requirements based on the provided passages, but it incorrectly cites Article B1.4.2 for the meeting held before the Race, which is actually governed by Article B1.4.3.)
- `s036` What signal ends the race, and when is it shown? expected B5.16.1; got B5.16.1, B2.5.3 (partially_supported: The answer cites Article B3.16.1, which is not present in the provided passages.)
- `t064` What is the engine cubic capacity? expected C5.1.2; got C5.1.2 (partially_supported: The answer correctly identifies the engine capacity from the provided passage, but includes an additional definition and reference to Appendix C1 that is not present in the cited text.)

</details>

<details><summary><code>hybrid</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got C16.4.2, C5.11.3, Appendix C1, B1.7.1, Appendix C1
- `s046` When is Restricted Period One? expected B9.5.1; got B9.5.6, B9.5.5, B9.5.3, B9.5.2, B9.5.3
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, Appendix C4, B10.1.2, B11.2.7, B11.7.3
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C4.1, C5.5.2, C5.8.3, C5.12.3, C4.2
- `t081` What research octane number range must the fuel have? expected C16.2; got C16.8.2, C16.4.3, C16.3.1, C16.10.2, C6.5.3

**Citation misses**

- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got refused
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got refused
- `s053` How wide can the fast lane in the pit lane be? expected Appendix B1; got refused
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got refused
- `t081` What research octane number range must the fuel have? expected C16.2; got refused
- `t082` What samples must be submitted before a fuel can be used? expected C16.4.3; got refused

**Judged not fully supported**

- `s012` Can a team appeal a grid penalty given for exceeding the power unit allocation? expected B1.9.7; got B1.9.7 (unsupported: The provided passage lists Article B8.2 as non-appealable, but it does not define what Article B8.2 covers. Therefore, the answer fails to confirm if power unit allocation penalties are indeed governed by that article.)
- `s014` What is the race distance for a normal Grand Prix? expected B2.5.2; got B2.5.2 (partially_supported: The answer includes a garbled text string '290km 305km' which does not accurately reflect the regulation text provided in the passage for 2027, which lists 290km as the distance.)
- `s034` Can drivers overtake after a red flag suspends the race? expected B5.14.2; got B5.14.2 (unsupported: The provided passage for 2027 explicitly states that 'Overtaking is forbidden' when the red flag signal is given, contradicting the claim that the rule changes to allow overtaking.)
- `s056` Is the race distance changing in future seasons? expected B2.5.2; got B2.5.2 (partially_supported: While the passage confirms the race distance is changing in 2027, the specific claim that the reduction of laps by four is a new change starting in 2027 is unsupported, as the passage does not specify that this provision is new or exclusive to the 2027 regulations.)

</details>

<details><summary><code>vector</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s022` Can a driver whose car stopped on track and was pushed back into the race be disqualified? expected B5.1.6; got B5.15.3, B1.9.5, B1.5.2, B1.8.6, B1.7.5
- `s036` What signal ends the race, and when is it shown? expected B5.16.1; got B2.5.3, B2.3.3, B2.5.3, B5.13.8, B5.16.2
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got B1.7.1, C5.1.1, C16.4.2, B1.5.9, C14.6.7
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B10.1.2, B11.2.7, B11.7.2, Appendix C4, B11.2.7
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got C4.1, C5.5.2, C5.12.3, C5.1.13, C16.3.2

**Citation misses**

- `s022` Can a driver whose car stopped on track and was pushed back into the race be disqualified? expected B5.1.6; got refused
- `s036` What signal ends the race, and when is it shown? expected B5.16.1; got B2.5.3
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got refused
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got refused

**Judged not fully supported**

- `s012` Can a team appeal a grid penalty given for exceeding the power unit allocation? expected B1.9.7; got B1.9.7 (partially_supported: While the passage confirms that grid position drops under Article B8.2 cannot be appealed, it does not explicitly state that Article B8.2 concerns power unit allocations.)
- `s034` Can drivers overtake after a red flag suspends the race? expected B5.14.2; got B5.14.2 (unsupported: The provided passage for 2027 (Article B5.14.2) contains the exact same text regarding overtaking as the current rule, meaning there is no change to the rule as implied by the answer.)
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2 (unsupported: The provided passage specifies a distance limit for demonstration events but does not state how many events a team is permitted to run.)

</details>

<details><summary><code>bm25</code></summary>

**Retrieval misses (no expected article in top 5)**

- `s017` Can scrutineers make a team take its car apart? expected B3.1.4; got B3.1.2, B3.1.7, B3.1.3, B3.1.8, C8.4.1
- `s027` How is the start of the race signalled? expected B5.7.2; got C8.3.1, B2.5.2, B2.5.2, B2.5.3, B2.5.2
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got Appendix C1, Appendix C1, Appendix C1, Appendix C1, C5.13.12
- `s046` When is Restricted Period One? expected B9.5.1; got B9.5.6, B9.5.2, B9.5.3, B9.5.3, B9.5.3
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, Appendix B1, Appendix C4, Appendix B1, Appendix B1
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got Appendix C1, Appendix C1, C4.1, Appendix C1, Appendix C1
- `t081` What research octane number range must the fuel have? expected C16.2; got C16.8.2, C16.10.2, C17.4.4, C3.17.5, C6.5.3

**Citation misses**

- `s007` What penalty does a driver get for entering the pit lane during a race while it is closed? expected B1.6.4; got refused
- `s017` Can scrutineers make a team take its car apart? expected B3.1.4; got refused
- `s027` How is the start of the race signalled? expected B5.7.2; got refused
- `s042` How many internal combustion engines can a driver use in a season? expected B8.2.2; got refused
- `t066` What is the minimum mass of the internal combustion engine? expected C5.5.1; got refused
- `t081` What research octane number range must the fuel have? expected C16.2; got refused
- `t082` What samples must be submitted before a fuel can be used? expected C16.4.3; got refused
- `t085` How is the cockpit defined in the technical regulations? expected Appendix C1; got refused

**Judged not fully supported**

- `s028` Can the Race Director order more than one extra formation lap? expected B5.9.3; got B5.9.3 (partially_supported: The passage provided only cites Article B5.9.3 as the basis for the Race Director's decision, making the reference to Article B5.9.2 unsupported by the provided text.)

</details>
