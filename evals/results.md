# Eval results

Generated 2026-12-24 08:24 UTC from commit `6423056`.
Dataset: `evals/questions.jsonl` (all: 180 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 96.9% | 0.826 | 95.0% | 98.8% | 97.5% | 91.2% | 100.0% | 0 | 1.9 s | 3560 / 319 | $1.87 |

**What this measured.** A version that never went live. It was the first to read all six sections and to look for exceptions before it answers. Of the 152 older questions 139 were right, against 140 on the live version; of the 28 new ones 21. The exceptions came at a price: a few answers gave them and cut the rule itself short. After the run, code was changed so that a quote of "FIA-nominated" is found without its hyphen, a removed rule is no longer said to have a 2027 version, and a copied table row is read out; `t082`, `n016` and `s037` were asked again for that. The other 177 answers are from one pass.

161 in-scope and 19 out-of-scope questions per setup.

## By kind of question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. |
|---|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 12 | 96.5% | 96.5% | 98.8% | 98.8% | 92.9% | 100.0% |
| `hybrid` | everyday words | 31 + 4 | 96.8% | 90.3% | 96.8% | 96.7% | 93.3% | 100.0% |
| `hybrid` | about 2027 | 16 + 1 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `hybrid` | general, financial and operational | 29 + 2 | 96.6% | 93.1% | 100.0% | 93.1% | 79.3% | 100.0% |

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
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.2.7, B11.2.7, B11.2.7, B11.6.1
- `e010` How much space is there between cars lined up on the grid? expected B5.1.2; got B2.3.4, B2.5.4, B2.5.4, B2.3.4, B5.10.2
- `r026` Can a team's F1 staff share an office with its other businesses in 2027? expected F6.1.1@2027, F6.2.1@2027, F6.2.10@2027; got A5.7.3, A5.7.3, C17.1.4, A5.7.3, F6.2.7

**Citation misses**

- `s012` Can a team appeal a grid penalty given for exceeding the power unit allocation? expected B1.9.7; got refused
- `s032` What happens around the track when the Safety Car is deployed? expected B5.13.1; got B5.13.2, B5.13.4, B5.13.6
- `s052` How many demonstration events can a team run with a current car? expected B11.7.1; got B11.7.2, B11.6.1
- `e013` How many sets of intermediates does each driver get on a sprint weekend? expected B6.2.4; got B6.3.4, B6.3.9
- `e016` How much battery energy can be recovered per lap? expected C5.2.10; got C5.2.18
- `e022` How much fuel has to be left in the tank for testing? expected C6.5.2; got refused
- `r018` Which costs can a power unit manufacturer leave out of its cost cap for staff bonuses? expected E3.1.1; got Appendix E1
- `r026` Can a team's F1 staff share an office with its other businesses in 2027? expected F6.1.1@2027, F6.2.1@2027, F6.2.10@2027; got F6.2.7

**Judged not fully supported**

- `s034` Can drivers overtake after a red flag suspends the race? expected B5.14.2; got B5.14.2, B5.15.3 (partially_supported: While the cited articles are accurate, the answer fails to clarify that the overtaking permissions in B5.15.3 apply specifically to the 'resumption procedure' (as stated in the title of B5.15.3) rather than the period immediately following the red flag suspension signal.)
- `e028` Do the red flag rules on overtaking change in 2027? expected B5.14.2; got B5.14.2 (partially_supported: The passage only specifies that the rule regarding the addition of suspension time to the maximum time period is removed in 2027; it does not state that the rules regarding overtaking change.)
- `r018` Which costs can a power unit manufacturer leave out of its cost cap for staff bonuses? expected E3.1.1; got Appendix E1 (unsupported: The provided passage defines what 'Employee Bonus Costs' means but does not state that these costs are excluded from the cost cap.)
- `r025` How many test benches can a power unit manufacturer use? expected F5.1.9; got F5.1.9, F5.1.5, F5.1.7 (partially_supported: The claim that a manufacturer may have one additional ES Test Bench is redundant and misleading because the ES Test Bench is already included in the maximum limits defined in Article F5.1.9, which the answer correctly lists earlier.)

**Left something out**

- `s019` How soon after qualifying must the cars be covered and ready for FIA seals? Not stated: one car per team may get up to two hours more, for marketing
- `s027` How is the start of the race signalled? Not stated: the start is given when they go out
- `s030` How are teams told that a Virtual Safety Car has been deployed in a race? Not stated: the light panels show VSC
- `s032` What happens around the track when the Safety Car is deployed? Not stated: the message SAFETY CAR DEPLOYED; the light panels show SC; waved yellow flags and SC boards at the marshal posts; the Safety Car joins the track with its orange lights on
- `s037` How many sets of soft tyres does each driver get at a standard weekend? Not stated: seven at a standard weekend with ICTT
- `s056` Is the race distance changing in future seasons? Not stated: from 2028 it is 305 km again
- `e016` How much battery energy can be recovered per lap? Not stated: 8.5 MJ; up to 0.5 MJ more under conditions; the limit may be lower at some Competitions
- `e028` Do the red flag rules on overtaking change in 2027? Not stated: overtaking stays forbidden: that doesn't change
- `r010` How much can an engine manufacturer charge a customer team for its power units? Not stated: additional goods or services are charged on top
- `r014` Can a team lose championship points for breaking the cost cap? Not stated: a Material Overspend Breach, 2% or more over, brings a deduction of Constructors' Championship points
- `r015` When must teams hand in their cost cap accounts for the full year? Not stated: 31 March
- `r018` Which costs can a power unit manufacturer leave out of its cost cap for staff bonuses? Not stated: the lower of two amounts; 20% of the Total Fixed Employee Remuneration; 9 million US dollars
- `r024` How many hours may a manufacturer run its engine on the test bench in 2027? Not stated: extra hours can be granted under ADUO
- `r026` Can a team's F1 staff share an office with its other businesses in 2027? Not stated: no, the Restricted F1 Workforce and the Restricted Non-F1 Workforce may not share working space

</details>
