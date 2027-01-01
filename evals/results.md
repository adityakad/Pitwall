# Eval results

Generated 2027-01-01 08:27 UTC from commit `b69ac72`.
Dataset: `evals/questions.jsonl` (all: 294 questions). Answer model: `gemini-3.5-flash-lite`. Judge: `gemini-3.1-flash-lite`.
Re-run with `make eval` (all questions) or `make eval-ci` (CI subset).

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. | False changes | p50 latency | Avg tokens in / out | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid` | 88.2% | 0.729 | 98.0% | 99.2% | 98.4% | 97.2% | 100.0% | 0 | 5.2 s | 5381 / 1846 | $6.23 |

255 in-scope and 39 out-of-scope questions per setup.

## By kind of question

| Setup | Questions | In + out of scope | Hit@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. |
|---|---|---|---|---|---|---|---|---|
| `hybrid` | rulebook's words | 85 + 12 | 96.5% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `hybrid` | everyday words | 119 + 24 | 77.3% | 95.8% | 98.3% | 98.3% | 95.7% | 100.0% |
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
- `e040` How many filming days can a team do with this year's car? expected B11.6.1; got B10.1.2, B11.2.7, B10.1.1, B11.2.7, B11.4.10
- `e045` When do the cars have to be covered up after Friday practice? expected B3.4.1; got B4.2.1, B1.1.3, B1.5.4, B4.2.2, B3.4.3
- `e049` Can teams fix their cars while the race is red-flagged? expected B5.14.4; got B3.1.4, B3.5.4, B4.1.2, B5.14.2, B3.1.5
- `e052` Do laps behind the safety car count towards the race distance? expected B5.13.7; got B2.5.2, B2.3.2, B5.10.7, B5.10.2, B5.10.6
- `e054` What can the stewards do to a driver who causes trouble in qualifying? expected B1.9.4; got B2.2.3, B1.9.3, B2.4.3, B2.5.4, B1.3.3
- `e076` If a team settles a cost cap breach with the FIA, does the public find out? expected D8.10.5; got D8.10.3, D8.10.1, D9.7.2, D10.3.2, A8.2.8
- `e077` Can someone with ties to a team judge its cost cap case? expected D9.4.7; got D9.7.2, D8.6.6, D9.2.1, D8.10.1, D9.7.1
- `e078` Are decisions against an engine maker over its cost cap made public? expected E7.3.2; got E6.3.5, E7.4.2, E7.3.1, E6.6.1, E6.3.4
- `e080` What if a team's wind tunnel breaks down, does it get the lost time back? expected F4.2.5; got F4.11.2, F3.1.4, F3.1.2, F4.2.1, F4.2.4
- `e081` Does driving the car in practice count towards the limit on aerodynamic testing? expected F4.5.1; got Appendix B1, B11.2.7, B11.2.7, B4.2.1, C3.18.1
- `e082` Can the FIA come and look whether a team keeps its F1 staff apart from its other businesses? expected F6.1.2@2027, F6.2.12; got A5.7.3, A5.7.3, A5.7.3, A5.7.2, A5.7.3
- `e099` If a team changes its driver halfway through the year, does the new one get fresh engines? expected B8.2.5; got Appendix C5, B1.7.5, Appendix C5, B1.7.1, Appendix A6
- `e103` What happens to a driver whose car causes another warm-up lap? expected B5.9.4; got B5.15.3, B1.8.7, B1.8.8, B5.9.2, B6.3.7
- `e106` Who clears a broken-down car off the circuit? expected B1.5.2; got C8.7.1, C5.17.2, C5.17.1, C5.2.20, B1.8.8
- `e112` Can drivers open their wings all the way in the wet? expected B7.1.2; got C12.2.1, C6.3, C3.7.6, B5.3.3, C12.5.1
- `e114` Does a driver have to see a doctor after a big crash in a test? expected B11.8.2; got B1.9.2, C8.10, C8.9, B1.1.5, B3.1.5
- `e122` Can a team make its own version of a part that is the same for everyone? expected C17.3.4; got B3.5.5, A3.1.3, C17.2.3, C17.2.4, B3.1.4
- `e124` Must there be metal under the floor, the stuff that makes the sparks? expected C3.6.3; got C3.19.3, C5.10.2, C15.6.5, C15.8.3, C3.5.7
- `e125` Could an F1 car have a second way of steering, like pulling the wheel towards you? expected C10.5.2; got C9.2.1, B1.8.8, C12.5.1, C12.5.3, C10.5.4
- `e128` Who checks that teams stick to the budget cap? expected D8.1.2; got D9.2.1, D8.10.3, D8.11.4, D8.10.1, D4.1.1
- `e129` What if a team sends the FIA missing cost cap papers too late? expected D8.6.3; got D10.2.5, D10.2.1, D10.2.2, D10.2.4, D10.2.3
- `e130` Is a team to blame when somebody who works for it breaks the rules? expected A1.4.1; got B1.9.3, D11.1.1, A5.3.1, A5.7.2, D10.2.6
- `e132` Can the FIA change a rule for safety without asking the teams? expected A9.3.2; got A5.7.2, C17.1.5, B1.5.3, A9.5.4, A9.5.6
- `e133` What makes an engine maker's cost cap offence worse? expected E8.5.2; got E4.1.1, E6.6.1, E1.2.1, E6.2.1, E6.7.3

**Citation misses**

- `e052` Do laps behind the safety car count towards the race distance? expected B5.13.7; got B2.5.2, B5.10.7
- `e129` What if a team sends the FIA missing cost cap papers too late? expected D8.6.3; got D10.2.1, D10.2.2, D10.2.3, D10.2.4
- `e130` Is a team to blame when somebody who works for it breaks the rules? expected A1.4.1; got D11.1.1
- `e132` Can the FIA change a rule for safety without asking the teams? expected A9.3.2; got refused
- `e133` What makes an engine maker's cost cap offence worse? expected E8.5.2; got refused

**Judged not fully supported**

- `e098` Does a driver always get punished when two cars crash into each other? expected B1.9.3; got B1.9.3, B1.9.4 (partially_supported: The answer correctly identifies that penalties are at the discretion of the stewards and require a driver to be at fault. However, it cites Article B1.9.5 and specific penalty types which are not present in the provided passages.)
- `e130` Is a team to blame when somebody who works for it breaks the rules? expected A1.4.1; got D11.1.1 (partially_supported: The claim that the categories of breach do not apply to individuals is supported by the text, but it is incorrectly attributed to Article D11.1.1, which actually defines individual breaches, rather than Article D11.1.2.)
- `n004` Is there a limit on the wheel rims a car can use after qualifying in 2027? expected B8.3.1@2027; got B8.3.1 (unsupported: The passage specifies the limitation applies from the time a car is in Pre-Sprint or Pre-Race Parc Fermé, not from the time of qualifying.)
- `n020` Is the limit on wheel rims after qualifying new this year? expected B8.3.1@2027; got B8.3.1 (unsupported: The passage states the rule applies from the time a car is in Pre-Sprint or Pre-Race Parc Fermé, not from the time of qualifying.)

**Left something out**

- `e049` Can teams fix their cars while the race is red-flagged? Not stated: repair of genuine accident damage
- `e052` Do laps behind the safety car count towards the race distance? Not stated: yes, each lap counts
- `e070` What protects the driver when a car is hit from the side? Not stated: two impact absorbing structures on each side
- `e098` Does a driver always get punished when two cars crash into each other? Not stated: only if the driver was clearly wholly or predominantly to blame
- `e129` What if a team sends the FIA missing cost cap papers too late? Not stated: they may still be taken into account; late provision may be a Procedural Breach
- `r007` What does it cost a team to file an appeal in 2027? Not stated: a non-refundable fee of 30,000 euros
- `r014` Can a team lose championship points for breaking the cost cap? Not stated: a Material Overspend Breach, 2% or more over, brings a deduction of Constructors' Championship points

</details>
