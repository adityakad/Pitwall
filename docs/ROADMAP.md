# Roadmap

Where PitWall goes after the first 13 milestones. It starts from an audit of the live app, the code and the eval results on 22 December 2026; each phase lists what the audit found, what to change, and how we'll know it's done. Phases are ordered by how much they help someone using the app, and each one ships on its own.

| Phase | What changes | Status |
|---|---|---|
| 1. The living rulebook | A new interface: the rules as a car you can explore, and as a map | Done |
| 2. Answers you can trust | No false "from 2027" claims, everyday words understood, tables read properly | Done |
| 3. Explore the rules | Compare years word by word, jump to any article, share an answer | Done |
| 4. Fast and always up | Instant example answers, no quota surprises, tracing on | Next |
| 5. Show the work | Public eval results and a look inside each answer | |

## Phase 1: the living rulebook

**Found:** the interface worked but looked like any other chat box. The most interesting part, how the search finds the right articles, was invisible. One article quoted four times filled four cards. Coming back from an article lost the conversation.

**Changed**

- Every line of the regulations is a point of light, 10,984 of them. Technical rules form a car, each on the part it governs; sporting rules form the grid under it, spaced as Art. B5.1.2 says.
- Pick a part to see how many rules it has, read them, or ask a question about it.
- Asking a question takes the car apart into a map of the rulebook, where articles about similar things sit together. What the search found lights up, then what the answer cites.
- Progress is a set of start lights. One card per article holds all its quotes, each marked as checked.
- The open conversation is in the URL, so Back and reload return to it.
- Works by keyboard, on phones, in light and dark, with reduced motion, and without WebGL.

## Phase 2: answers you can trust

**Found**

- **False changes.** Two of the approved future versions are word for word the current rule (B2.5.2 and B5.2.2 for 2028), and most others change one sentence of a long article, but the prompt always asks for a "From 2027…" sentence. The live app said overtaking under a red flag "changes to the exact same rule text", and "From 2027 this changes to …" for the sprint pit exit time. Three of the eval's faithfulness misses (s014, s034, s056) come from this.
- **Page furniture.** Ten chunks contain text from a page's header or footer ("Issue 09 … ©2026 Fédération…").
- **Everyday words miss.** "How much does the car weigh?" is refused, although Art. C4.1 sets the minimum mass. "How many engines can a driver use in a season?" is refused too: the article says "Championship".
- **Tables are flattened.** The tyre allocation reads "Hard Specification 2 2 2", so the model has to guess which column is which.

**Also found on the way**

- **Deleted rules were being quoted.** The FIA publishes with its edits showing, and text extraction ignored the line through a deleted rule. PitWall explained a "Rain Hazard" procedure that no longer exists.
- **Limits without their exceptions.** "How many pu's can a driver take in 2026?" gave the extra unit allowed this year but not the limits it adds to, and two rewordings were refused.

**Changed**

- Struck-through text, headers and footers are left out, read from how each page is drawn and tagged. Tests run on the real PDFs, in CI too.
- Each later version is compared with the current rule in code. The model gets the exact difference, "2027 only" changes are understood, and a claimed change that nothing cited backs is taken out of the answer. Article pages show the same differences.
- A glossary adds the rulebook's words to a question before searching. It beat an LLM rewrite of the question, at no cost.
- Each item of a list and each row of a table can be found on its own. Tables keep their row and column names, in answers and on article pages.
- Articles that add to a limit, or limit it further, are read together with it.
- 35 questions in everyday language, written before the fixes.

**Done when:** no answer claims a change that isn't there (0 of 134), hit@5 on the new questions is at least 90% (30 of 31), and the existing scores don't drop (hit@5 80 to 84 of 85, citation accuracy 92.9% to 96.5%).

## Phase 3: explore the rules

**Found:** the browser is a list of links. The 2027 and 2028 versions are separate pages with nothing to show what differs. There is no quick way to jump to an article, and an answer can't be shared.

**Changed**

- An article that changes has a tab for each season, with the words that are new and the words that go marked against the season before. [One page](https://pitwall-web-one.vercel.app/regulations/changes) lists all 17 approved changes. The Technical Regulations print none yet, and the page says so.
- Ctrl or Cmd + K jumps to any article, chapter, definition or part of the car. It runs in the browser, so it works while the API is asleep.
- A link to an answer carries the answer, with a signature so that nobody can make one up. Its quotes are checked again when it is opened, and the page says so if the rules have changed since.
- Beside each article: its part of the car or its place on the map, and the five rules closest in meaning outside its own section.
- Defined terms are explained in place, by pointer, keyboard or finger. Article numbers in the text became links on the way.

**Done when:** you can go from "what changes in 2027?" to the exact words in two clicks. It takes one: "Changes" in the top bar.

## Phase 4: fast and always up

**Found**

- The example questions, the first thing most people click, call Gemini again after every restart. Answers took 1 to 16 seconds in local tests.
- The rate limiter keeps an entry for every address it sees: 50,000 made-up addresses stay in memory after the daily cap is reached.
- One failed Gemini call can fail the whole CI eval.
- Tracing is built but off on the live API, because its Langfuse keys aren't set.

**Change**

1. Build the example and car-part answers at deploy time, checked by the same quote verification, so they are instant and use no quota.
2. Bound the limiter's memory, with a test that floods it.
3. ~~Fall back to a second free model when the first is busy, and say so in the answer.~~ Done early: phase 2's evals used up the live app's quota for the day.
4. Let the CI eval retry a question that failed for reasons outside the app.
5. Turn on Langfuse (needs two keys on Render) and watch real questions for gaps.

**Done when:** every suggested question answers in under a second, even when the server was asleep.

## Phase 5: show the work

**Found:** the evals are the strongest part of the project, and a visitor to the live app never sees them.

**Change**

1. An evals page: the scores, every question with its result, and how they moved over time.
2. "How this was answered" on each answer: what each search method found, scores, timings, tokens and cost.
3. A preview image for shared links, a short screen recording in the README, and a licence.
4. A write-up of the decisions: why hybrid search won, why the reranker was dropped, what the evals caught.

**Done when:** someone can judge the engineering without opening the code.

## Rules for every phase

Free tiers only, no new paid service without asking. No secrets in the repository. Few dependencies. Tests are written with the code. Each phase ends with the evals run and the live app checked.
