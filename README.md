# PitWall

[![CI](https://github.com/adityakad/Pitwall/actions/workflows/ci.yml/badge.svg)](https://github.com/adityakad/Pitwall/actions/workflows/ci.yml) [![Eval](https://github.com/adityakad/Pitwall/actions/workflows/eval.yml/badge.svg)](https://github.com/adityakad/Pitwall/actions/workflows/eval.yml)

Ask a question about the FIA Formula 1 Regulations and get an answer that cites the exact article (e.g. *Sporting Regulations, Art. B6.3.6*), with the quoted text it relied on. It reads all six sections, from the car and the race to the cost cap and the summer shutdown. If the regulations don't support an answer, PitWall says so instead of guessing.

| | |
|---|---|
| Live demo | **[pitwall-web-one.vercel.app](https://pitwall-web-one.vercel.app)**: chat with follow-ups, the [whole rulebook](https://pitwall-web-one.vercel.app/regulations) for 2027 and 2026, one block per rule, [what changed between them](https://pitwall-web-one.vercel.app/regulations/changes), word by word, [every issue the FIA has put out](https://pitwall-web-one.vercel.app/regulations/log) since October 2024, [the car in numbers](https://pitwall-web-one.vercel.app/car), [the start of a race](https://pitwall-web-one.vercel.app/start) in 3D, [a daily question](https://pitwall-web-one.vercel.app/daily), and [verdicts on what happened in a race](https://pitwall-web-one.vercel.app/was-that-legal). The API is on Render's free plan, so the first question after 15 idle minutes waits for a cold start |
| API docs | [pitwall-r64n.onrender.com/docs](https://pitwall-r64n.onrender.com/docs) (`POST /ask`, `POST /ask/stream`, `GET /regulations/…`, `GET /health`) |
| In your own assistant | [Connect Claude, ChatGPT or a code editor](https://pitwall-web-one.vercel.app/connect) to `https://pitwall-r64n.onrender.com/mcp` |
| Eval results | [Live page](https://pitwall-web-one.vercel.app/evals), and in detail in [`evals/results.md`](evals/results.md): right on 282 of 294 questions: 98% citation accuracy, 98% faithfulness, 97% completeness, 100% refusal accuracy and no false rule changes on the deployed setup |

![PitWall in 19 seconds: points of light, one for each line of the regulations, form a Formula 1 car. A question is typed; the car dissolves into a map of the rules, with the cited articles in purple beside the answer and its checked quote. "How this was answered" shows where each search ranked every article. Then the page of changes: the car's parts light up where a rule is different in 2027. Last, the evals page: right 175 times out of 186](docs/demo.webp)

![The page of Art. B2.5.3, in force since 2027: tabs for the seasons, the words that go struck through and the new ones highlighted, and beside it the rule's place on the map with the rules closest in meaning](docs/screenshot-article.png)

![The start page: the driver's view of the grid, drawn in points of light. Four of the five red lights are on and colour the cars and the track; the card says to go when the lights go out](docs/screenshot-start.webp)

![The rulebook log: 2,423 blocks, one for each rule of 2027, in six groups from A to F. Those the FIA reworded on 10 December 2025 glow red, earlier ones have cooled down, and dots mark rules not written yet. Below, a bar for each of the sixteen days with new issues](docs/screenshot-log.webp)

**What to look at**

- **[The evals page](https://pitwall-web-one.vercel.app/evals)** shows how often it is right: 294 questions with known answers, 143 of them worded the way people ask, 23 that name a season and 31 about points, money and the factory, each with what PitWall said, and why it was marked wrong or what it left out. It also explains [what the numbers decided](https://pitwall-web-one.vercel.app/evals#decisions), such as hybrid search without a reranker.
- **Every answer explains itself.** Open "How this was answered" under one to see where each search ranked every article, what the model read, the tokens, the time and the cost ([an example](https://pitwall-web-one.vercel.app/answer/halo)).
- **Every citation is checked against the source.** The model must quote the passage it cites; quotes that aren't in that passage are dropped, and an answer with no verified quote becomes a refusal ([`answer/verify.py`](src/pitwall/answer/verify.py)).
- **Was that legal?** [Describe what happened](https://pitwall-web-one.vercel.app/was-that-legal), and a light panel beside the track shows the verdict: the rule that decides it and the penalty it names, both quoted word for word ([Was that legal?](#was-that-legal)).
- **The search is visible.** Asking a question turns the car into a map drawn from the app's own embeddings, where you can see what the search found and what the answer cites ([web app](#web-app)).
- **You can take the start.** [Forty minutes to lights out](https://pitwall-web-one.vercel.app/start) tells the last forty minutes before a race in 3D, each step with its article. Then five red lights, and your reaction time. Move too early and you get the false start rule ([web app](#web-app)).
- **The rules draw the car.** [The car in numbers](https://pitwall-web-one.vercel.app/car) puts every length, width and mass on the car with its article, and builds the 41 boxes the car has to fit in from the text of Appendix C2, for 2026 and 2027 ([web app](#web-app)).
- **There's a question a day.** [Three choices](https://pitwall-web-one.vercel.app/daily), the article that settles it, and the 25,528 lines of the rules spelling the answer ([web app](#web-app)).
- **Pages turn into each other.** The car, the map, the wall of rules, the question mark and the grid are the same lines of the rulebook, so from page to page each line flies to its next place ([web app](#web-app)).
- **It knows two seasons.** The 2027 rules are in force, and the 2026 ones are still there to look up. In between, rules were reworded, renumbered, added and removed. PitWall matches the articles by what they say, answers for the year you ask about, and shows [all 409 changes](https://pitwall-web-one.vercel.app/regulations/changes) on the car and word by word ([Two seasons](#two-seasons)).
- **It keeps itself up to date, and shows it.** PitWall looks at the FIA's page every day. [The rulebook log](https://pitwall-web-one.vercel.app/regulations/log) replays how today's rules got their words, block by block, and lists what each issue since October 2024 changed in the one before ([The rulebook log](#the-rulebook-log)).
- **It reads the documents properly.** The FIA publishes with deleted rules still on the page, struck through. PitWall reads how each page is drawn, so a deleted rule is never quoted, and tables keep their row and column names ([Ingestion](#ingestion)).
- **It doesn't invent rule changes.** What changed in 2027 and what will in 2028 is worked out in code by comparing the texts, and a claim nothing backs is taken out of the answer ([Rules for later years](#rules-for-later-years)).
- **Other AI assistants can use it.** An MCP server lets Claude, ChatGPT or a code editor search, read and compare the rules themselves. [Try its tools live](https://pitwall-web-one.vercel.app/connect), or read [how it works](#use-it-from-another-assistant).
- **An answer is a link.** Share one and the link itself carries it: nothing is stored, and a signature proves PitWall wrote it ([Shared answers](#shared-answers)).
- **Suggested questions answer at once.** The free host sleeps when nobody visits, so the 20 questions the page suggests are answered ahead of time by the same pipeline and shipped with the web app ([Prepared answers](#prepared-answers)).
- **CI runs the evals.** Every relevant push answers a 36-question subset with live Gemini calls and fails below a threshold in [`evals/thresholds.json`](evals/thresholds.json) ([CI](#ci)).
- **Visitors mark its homework.** "Was this right?" under each answer is kept with that answer's trace, and a wrong one becomes a draft of an eval question ([Observability](#observability)).
- **Tracing and cost per request.** Each request is a Langfuse trace with per-stage spans, token counts and an estimated cost ([Observability](#observability)).

What comes next, and the audit behind it: [`docs/ROADMAP.md`](docs/ROADMAP.md).

## Contents

[Architecture](#architecture) · [How an answer is made](#how-an-answer-is-made) · [Evals](#evals) · [Observability](#observability) · [Run locally](#run-locally) · [CI](#ci) · [Deploy](#deploy) · [Configuration](#configuration) · [Project layout](#project-layout) · [Known limits](#known-limits) · [Licence](#licence)

## Architecture

Two deployments, both on free plans: the web app on Vercel and the API on Render.

```mermaid
flowchart LR
  browser(["Browser"]) -- "pages" --> web["Next.js on Vercel<br/>chat, regulations browser"]
  web -- "regulations JSON,<br/>cached for an hour" --> api["FastAPI on Render<br/>retrieval, Gemini, quote check"]
  browser -- "questions and follow-ups,<br/>answers streamed back" --> api
```

The browser sends questions straight to the API (CORS), so the API's per-client limits see each visitor's own address and the answer streams without a hop through Vercel. Inside the API:

```mermaid
flowchart TD
  subgraph build["Build time: make download ingest index, or the Docker build"]
    direction LR
    pdf["FIA regulation PDFs<br/>pinned, sha256-checked"] --> chunker["Chunker<br/>one chunk per article,<br/>seasons compared"]
    chunker --> chunks[("chunks.jsonl<br/>3,138 chunks")]
    chunks --> embedder["bge-small<br/>embeddings"]
    asked[("asked.json<br/>8,600 everyday questions,<br/>written ahead of time")] --> embedder
    embedder --> qdrant[("Qdrant<br/>embedded")]
  end

  question(["POST /ask"]) --> guard{"Cached, or<br/>over a limit?"}
  guard -- "new question" --> glossary["Glossary<br/>adds the rulebook's words"]
  glossary --> retrieve["Hybrid retrieval<br/>in the season asked about,<br/>BM25 + vector search,<br/>reciprocal rank fusion: top 6"]
  build -. "BM25 index, vectors" .-> retrieve
  retrieve --> context["Context<br/>other years' versions,<br/>articles that add to these"]
  context --> gemini["Gemini<br/>JSON answer with<br/>a quote per citation"]
  gemini --> verify{"Is each quote<br/>in its passage?"}
  verify -- "yes" --> changes["Take out changes<br/>nothing backs"]
  changes --> answer(["Answer + cited articles"])
  verify -- "no quote verified" --> first{"First try?"}
  gemini -- "model: not in<br/>these passages" --> first
  first -- "yes" --> again["Second look<br/>search in the rulebook's words,<br/>and the rules next to<br/>what is found"]
  again --> gemini
  first -- "no" --> refuse(["Refusal"])
  guard -- "cached" --> answer
  gemini -. "spans, tokens,<br/>cost, latency" .-> langfuse["Langfuse"]
```

Everything except Gemini and Langfuse runs inside one process: Qdrant is embedded, with its vectors in a file, and the embedding model runs on CPU through ONNX, so the Docker image needs no other service. The evals and CI drive the same `Answerer` the API uses.

| Stage | Code | Notes |
|---|---|---|
| Download and parse PDFs | [`ingest/`](src/pitwall/ingest/) | struck text and page furniture dropped, tables kept, article-level chunks, the seasons' rulebooks matched and compared |
| Retrieval | [`retrieval/`](src/pitwall/retrieval/) | `bm25`, `vector`, `hybrid`, `hybrid_rerank` behind one interface, with the glossary in front, over one season's rules |
| Answer and refusals | [`answer/`](src/pitwall/answer/) | context, prompt, Gemini call, quote verification and repair, change check |
| HTTP API and page | [`api.py`](src/pitwall/api.py), [`static/`](src/pitwall/static/) | FastAPI; cache and rate limits in [`limits.py`](src/pitwall/limits.py) |
| Tracing and cost | [`tracing.py`](src/pitwall/tracing.py), [`pricing.py`](src/pitwall/pricing.py) | Langfuse spans; never fails a request |
| Evals | [`evals/`](src/pitwall/evals/) | runner, metrics, LLM judge, report, CI threshold check |

## How an answer is made

### Source documents

| Section | 2026 | 2027 |
|---|---|---|
| A: General Provisions | Issue 03, 25 June 2026 | Issue 01, 10 December 2026 |
| B: Sporting | Issue 09, 1 October 2026 | Issue 02, 10 December 2026 |
| C: Technical | Issue 21, 19 October 2026 | Issue 05, 10 December 2026 |
| D: Financial, F1 teams | Issue 08, 1 October 2026 | Issue 01, 10 December 2026 |
| E: Financial, power unit manufacturers | Issue 07, 19 October 2026 | Issue 01, 10 December 2026 |
| F: Operational | Issue 11, 1 October 2026 | Issue 02, 10 December 2026 |

The PDFs are not committed. `make download` fetches the exact issues pinned in [`data/sources.json`](data/sources.json) from fia.com and checks their sha256.

### A new issue

The FIA publishes new issues without PitWall hearing of them: 21 of the 2026 Technical Regulations by October. Once a day [a workflow](.github/workflows/rulebooks.yml) compares the FIA's own list with the pinned files. When there is something newer, it prepares the whole update and opens a pull request. **Nothing on the site changes until a person merges it.**

1. It reads the new issue and puts it in the place of the old one ([`update.py`](src/pitwall/update.py)), has [everyday questions](#retrieval) written for the rules that changed, then builds the index and everything the web app shows of the rules again.
2. Prepared answers stay if the model would be given the same words as before: only the issue's number and the pages may differ ([`labels.py`](src/pitwall/labels.py)). The others are written again, and the report shows the new answer beside the old one. A question of the day whose quote no longer stands is taken out, and the table above gets the new issue.
3. It adds the issue to [the rulebook log](#the-rulebook-log).
4. The pull request says [what changed, word by word](src/pitwall/ingest/review.py), and what that touches: numbers people know, test questions whose expected answer may be out of date, article numbers in the code that now stand for something else. It also lists the words that no rulebook had before, because that is where a misread letter shows. The FIA's files do that: some draw "ff" as one shape and don't say which letters it stands for ([`letters.py`](src/pitwall/ingest/letters.py)).
5. The tests and both evals run on it.

If the repository doesn't let Actions open pull requests (Settings → Actions → General), it opens an issue with a link that does.

`make update REHEARSE=2026-sporting` goes through the same steps with the current issue, as if it had just come out. The result has to be exactly what the repository already has. A rulebook for a new season is only reported: that needs work by hand.

### The rulebook log

The FIA leaves earlier issues on its page: 62 of them by January 2027, back to October 2024. `make log` ([`rulelog.py`](src/pitwall/rulelog.py)) reads each one, compares it with the one before, and writes what it changed to [`web/data/`](web/data/): a line for each issue, a file with its changes, and for each rule of today the issues that changed it. The first rulebook of a new season is compared with the one it was written from. After that only new issues are read, and `make log AGAIN=2026-sporting` works the latest one out again, which has to give the same files.

- **The comparison is the one a person approves updates with** ([`review.py`](src/pitwall/ingest/review.py)): rules are matched by what they say, so one that only gets another number isn't a change, and an edit shows with the words around it.
- **It was checked against the FIA's own marks.** The FIA prints what it changes in pink. 634 rules have a pink passage of 18 letters or more that can be traced to one rule, and the log lists 591 of them as changed. In the other 43 the words are the same as in the issue before, so that pink was left over from an earlier change. Shorter marks, like "F1" put before "Car", weren't part of this check. Of the changes without a long pink passage, 34 picked at random were looked up in both issues, and all were real.
- **Three issues have no comparison.** The first rulebooks about money number their articles in another way ("5.1 (k)"), so nothing matches there. The log says so instead of guessing.

### Ingestion

`pitwall.ingest` turns each PDF into article-level chunks:

- **Deleted rules are dropped.** The FIA publishes with its edits showing: a deleted rule stays on the page with a line drawn through it, and plain text extraction can't tell. [`layout.py`](src/pitwall/ingest/layout.py) reads the page's drawing commands and leaves out text with a line through it: about 5,000 characters in the 2026 Sporting and Technical documents and 16,500 in the 2027 ones. For 2026 that matched an independent check with PyMuPDF character for character. The 2027 files often draw the old and the new number as one piece of text ("350 375 kW"), so the line's ends decide which characters go. Before this, PitWall explained the "Rain Hazard" rule, which no longer exists. Most of that text is a word or a clause that was replaced; a rule that is gone entirely goes into `deleted.json` with its name and page ([`deleted.py`](src/pitwall/ingest/deleted.py)), so PitWall can [say so](#when-it-refuses) when someone asks about it.
- **Tables keep their rows and columns.** They are read from the PDF's own tags and stored as Markdown rows. The model sees each value beside its column's name ("Soft Specification | Standard Format Competition: 8"), and a table split over pages or chunks repeats its headings.
- **Headers and footers are dropped** by their tags in the PDF, not by guessing from their position.
- Article ids are the rulebook's own, with the section letter: `B1.7.4`, `C3.10`. Each chunk is the deepest numbered unit, so a citation names the exact clause, and it keeps its heading (`Changes Of Driver`), heading path, PDF page range, document and issue.
- Contents pages are dropped. A line that starts with an article id only opens a new chunk if the id plausibly follows the previous one; this keeps wrapped cross-references ("…Article ⏎ B5.9 will be followed.") and summary-table rows inside their article.
- Definitions appendices give one chunk per defined term (`Appendix C1`, "Aerodynamic Seal").
- Texts of another season than the one in force carry the seasons they apply to (`applies_from`, `applies_until`), so they never shadow the current rule. A text that came in after 2026 has its year in its id, such as `sporting:B2.5.2@2027`, and keeps that id when its season begins: links and saved answers stay right. Later texts come from that season's own rulebook, or from the appendix of *approved changes for subsequent years* (today 2028). [`changes.py`](src/pitwall/ingest/changes.py) works out what each one changes ([below](#rules-for-later-years)).
- Articles longer than 2000 characters are split at line breaks into parts that keep the same article id. A titled topic inside a long appendix ("1.4 Power unit maximum supply price") starts a part of its own.

Tests on the real PDFs, which CI downloads, check that every sub-article in each table of contents ends up in a chunk, and that no header, footer or deleted rule does.

### Two seasons

About a sixth of the rules differ between 2026 and 2027: 255 are reworded, 113 are new, 28 keep their words under another number and 13 are gone. [`editions.py`](src/pitwall/ingest/editions.py) fits one rulebook into the other:

- **Matched by text, not by number.** When an article goes, the ones after it move up: Art. B8.2.7 is the rule on changing teams in 2026 and the one on seals in 2027. Articles are paired by how much of their wording they share; number and heading only break ties. Compared by number, a rule that only moved would look rewritten, and so would the one whose place it took.
- **Repeated rules are stored once.** Five in six 2027 rules are word for word the 2026 ones. They stay one entry that remembers the page of both PDFs, so a citation can say "The same in 2026". Only the others get a version of their own, which keeps the index small enough for the free host.
- **One season is searched at a time.** With both in one index, two versions of a rule competed for the same places and scores fell for questions about 2026. The year in the question now picks the rules to search ([`seasons.py`](src/pitwall/retrieval/seasons.py)); without one it's the season in force. A rule that exists only in the other season stays findable, because "that ended with 2026" can be the answer.
- **Texts announced for 2028** are printed in an appendix without their chapter. They are filed under the chapter of the rule they change; before that, "How heavy must the power unit be in 2028?" didn't find its article.

- **A season begins with one line.** `"season"` in [`data/sources.json`](data/sources.json) says which rulebook is in force, and [`web/lib/season.ts`](web/lib/season.ts) says it to the web app; a test checks that they agree. Everything else follows: which text is "now", what a question without a year is about, the wording of the pages. The same rules carry the same ids before and after, which a test checks as well.

Tests on the real PDFs check the counts, the renumbered rules and the numbers shown on the page of changes.

### Six sections

The first version read only the Sporting and Technical Regulations, and refused "What is the cost cap?". Reading the other four took it from 14,764 lines to 25,538, on the same free host. Both were measured before the change was kept:

- **Search.** On the 131 older questions that the rules answer, hit@5 went from 98.5% to 96.9%: two questions lost their article to rules from the new sections. On the 30 about the new sections it was 86.7% at first. The people who ask say *budget cap*, *salaries* and *summer break*; the rules say *Cost Cap*, *Consideration* and *Shutdown Period*. With those in the [glossary](src/pitwall/retrieval/glossary.py), it is 96.7%. The questions were written and committed before that. With the later changes to search it is 97.5% over all 161.
- **Tried and left out:** weighting whole sections, a keyword index per section, the section's name in the indexed text, abbreviations written out in it, and one place per article in the ranking itself. None did better overall, or by one question at most.
- **Memory.** With all that text the app needed 538 MB, more than the free host's 512. The rules are now loaded once, for search and for the browser, Qdrant holds only ids beside its vectors, and those are read from a file in small batches ([`vector.py`](src/pitwall/retrieval/vector.py)). It peaks at 414 MB (27 of them are the MCP server), less than the 435 MB it took with two sections.
- **Definitions stay at home.** The general and financial rules define everyday words such as "Control" for their own use, so a term is only explained with a definition that applies to the section it appears in ([`annotations.py`](src/pitwall/annotations.py)).

### Retrieval

Four setups share one interface, `Retriever.search(query, k) -> list[RetrievedChunk]`, so the API and evals switch between them with one setting (`RETRIEVAL_SETUP`):

| Setup | How it works |
|---|---|
| `bm25` | BM25 (`rank-bm25`) over Snowball-stemmed tokens; article ids like `b1.7.4` stay single tokens |
| `vector` | `BAAI/bge-small-en-v1.5` embeddings (384-d) in Qdrant, cosine similarity |
| `hybrid` | top 100 from each, merged with reciprocal rank fusion (k=10, vector ranks weighted 1.5): rank-based, so no score normalisation |
| `hybrid_rerank` | hybrid top 30 re-scored by the `ms-marco-MiniLM-L-6-v2` cross-encoder |

`hybrid` is the default and the deployed setup. On the full eval it matched `hybrid_rerank` on answer quality, it skips the ~0.9 s rerank, and it needs about 150 MB less memory, which matters on a 512 MB free host.

**Everyday words.** People ask what a car *weighs* and how many *engines* a driver gets in a *season*; the regulations say *mass*, *Power Unit* and *Championship*. A small [glossary](src/pitwall/retrieval/glossary.py) adds the rulebook's words to the question before searching. It was measured against having an LLM rewrite the question, on the 31 answerable everyday questions and the 85 older ones (hit@5):

| Search with | Everyday words | Rulebook's words |
|---|---|---|
| the question as asked | 21 / 31 | 81 / 85 |
| an LLM rewrite of it | 24 / 31 | 77 / 85 |
| the question, plus an LLM rewrite | 26 / 31 | 80 / 85 |
| the question, plus the glossary | **28 / 31** | 82 / 85 |
| both | 28 / 31 | 81 / 85 |

The glossary found more, and costs no extra call, wait or quota. Its terms were chosen looking at only half of the everyday questions. The held-out half scored 15 / 16, though one of those 16, about MGU-Ks, had been reported from the live app and was fixed on purpose. Setups named `…_plain` (such as `hybrid_plain`) run without it.

**Questions written ahead of time.** A hand-written list only knows the words somebody thought of. So a language model has read each of the 2,318 rules once and written down what fans would type to find it, 8,600 questions in all ([`asked.py`](src/pitwall/retrieval/asked.py), kept in [`data/asked.json`](data/asked.json)). A visitor's question is compared with these as well as with the rules. They are only searched: they are never shown, and the model that answers gets the rule itself. This is how often the right rule is among the passages that model reads, before and after, together with 12 more entries in the glossary:

| Questions | Before | After |
|---|---|---|
| 85 in the rulebook's words | 85 | 85 |
| 170 others, most in everyday words, in view while this was built | 150 | 167 |
| 59 new ones in everyday words, in view | 44 | 55 |
| **59 new ones, held out and measured once** | **39 (66%)** | **45 (76%)** |

The last row is the one to believe. On those, the written questions found five more, and the 12 glossary entries one. On the questions in view the entries found twelve, which is why that isn't the number to go by. What was tried and left out:

- *A vector for each written question*, and not one for all of a rule's. It found no more and needs three times the memory.
- *Questions for definitions.* "What is the cost cap?" is what anyone would ask of that term, and its definition then came before the article with the amount.
- *The written questions in the word search as well*, or as a third list to merge, or another weight for the vectors: no better. Another embedding model, `snowflake-arctic-embed-s`, was much worse.

Writing them costs the live app nothing: a free model does it that PitWall doesn't use otherwise (`make asked`, Gemma 4), and they are kept by the text of the rule, so a new issue of the rulebook needs new ones only for what changed. `make eval-search` measures all this again in half a minute and without an LLM call ([`evals/search.md`](evals/search.md)), and CI runs it before every eval.

**Abbreviations.** Someone asks about *demonstration events*, and the rule about them only says *DE*. Word search therefore also looks for the short form, taken from [the rulebook's own definitions](src/pitwall/abbreviations.py), where the rules use it more than the full name. For *Power Unit* they don't, and adding *PU* made search worse.

**What the model reads.** Hit@5 counts the first five results, but what counts for an answer is whether the right rule is among the passages the model gets. For 3 of 161 questions it wasn't. Two changes to [how the passages are chosen](src/pitwall/answer/context.py) helped. An article that is read whole takes one place, however many of its parts were found, so the next results move up. And a result just below the cut is read as well if it names the best one: Art. B8.2.8 gives the grid penalty for one engine too many, and Art. B1.9.7 says that penalties under Art. B8.2 can't be appealed. With these, the abbreviations and a few more everyday words, the right rule is there for all 161, and for 140 of 143 rewordings of them (135 before), with 5% more text to read. Those questions were in view while this was built; on 16 new wordings it went from 7 to 11, two of them after a last change to the glossary made with their results in view. When 2027 became the season in force, it was missing for three of 167 at first: a rule with new words around it, a rule marked less clearly as new, and a price at the end of a long passage about something else. It is there for all 167 now.

**Long lists.** Art. B8.2.2 limits seven parts of the power unit, so as a whole it isn't about any one of them, and "how many MGU-Ks?" didn't find it. Each item of a list and each row of a table therefore gets [an embedding of its own](src/pitwall/retrieval/items.py), and a match counts for its article. With this, hybrid reaches 29 / 31 and 83 / 85.

Each result keeps every stage's score (`{"bm25": …, "vector": …, "rrf": …, "rerank": …}`) for tracing. BM25, the embedder and the reranker all see the chunk with its heading path and title prepended, so a short clause like "B1.7.1 …" still carries "Changes Of Driver".

Models run locally through [fastembed](https://github.com/qdrant/fastembed) (ONNX, CPU, no torch; ~150 MB in total) and download from Hugging Face on first use. Qdrant runs inside the app by default, filled at startup from the vectors that `make index` saves in `data/qdrant`; set `QDRANT_URL` to use a Qdrant server (`docker compose --profile qdrant up -d qdrant`) or Qdrant Cloud. Unit tests use a fake embedder and reranker with in-memory Qdrant; `make test-integration` runs the real models.

### Answering and refusals

`POST /ask {"question": "..."}` retrieves the top 6 chunks, adds the rest of long articles, their versions for other years, up to two articles that add to or limit them, and up to two definitions that hold a date, amount or percentage the rule leaves out ([`meanings.py`](src/pitwall/answer/meanings.py)). It asks Gemini (temperature 0, structured JSON output, thinking level `medium`) for an answer with a verbatim quote per citation, then checks it before returning.

**Abbreviations are named in code.** The rules are full of them, and the model spelled one out from its initials: a TTCS became a "Timed Track Competition Session". It is a Total Time Classified Session. No quote could show the mistake, and the judge missed it. So the model is told the rulebook's own names, and a wrong one in the answer is put right.

A real response (`hybrid`), abridged:

```json
{
  "question": "How many MGU-Ks can a driver use in a season?",
  "answer": "At most 2 MGU-Ks (Art. B8.2.2), and one additional unit for each of the Power Unit elements listed in Article B8.2.2 a. to f. in the 2026, 2027 and 2028 Championship or if supplied by a PU Manufacturer who has not supplied Power Units in 2026 and is in its first year of supplying Power Units (Art. B8.2.3).",
  "refused": false,
  "refusal_reason": null,
  "cited_article_ids": ["B8.2.2", "B8.2.3"],
  "citations": [
    {"article_id": "B8.2.2", "title": "Power Unit Limitations & Usage", "page": 65, "applies_from": null, "applies_until": null,
     "quote": "2 MGU-K: MGU-K, for the purposes of this Article, will be considered to be all the components respectively listed as “MGUK” and “INC” in the “PU Element” and “Sealed Perimeter” Columns in Appendix C4."},
    {"article_id": "B8.2.3", "title": "Power Unit Limitations & Usage", "page": 66, "applies_from": null, "applies_until": null,
     "quote": "Each driver will be permitted to use an additional unit for each of the Power Unit elements listed in Article B8.2.2 a. to f. in the following conditions:"}
  ],
  "dropped_claims": [],
  "dropped_quotes": [],
  "read": [
    {"article_id": "B8.2.2", "title": "Power Unit Limitations & Usage", "ranks": {"bm25": 35, "vector": 2, "rrf": 2}, "added": null},
    {"article_id": "B8.2.3", "title": "Power Unit Limitations & Usage", "ranks": {}, "added": "related"}
  ],
  "search_terms": ["Championship", "MGU-K"],
  "retrieval_setup": "hybrid",
  "usage": {"model": "gemini-3.5-flash-lite", "input_tokens": 3808, "output_tokens": 2184, "cost_usd": 0.0066024},
  "latency_ms": 7717.1,
  "timings_ms": {"retrieval": 36.1, "generation": 7672.9, "verify": 3.2},
  "cached": false
}
```

### Rules for later years

An answer also says what the rule becomes in a later season, today 2028. Both texts are whole articles, so a model asked to say what's new can present an unchanged sentence as a change. PitWall doesn't leave that to the model:

- **Compared in code, sentence by sentence.** The model gets the difference, such as `from 2028: "three (3) ICE" becomes "four (4) ICE"`, or is told that nothing changes. The same differences are shown on article pages.
- **A change can last a year.** The minimum race distance was 305 km in 2026, is 290 km in 2027, and will be 305 km again from 2028.
- **A new number isn't a new rule.** The model is told when a rule only moved ("it was Article B8.2.9 before"), or isn't in the other rulebook at all.
- **What is over is still a rule of its season.** "How long was a race in 2026?" is answered from the 2026 rules. "Did it get more expensive to file an appeal this year?" needs both seasons, so both are read, with a list of what changed, what is new and what ended, made in code. A rule that ended is marked as such, so it's never given as today's.
- **Checked afterwards.** A sentence that says a rule changes in a later year is removed unless that year's version is among the cited passages or the computed changes. Removals are listed in the response (`dropped_claims`), and the eval counts any that get through as *false changes*. The rule's own words don't count as such a claim ("this limit may be amended by the Race Director").
- **A deleted sentence can be quoted.** Its only trace in the next rulebook is the note about the change. When the model quotes that note, the words of the rule in it are checked against the version that has them, and that one is cited.

An article that others add to or limit is given to the model together with them. "How many power units may a driver use?" needs Art. B8.2.2 for the limits *and* Art. B8.2.3 for the extra ones: "In the 2026, 2027 and 2028 Championship" is a condition every driver meets, and code works that out for the season asked about, because the model kept missing it. A long article that is stored in up to five parts is given whole. That wasn't so at first for the costs that don't count towards the cost cap, one list in five parts: PitWall read the last part and said that advertising isn't on it, when it is item a. Of an even longer article, or a big table, only the part that was found is given, with the cuts mended. Its first and last sentence are whole. It says what it is a list of, as "must be excluded" stands above the first item only. And it says that the list has other items.

"One more in the 2027 Championship, or if the manufacturer is new" leaves it to the visitor to see that the first half is met by everyone this year. The model was told, and still forgot to say so in two of seven answers. Code knows the season, so code adds it: "so for every driver". Another thing it forgets is a list it has just announced ("according to the following table"). A short one is added from the rule.

### When it refuses

PitWall refuses rather than guesses, at three points:

| Check | When it refuses | `refusal_reason` |
|---|---|---|
| Retrieval gate (`hybrid_rerank` only) | best cross-encoder score below `REFUSAL_MIN_SCORE` (-8); no LLM call | `no_relevant_text` |
| Model judgement | the model reports the passages don't contain the answer | `not_supported` |
| Quote verification | no citation quotes its passage verbatim (case, whitespace, typographic quotes and words cut by a line break ignored; a table row counts as a quote) | `unverified_citations` |

When one of these happens and the question names a rule the FIA has deleted, that is the reason given (`deleted_rule`): "The FIA has deleted the 'Rain Hazard' rule, so it no longer applies", with the page of the PDF where it is crossed out. The web app shows the rule the way the PDF does, with a line through it. The sentence is written by code from what ingestion found. Deleted text is never searched, given to the model or cited. If the rules do answer a question that also names a deleted one, the answer stands and the deleted rule is shown beside it.

**A second look first.** On questions it had never seen, most of PitWall's mistakes were refusals although the rules do have the answer, and in all of them the search hadn't found the rule. Whoever asks "Can teams fix their cars while the race is red-flagged?" shares no word with "work during a suspension". So before it refuses, it looks again ([`look_again`](src/pitwall/answer/service.py)):

1. A small model says what a rule about this would be about, in two short searches in the rulebook's words ([`wording.py`](src/pitwall/answer/wording.py), as for "Was that legal?"). It never answers, and its words are only searched with.
2. The results are put together with the first ones. The rules next to them, in the same sections, are read as well: that is where the answer stood in five of the first seven cases it solved (the search found D8.10.1 and D8.10.3, the answer is in D8.10.5).
3. The model answers from these, and every quote is checked as always. If the answer isn't there either, PitWall refuses.

On the 294 test questions, 19 that the rules do answer needed a second look. It answered 17 of them, all from the right rule, and none of the 39 that have to be refused.

This takes two more calls and more time (half of these answers took less than 7.8 seconds, half of the others less than 4.9), but only for questions that would otherwise get no answer. If it fails, for example because a quota is used up, the first refusal stands. "How this was answered" under each answer shows the second search and what it found.

Citations whose quote isn't in the cited passage are dropped even when others survive, so every returned snippet exists in the regulations.

**Quote repair.** Models sometimes miscopy a long quote by a single word (seen live: "must use at / at least" where the PDF wraps "must use at / least"). That refused a correctly grounded answer in 4 of the 12 attempts observed on that question. If a quote of 8+ words differs from a window of its passage by at most one word per 20, and no changed word contains a digit, the citation is kept with the **passage's own text** swapped in. A changed number is never repaired, because in regulations the number is the rule. Repairs are counted in the `verify` span. The rulebook's quotation marks come back the same way: the model writes hyphens around a term like “INC”, and that was behind every quote thrown out in the last full test.

**Lists.** A long list is often quoted by the start of each item: "no more than: a. 3 engines (ICE) b. 3 turbochargers (TC)". That is accepted when every part is word for word and in order, and is shown with "…" wherever text was left out. Quotes that fail are returned as `dropped_quotes`, so the evals show what was thrown away.

**What happens if …?** "What happens if a driver overtakes off the track?" was refused, although the rule was among the passages: it never says "overtake", only "lasting advantage", and names no penalty. So a question about what a driver did, and what follows from it, now uses the same list of usual incidents as "Was that legal?" below ([`incidents.py`](src/pitwall/answer/incidents.py)). The model gets the rule on it, a line on what a place gained off the track is in that rule's words, and, if the rule names no penalty, the list the stewards choose from in that session. Code also decides how the answer opens, as the rule says it: the one on leaving the track forbids keeping a place, but orders nobody to give it back (so "Does a driver have to give the place back?" gets neither a yes nor a no), and the one on blame forbids nothing.

### Was that legal?

Someone describes what they saw ("The driver ahead got a wheel loose and the team sent the car out anyway"). [`stewards/`](src/pitwall/stewards/) finds the rule, says whether it was allowed, and shows the penalty. The model only proposes; what is shown is checked by code:

- **Finding the rule.** Nobody who saw a dog in the pit lane writes "the presence of animals is forbidden". For the usual incidents, such as a jumped start or a cut chicane, the rule is found by a phrase of its own text ([`incidents.py`](src/pitwall/answer/incidents.py)). For all others a small model first says what a rule about it would be about ([`wording.py`](src/pitwall/answer/wording.py)), and that is searched for next to the visitor's own words. On the 28 incidents that showed the gap, the model then read the deciding rule 27 times instead of 21.
- **The penalty comes from the rule.** [`penalties.py`](src/pitwall/answer/penalties.py) reads what a sentence of the regulations imposes, a 10-second penalty, a grid drop or a fine. A penalty is only shown with the sentence that names it, and one that stands under another letter of the article is left out. Many rules name none: then the page shows the list the stewards can choose from in that session, and says so.
- **Four outcomes:** not legal, legal, it depends, and not in these rules. If a fact is missing that would change the verdict, the page asks for it, and one click judges again with it.
- **What it doesn't have.** How drivers may race each other and how people behave towards officials is mostly in the FIA's International Sporting Code, which isn't among PitWall's documents. It says that instead of guessing.
- **Nobody is named.** If a description names a driver or a team, the verdict says "the driver" and "the team". The page calls it PitWall's reading of the rules, not a decision of the stewards.
- **The rest is shared** with the answers: the quote check, the season in the description, the limits per visitor, traces, signed links and "Was this right?". The eight examples are judged ahead of time (`make verdicts`), and a test checks their quotes against the PDFs.

How often it is right: [Verdicts on incidents](#verdicts-on-incidents).

### API

| Endpoint | What it returns |
|---|---|
| `POST /ask` | one answer as JSON (above). Add `history` (earlier turns) to ask a follow-up |
| `POST /ask/stream` | the same, as server-sent events: each stage as it starts, the retrieved articles, then the answer |
| `GET /regulations` | the indexed documents, with links to the official PDFs |
| `GET /regulations/{document}/contents` | chapters, sections and articles in reading order; `?season=2027` for the later rulebook |
| `GET /regulations/entries/{id}` | one article in full (parts joined), its text in each season with the words that differ, the defined terms and articles it mentions, and its neighbours |
| `GET /regulations/changes` | every rule that changes in a later season: reworded, new, renumbered or removed, with short passages around the words that differ |
| `GET /regulations/changes/numbers` | the numbers people know (race distance, motor power, …) in each season, read from the rules' own text |
| `GET /regulations/search?q=` | an exact article id first ("B1.7.1", "Art. C3.10"), then hybrid retrieval; no LLM call |
| `GET /shared/{token}` | the answer a share link carries |
| `POST /verdicts`, `POST /verdicts/stream` | was what someone describes legal: the outcome, the rule and the penalty, with quotes ([below](#was-that-legal)) |
| `GET /verdicts/{token}` | the verdict a share link carries |
| `POST /feedback` | whether an answer was right, kept with its trace ([Observability](#observability)) |
| `POST /mcp` | the rules as tools for other AI assistants ([below](#use-it-from-another-assistant)) |
| `GET /health` | ready or not, and why |

**Follow-ups.** Retrieval sees one query, so a follow-up like "and what if they use more than that?" is first rewritten into a standalone question by a second, smaller model call (`CONDENSE_MODEL`; a different model, so it draws on its own free quota). The rewrite only resolves references. The answer still comes from the retrieved passages and is still quote-checked. The response carries `standalone_question`, and the rewrite has its own trace span and cost. If the rewrite fails, the previous question is prefixed instead, so the request still goes through. Follow-ups are never served from the cache, because their meaning depends on the conversation.

**Streaming.** The stream reports progress (`condensing`, `retrieving`, the articles found, `generating`, `verifying`). The answer text itself arrives whole, after its quotes are verified, because streaming tokens would show citations that might then be dropped. Rate limits give a 429 before the stream starts.

#### Use it from another assistant

`/mcp` is an MCP server ([`mcp_server.py`](src/pitwall/mcp_server.py), on the [official SDK](https://github.com/modelcontextprotocol/python-sdk)). An assistant that connects brings its own model, so PitWall makes no Gemini call for it.

| Tool | What the assistant gets |
|---|---|
| `search_rules` | the rules closest to a topic, word for word, from the same search as the app's |
| `read_rule` | one article in full, what becomes of it in later seasons, the words in it that the rules define, and the rules that name it: an exception often stands in one of those. A heading ("B5") lists the rules under it |
| `compare_seasons` | the words that change, and the text of each season |
| `list_changes` | how many rules change in each chapter, or the changes of one chapter |

```bash
claude mcp add --transport http pitwall https://pitwall-r64n.onrender.com/mcp   # Claude Code
uv run python -m pitwall.mcp_server                                             # or on your own machine: no key needed
```

The [web app's page](https://pitwall-web-one.vercel.app/connect) has the steps for other assistants, and calls the tools from the browser.

- **Every rule comes with its number, page, season and a link to the FIA's PDF**, so that the assistant can cite it and a person can check it.
- **A mistake is explained.** Asked for an article that only existed in 2026, the tool says so and gives the name to use, so the model can put it right by itself.
- **Each request stands alone.** There is no session to lose when the free host stops between two calls. Clients that speak an older version of the protocol work too; a test covers both.
- **Other websites can't call it from their visitors' browsers.** Only the web app may. A request is at most 64 KB and a result about 24,000 characters.

#### Shared answers

There is no database, so a link to an answer has to hold the answer. Each response carries `share`: the question, the answer and its quotes, compressed and signed (HMAC-SHA256 with `SHARE_SECRET`), usually 250 to 650 characters. `/answer/{token}` on the web app opens it.

- **Nobody can make one up.** Without the signature, anyone could put words in PitWall's mouth on PitWall's own site. It is checked before anything in the link is unpacked.
- **It is checked again when opened.** Titles, pages and seasons come from the regulations as they are now. If a quote is no longer in them, the page says the rules have been updated since.
- Without `SHARE_SECRET` everything else works, and answers have no Share button.

#### Prepared answers

The six example questions and the question for each of the 14 car parts ([`suggested.json`](web/data/suggested.json)) are what most visitors click first. `make answers` runs them through the same retrieval, model and quote check as any other question and writes [`answers.json`](web/data/answers.json), which is committed:

- **The web app ships them**, so they appear in about a tenth of a second and work while the API is asleep. The answer says when it was prepared and by which model.
- **The API serves them too**, without counting them towards any limit. At startup it checks every quote against the regulations it holds and leaves out an answer whose quotes are gone. A test does the same with the real PDFs, so new regulations can't ship with old answers.
- **They cost quota only when they change.** An answer is made again when its question or the prompt changes, or on request: `make answers ANSWERS_ARGS="--again halo,fuel"`. One that refuses when it shouldn't, or loses a quote to the check, is reported and not saved.

#### Asked before, in other words

A question that was answered already shouldn't cost another call because it is worded differently. Embeddings are the usual way to notice, with a similarity above which two questions count as the same. No such line exists here: "When does the pit exit open before the race?" and "When does the pit exit close before the race?" are 0.97 alike. `make eval-rephrased` measures it on 148 rewordings and 618 lookalikes ([`same_question.jsonl`](evals/same_question.jsonl)):

| Same question if | Rewordings recognised | Lookalikes mixed up |
|---|---|---|
| similarity ≥ 0.85 | 113 of 148 | 217 of 618 |
| similarity ≥ 0.90 | 91 of 148 | 89 of 618 |
| similarity ≥ 0.95 | 45 of 148 | 13 of 618 |
| **the words agree** (used) | **83 of 148** | **0 of 618** |

- **The words decide** ([`rephrased.py`](src/pitwall/rephrased.py)). Question phrasing goes, words for the same thing become one ("weight", "how heavy", "mass"), and all that is left has to match, the season included. A word it doesn't know counts as a difference. A miss costs one call; a mix-up would be a wrong answer.
- **Then the search has to agree.** It must find, for the new question too, every article the answer cites.
- **What it does on questions it wasn't written for:** thirty new ones, tried once, gave 21 of 60 rewordings recognised and one of 192 lookalikes mixed up ("car" for "driver"). That is fixed, so the table above includes them.
- **The visitor sees it.** The answer names the question it was written for, with "Answer mine instead" beside it. A refusal is never passed on, and an answer that a visitor marks as wrong is forgotten.
- **What it can draw on** besides recent answers: the prepared ones, and those that the last full eval marked as right in every respect ([`checked_answers.json`](data/checked_answers.json), written by `make answers` without a call).

You can [move the line yourself](https://pitwall-web-one.vercel.app/evals#decisions) on the evals page.

## Evals

[`evals/questions.jsonl`](evals/questions.jsonl) holds 294 questions, each with the article ids a correct answer should cite, the facts it must state, and a short reference answer for reviewers:

- **97 in the rulebook's words** (85 the regulations answer, 12 they don't), drafted from the regulation text and reviewed by a person;
- **35 in everyday words** (31 and 4), written before the fixes they were meant to measure and since reviewed by a person. They include three PitWall got wrong on the live site: "how many pu can a driver use in a year?" and two like it;
- **4 more in everyday words** (`e036` to `e039`), after a visitor asked "what happens if a driver overtakes off of racing track" on 29 December and got no good answer. The fix was made with them in view, and judged several times on the way, so they show that this failure is gone and not how PitWall does on new questions. No person has reviewed them yet;
- **56 more in everyday words** (`e040` to `e095`, 44 and 12), written on 1 January 2027 and measured with the live version first. What went wrong was then fixed with these in view. Four of their expected answers were corrected on the way, because the rules have a second article that settles it, or say something the key didn't. Both versions are marked by the corrected ones;
- **48 that were kept aside** (`e096` to `e143`, 40 and 8). Nobody looked at how PitWall did on them until the work on refusals was finished: 43 right. Their expected articles weren't changed after that. PitWall was, once: an incident of "Was that legal?" showed that long lists have to be read whole. That left the 43 as they were. The facts these answers must state were also written after that first look, from the rules, and count for the version before as well. Drafted and checked by Claude, like the 56 above, not yet by a person;
- **23 that name a season** (22 and 1): what changed in 2027, what stayed, what is new, gone or renumbered, how a rule was in 2026, and what comes in 2028. No person has reviewed these yet;
- **31 on the general, financial and operational rules** (29 and 2). Three were in the first group, such as the cost cap, which PitWall had to refuse while it read only two sections. The other 28 were drafted by Claude and checked by Claude against the full articles, not yet by a person;
- **a new season changes the expected answer to some of them**. For 2027 that was so for twelve, such as the race distance and the engines a driver may use, and 15 more now have to cite the 2027 text of their article. Claude worked these out from the 2027 rulebooks, so the twelve count as not reviewed;
- the ones that must be refused are race results, people, tickets, other series and general knowledge.

36 of them (`"ci": true`, 30 in scope and 6 out) form the CI subset.

Another 118 in everyday words, in [`evals/search_questions.jsonl`](evals/search_questions.jsonl), have only the article that answers them and test [the search alone](#retrieval). Claude wrote them and checked them against the rules, no person has. Half were drawn by lot and held out until the work on the search was done.

| Metric | What it measures |
|---|---|
| Hit@5, MRR@5 | is an expected article in the top 5 retrieved chunks, and how high |
| Citation accuracy | answered *and* cites an expected article with a verified quote (refusal = miss) |
| Answer rate | in-scope questions answered rather than refused |
| Faithfulness | LLM judge: every claim in the answer is backed by the cited passages |
| Completeness | answers that state every fact on the question's list (see [below](#what-an-answer-leaves-out)) |
| Refusal accuracy | out-of-scope questions refused |
| False changes | answers that bring up a later year which nothing they cite backs (checked in code) |

```bash
make eval-search      # does the first search find the right rule? No LLM calls, half a minute
make eval-retrieval   # retrieval metrics for all 4 setups, no LLM calls (~5 min, most of it the reranker)
make eval             # everything: answers + judge for all setups (~1,200 Gemini calls)
make eval-ci          # the 36-question subset on hybrid, checked against evals/thresholds.json
```

Every question's retrieved chunks, answer, citations and judge verdict are saved to `evals/runs/<setup>.jsonl`. An answer is reused only while everything the model was sent is unchanged. Re-runs retry errored questions, so a run interrupted by a quota limit resumes where it stopped.

### Results

The deployed setup (`hybrid`; answers: `gemini-3.5-flash-lite`, judge: `gemini-3.1-flash-lite`), before the work described in [phase 2 of the roadmap](docs/ROADMAP.md#phase-2-answers-you-can-trust) and now, with all six sections for both seasons:

| Questions | | Hit@5 | Citation acc. | Answer rate | Faithfulness | Completeness | Refusal acc. | False changes |
|---|---|---|---|---|---|---|---|---|
| in the rulebook's words | before | 94.1% | 92.9% | 92.9% | 94.9% | not checked | 100% | not counted |
| | **now** | **96.5%** | **100%** | **100%** | **100%** | **100%** | **100%** | **0** |
| in everyday words | before | 64% (18 / 28) | 54% (15 / 28) | | | not checked | 3 of 4 | not counted |
| | **now** | **77.3%** | **95.8%** | **98.3%** | **98.3%** | **95.7%** | **24 of 24** | **0** |
| naming a season | **now** | **22 of 22** | **22 of 22** | **22 of 22** | **20 of 22** | **22 of 22** | **1 of 1** | **0** |
| general, financial and operational | **now** | **29 of 29** | **29 of 29** | **29 of 29** | **29 of 29** | **27 of 29** | **2 of 2** | **0** |

**282 of 294 are right**, 96%, on 1 January 2027. Right means all of it: the right article cited, every claim backed, and nothing left out. That day's work was on wrong answers, and only the last row says what it did for a question PitWall has never seen:

| Questions | Right before | Right after |
|---|---|---|
| 190 older ones, in view while fixing | 179 | 186 |
| 56 new ones, in view while fixing | 46 | 53 |
| **48 new ones, kept aside** | **35 (73%)** | **43 (90%)** |

- **What made the difference** on those 48: eight of 40 answerable questions were refused before, and two are now. Nine answers became right and one became wrong. With so few questions the real share could be anywhere between 80% and 95%.
- **What is still wrong.** Two refusals, as neither search finds the rule (`e132`, `e133`). Three answers from another rule than the one that settles it (`e052`, `e129`, `e130`). Four leave something out (`r007`, `r014`, `e049`, `e070`). One names penalties without a quote (`e098`). The judge marked down two more that say what the rule says (`n004`, `n020`). They stay counted as wrong, because nobody corrects the judge by hand.
- **Hit@5 went down because the questions got harder**, and it only counts the first search: the right rule is in the first five results for 60 of the 84 new questions that the rules answer. The rest get there by the second look, by a neighbouring article, or by the sixth place.
- **An answer is kept as long as nothing the model is sent has changed**, so most of the older ones weren't asked again on that day.
- The judge became stricter about later years since "before", and now sees what abbreviations and named articles stand for, so the faithfulness figures aren't measured in quite the same way.
- **Thinking costs most.** Answers now cost an estimated $6.23 per 1,000, with the second looks. Before PitWall thought first it was $1.73, and earlier still $0.84. Half of them took less than 5.2 seconds, where it was 1.4. The model writes seven times as much, nearly all of it before it answers. On 30 hard questions that took it from 15 right to 23, more than any change of wording did, and on the free tier it costs only time.

[`evals/results.md`](evals/results.md) lists every miss, with what was retrieved and cited.

**On the web app.** [`/evals`](https://pitwall-web-one.vercel.app/evals) shows the last full run question by question, the runs before it, and the decisions they led to. It reads one committed file, [`web/data/evals.json`](web/data/evals.json). After a full eval, this adds the run to it and to [`evals/history.json`](evals/history.json), without any LLM call:

```bash
make eval-publish NAME="Shorter prompt" CHANGED="The instructions lost a third of their length."
```

**Search alone** (hit@5 on all 294 questions, no LLM calls):

| Setup | Rulebook's words | Everyday words | Naming a season | General, financial, operational | All 255 | MRR@5 |
|---|---|---|---|---|---|---|
| `bm25` | 80 / 85 | 80 / 119 | 20 / 22 | 25 / 29 | 80.4% | 0.636 |
| `vector` | **84 / 85** | 105 / 119 | 19 / 22 | 27 / 29 | 92.2% | 0.800 |
| `hybrid`, without the glossary | **84 / 85** | 100 / 119 | 19 / 22 | 27 / 29 | 90.2% | 0.752 |
| `hybrid` (deployed) | **84 / 85** | **113 / 119** | **22 / 22** | **29 / 29** | **97.3%** | **0.820** |
| `hybrid_rerank` | 83 / 85 | 92 / 119 | **22 / 22** | 27 / 29 | 87.8% | 0.739 |

Before [each rule had its everyday questions](#retrieval), `hybrid` found 88.2% (MRR 0.729). The reranker undoes much of that gain: it compares the question with the rule's own words again. Most of these questions were in view while the search was worked on; [the held-out ones](#retrieval) say what to expect of a new one.

#### What an answer leaves out

"How many power units can a driver use in 2027?" once got an answer that cited the right article and still misled: it gave the extra unit of each part only to new manufacturers, when every driver gets one. The eval would have counted it as right; it was found by reading live answers. So:

- **Each question lists the facts its answer must state** (`must_say`): the direct answer, plus any exception, extra or condition that changes it in a case the question covers. An AI model wrote the lists from the rules; no person has checked them yet.
- **The judge points, code checks.** For each fact the judge copies the words of the answer that state it, and code looks for those words in the answer ([`completeness.py`](src/pitwall/evals/completeness.py)). A fact without a verdict, or with words that aren't there, is asked again and otherwise reported as not checked, never as stated.
- **Ten questions fit in one call**, because the rules themselves aren't needed: 16 extra calls for a full run, 3 in CI. In CI at most five of 30 answers may leave something out.
- **Is the judge right?** The model that wrote the lists also read and marked all 128 answers, before the judge saw them. The two agreed on every one. Then one fact was cut out of each of 62 answers, and the judge noticed 58 times. In the other four, the rest of the answer still said it, at least in part. It also flags the answer that went wrong. That is good agreement between two AI models, not proof that a person would agree.

#### Verdicts on incidents

[`evals/incidents.jsonl`](evals/incidents.jsonl) has 123 incidents, each with the right outcome, the article that decides it and the penalties to show. An AI model wrote them from the rules, and no person has checked them. No model marks the verdicts: code compares them. One counts as right when the outcome, the rule and the penalty are all right, and no penalty is shown that doesn't belong there.

An incident that something was fixed for says little about the next one, so every number below was measured on 30 incidents that nothing had been adjusted to:

| 30 unseen incidents | Fully right | Right outcome |
|---|---|---|
| first version | 24 | 24 |
| after fixing what that showed | 22 | 25 |
| with a search in the rulebook's words | 25 | 26 |
| the same 30 by the rules of 2027 | 26 | 26 |
| the same 30, with long lists read whole | 25 | 25 |

The second row is the lesson. By then all 60 older incidents had the right outcome, and new ones did no better than before: the fixes had taught it those incidents, not the rulebook. What was missing was the rule itself, which the model never got to read for one in four. That needed another way to search, not another special case. It now reads the rule for 24 of the last 28 that have one.

One incident is worth three points here, so the rows don't differ by much. Of the 93 incidents it has been improved on, 86 are fully right by the rules of 2027, and 88 have the right outcome (85 and 89 by those of 2026). The last row lost a broken engine seal, for which PitWall quotes the same rule as before, and now says that it depends.

The right verdict is the same in both seasons: ten of the 102 articles that decide were changed or got another number, and none of that turns a verdict. Still, eight verdicts are right in one season only, four in each. That is how much the model's verdicts vary when it reads slightly different text.

When it is wrong, it mostly doesn't find the rule and says so, or says that it depends. In one of the 30 it said that something was legal which isn't: crossing the line twice after practice, which is allowed only for a practice start.

```bash
make eval-incidents      # all of them -> evals/incidents.md and the evals page (up to 240 calls, to two models)
make eval-incidents-ci   # the 20 that CI judges, checked against evals/incident_thresholds.json
```

#### Is the judge any good?

Nearly all answers are right, so a judge that approves everything would look good too. `make eval-judge` plants one mistake in each of 75 answers that passed every check, and shows them to the same judge. Code makes the mistakes, so nobody has to decide whether they are ones ([`planted.py`](src/pitwall/evals/planted.py)):

| Planted | Example | Found |
|---|---|---|
| a number changed | 290 became 291 | 14 of 15 |
| a rule turned around | "may not" became "may" | 15 of 15 |
| a claim added | "The team must also tell the stewards in writing at least two hours before." | 15 of 15 |
| a change nobody approved | "From 2028, this rule no longer applies." | 15 of 15 |
| a needed fact taken out | the fewest complete laps that exceed 290 km | 15 of 15 |

It let one pass: an answer that opened with "6mm" and then quoted the rule, which says 5mm (`t060`). These are plain mistakes. The judge can miss a subtle one too, or mark a right answer down, and only a person's marks can show how often. Visitors can [play the judge](https://pitwall-web-one.vercel.app/evals#judge) on the evals page.

**The new season showed two gaps.** The judge didn't know what year it is, so "new this year" had nothing to stand on. And it took the two ways to get an extra engine for conditions that must both be met, so it marked right answers down. The 2026 rulebook shows that they can't both be meant: no manufacturer could supply engines in 2026 and be one that hasn't supplied any in 2026. The judge is told both now, and that such facts, worked out in code, settle a rule that can be read in two ways. The numbers above are from after that change.

**Which setup?** All four were compared end to end on 17 December, on the first 100 questions and before the changes above:

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. | Est. cost / 1k questions |
|---|---|---|---|---|---|---|---|
| `bm25` | 91.8% | 0.762 | 90.6% | 90.6% | **98.7%** | 100% | $0.79 |
| `vector` | 94.1% | 0.844 | **94.1%** | **96.5%** | 96.3% | 100% | $0.83 |
| `hybrid` (deployed) | 94.1% | 0.852 | 92.9% | 92.9% | 94.9% | 100% | $0.84 |
| `hybrid_rerank` | **95.3%** | **0.864** | 91.8% | 94.1% | 96.2% | 100% | $0.81 |

Reranking gave the best retrieval, but that didn't carry through to citation accuracy, and the setups differ by a few questions out of 85, which is within noise. So the deployed default is `hybrid`, which also uses less memory and time. What it gives up is the retrieval-gate refusal, which needs cross-encoder scores. Refusal accuracy stayed at 100% without it, because the model and the quote check catch out-of-scope questions.

The judge is a different model from the answerer, so it never grades its own output. It sees the same passage headers as the answerer (including "approved future change, applies from 2028"). Without them it marked correct "From 2028 …" sentences as unsupported.

## Observability

Every `/ask` request is one Langfuse trace when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set (a free [Langfuse Cloud](https://cloud.langfuse.com) Hobby project works):

```
ask                         question in; answer, refusal reason, cited ids out
├── condense    (generation) follow-ups only: standalone question, tokens, cost
├── retrieval   (retriever) top-k article ids and scores
│   ├── hybrid  (retriever) fused candidates
│   │   ├── bm25    (retriever)
│   │   └── vector  (retriever)
│   └── rerank              cross-encoder scores (hybrid_rerank only)
├── generation  (generation) model, prompt, JSON answer, input/output tokens, cost
└── verify                  citations proposed vs. quote-verified, and repaired
```

Each trace also gets an `outcome` score: `answered`, or why PitWall refused (`not_supported`, `deleted_rule` and so on). Filtering on anything but `answered` lists what people ask that it can't answer yet, which is where new eval questions should come from. `/health` reports `records_questions` while tracing is on, and the web app then says under the question box that questions are kept.

**Was this right?** While tracing is on, each answer in the chat asks. The verdict becomes a `right` score (1 or 0) on that answer's own trace, with the reason and the visitor's words, so a wrong answer can be followed back to the passages the model read ([`feedback.py`](src/pitwall/feedback.py)).

- **Only real answers can be rated.** The request brings the answer's signed copy, the same one a [share link](#shared-answers) carries. Ratings have limits of their own.
- **Who said it isn't kept.** The score's id is a keyed hash of the address and the answer, so that a second click corrects the first instead of counting twice.
- **Wrong answers become test questions.** `make eval-ratings` reads them from Langfuse, the ones most often marked first, leaves out what is tested already, and drafts the rest in `evals/candidates.jsonl`. That file isn't committed: a visitor can be wrong too, so a person checks the rule before a draft moves to [`questions.jsonl`](evals/questions.jsonl).

Langfuse shows each span's latency. The generation span carries token counts and a cost estimate, so Langfuse's cost dashboards work without configuring model prices there. Spans are opened through [`tracing.py`](src/pitwall/tracing.py), a thin wrapper over the Langfuse SDK. It uses a context variable, so the retrievers add spans without a tracer being passed through them. Tracing can never fail a request: a Langfuse error is logged and the request carries on untraced. Without keys the same spans still time themselves.

Each response includes `usage.cost_usd`, `latency_ms`, per-stage `timings_ms` and the `trace_id`. The API also logs one JSON line per request, without the question text. This one is from a local `hybrid_rerank` run:

```json
{"event": "ask", "setup": "hybrid_rerank", "refused": false, "refusal_reason": null, "latency_ms": 2369.6,
 "timings_ms": {"bm25": 3.1, "vector": 33.6, "hybrid": 37.2, "rerank": 870.7, "retrieval": 908.2, "generation": 1459.9, "verify": 0.9},
 "model": "gemini-3.5-flash-lite", "input_tokens": 1828, "output_tokens": 303, "cost_usd": 0.0013059, "trace_id": "3451d2cd31edd2264cfb61a2e4af819a"}
```

**Cost** is estimated from Gemini's paid-tier list prices per 1M tokens ([`pricing.py`](src/pitwall/pricing.py); thinking tokens count as output). The free tier PitWall runs on is billed $0, so the figure shows what the same traffic would cost on a paid key: about **$0.005 per answer**, most of it for thinking. Refusals made before the LLM call cost nothing. A model without a known price gets `null`, not a guess.

The unit tests run the real Langfuse SDK with spans exported to memory, and check the span tree, observation types, token usage and cost (`tests/test_tracing.py`).

## Run locally

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.12 (uv installs it if needed). Docker is optional. Only `GEMINI_API_KEY` is needed to answer questions; a free key from [Google AI Studio](https://aistudio.google.com/apikey) works.

```bash
cp .env.example .env    # set GEMINI_API_KEY; everything else has a default
make install            # creates .venv, installs deps
make check              # lint + unit tests (no network, no key needed)
make download           # fetch the pinned FIA PDFs into data/raw/
make ingest             # parse them into data/processed/chunks.jsonl
make index              # embed chunks into Qdrant (~3 min on CPU)
make run                # web page and API on http://localhost:8000 (docs at /docs)
```

Or with Docker, which builds the index into the image:

```bash
make up                 # http://localhost:8000; make down to stop
```

Ask from the command line:

```bash
curl -s localhost:8000/ask -H 'content-type: application/json' \
  -d '{"question": "How many power units may a driver use in a season?"}'
make search Q="How many drivers can a team use?"   # compare the 4 retrieval setups, no LLM call
```

`make help` lists every target.

### Web app

The chat front end is a Next.js app in [`web/`](web/) (Node 22+). With the API running (`make run`):

```bash
make web-install        # npm ci
make web-dev            # http://localhost:3000, calling the API on :8000
make web-check          # typecheck, tests, production build
```

It's a conversation: follow-ups are sent with the earlier turns, and the page shows each stage as the API reports it (rewriting the follow-up, the articles found, writing, checking quotes) as five start lights that go out when the answer arrives. Answers show the question as the API read it, references link to their citation cards, and approved future changes carry a "From 2028" badge, rules that are over "2026 only". Conversations are saved in the browser's localStorage only, and the open one is in the URL, so Back and reload return to it. When it opens, the page pings `/health` to wake the free API host and says so if that's slow. `NEXT_PUBLIC_API_URL` sets the API address (see [`web/.env.example`](web/.env.example)). The API needs that origin in `CORS_ORIGINS`.

**The scene.** The regulations have 25,528 lines, counting a rule's 2026 or 2028 version only where it differs, and each is one point:

- **As a car:** every technical article is mapped to the part it governs ([`parts.ts`](web/lib/scene/parts.ts)), and its lines become points on that part. Rules about the whole car, such as materials and definitions, are spread over the bodywork. Sporting rules draw the grid, with the spacing Art. B5.1.2 sets, and the general, financial and operational ones the pit wall it drives past. The car is a generic design, not a team's. Pick a part to see its rules or ask about it.
- **As a map:** each article is placed by a 3D projection (t-SNE) of the same embeddings the search uses, so related rules sit together. Asking a question moves every point from the car to the map and lights up the articles that were read (`read_entry_ids` in the API's answer), then the ones cited.
- **How it's built:** [`pitwall/atlas.py`](src/pitwall/atlas.py) writes the map to [`web/public/atlas.json`](web/public/atlas.json) (54 KB compressed) with `make atlas`, and the rules closest to each one to [`web/data/related.json`](web/data/related.json); run it again after the documents change, as a test checks. The drawing is plain WebGL2 in [`web/lib/scene/`](web/lib/scene/), with no 3D library. It loads from the CDN, so it's alive while the API wakes.
- **For everyone:** the parts are also a list of buttons, motion can be paused and follows the system's reduced-motion setting, and without WebGL the page works as before.

**The car in numbers** (`/car`): the sizes and masses the rules give, drawn on the car, and the boxes each part has to fit in.

- **Read, not modelled.** Appendix C2 describes these boxes ("reference volumes") as instructions: a polygon with these corners, extruded to this height, trimmed with a plane through these three points. [`boxes.py`](src/pitwall/boxes.py) reads the steps from the regulation's text, and [`solids.py`](src/pitwall/solids.py) carries them out with a geometry kernel, [Manifold](https://github.com/elalish/manifold). That makes 41 boxes per season. Words it doesn't know stop the build.
- **2026 into 2027:** what moves is worked out by comparing the finished solids, not the texts, and said in plain words ("It starts 300 mm further back").
- **Every number has its rule.** [`measures.py`](src/pitwall/measures.py) takes a size from the sentence that sets it, or from the boxes where no sentence does (length, height). A number that is no longer found stops the build.
- **Built ahead of time** by `make atlas` into [`web/public/car.json`](web/public/car.json) (52 KB compressed), so the page needs neither the API nor Manifold, which is a development dependency only. A test checks that the file is what the rules give.
- **The car itself** is PitWall's own drawing. A test checks that its bodywork lies inside the 2026 boxes.

**The daily question** (`/daily`): one question a day, three choices, and the article that settles it.

- **The picture is the rulebook.** Its 25,528 lines stand as a question mark. After a choice they fly out to the map of the rules, where the article lights up, and come together again as the answer ([`swarm.ts`](web/lib/daily/swarm.ts)). The article's own lines form the row of lights below. The letters are drawn once on a hidden canvas and sampled ([`letters.ts`](web/lib/daily/letters.ts)), so any word works. Everything in the picture is in the text too, and without WebGL the letters are text.
- **Sixty questions** in [`daily.json`](web/data/daily.json), written with an AI assistant and read against the rules, not generated live: no API, no Gemini. A test checks every quote against the PDFs, of both seasons when the question names no year. After sixty days they start again.
- **The day** changes at midnight UTC, on the server. Only that day's question reaches the browser, and a later day's address is a 404. What a visitor answered stays in their browser.
- **A shared day** (`/daily/2026-12-24`) has its own preview image, with the question and the choices but not the answer.

**Was that legal?** (`/was-that-legal`): what happened, typed onto a light panel beside the track, and the verdict on it.

- **The panel is lamps**, 168 by 44 of them, on a canvas ([`matrix.ts`](web/lib/legal/matrix.ts)). The letters are a 5 by 7 font of its own, enlarged by adding dots only, so that a D stays a D. The verdict comes with its flag: green, yellow or red, waving for five seconds and then still. With reduced motion it is still from the start.
- **It follows along:** what you type, then "noted", "under investigation" and the verdict. All of it is also there as text, and is read out.
- **A verdict is a link** with its panel as the preview image, drawn by the same code.
- **Coming back from an article**, the verdict is still there: the last ten stay in this browser tab only.

**From page to page** the picture is never loaded anew. When a page goes, its points stay on the screen and fly to their places in the next one's picture: the car comes apart and rains into the wall of rules, each line into the block of its rule; the wall becomes the question mark, the grid or the car again.

- **Exact at both ends.** A scene doesn't describe itself to the next one. Its own shader runs once more with WebGL2's transform feedback, which writes down where the graphics card put every point, how large and in which colour ([`picture.ts`](web/lib/flight/picture.ts)). The flight ([`flight.ts`](web/lib/flight/flight.ts)) starts on that picture and ends on the next one's, which then takes over in the same frame.
- **Pages without a picture** send the lines into the wordmark at the top, and the next picture comes out of it. While a page waits for the API, the lines hang in the air.
- **Never in the way.** The page changes at once and the text is there to read and click: the points fly behind it, except to and from the wordmark. Changing your mind midway sends them off from where they are. With reduced motion, paused motion or no WebGL2, pages change as they always did. The code (about 12 KB) loads when the first page has settled.

**The start of a race** (`/start`): scrolling runs the clock from forty minutes before the formation lap to the lights.

- **The grid:** one car's geometry, drawn 22 times by the graphics card in the places Art. B5.1.2 gives, with the people, the tyre blankets, the engines and the lights as the rules have them at each moment. What happens when is plain data and pure functions ([`steps.ts`](web/lib/start/steps.ts), [`story.ts`](web/lib/start/story.ts)); only [`renderer.ts`](web/lib/start/renderer.ts) draws, and only while something moves.
- **The lights** ([`lights.ts`](web/lib/start/lights.ts)) follow Art. B5.7.2, and a false start is what Art. B5.11.1 says it is: moving after the third red light. The reaction time counts from the frame in which the lights went out, so the delay of the screen and the mouse is in it, as the page says. The best time stays in the browser.
- **The quotes** in [`start.json`](web/data/start.json) are checked against the 2027 and the 2026 PDFs by a test. The page needs neither the API nor Gemini.

**How this was answered**, under each answer, is drawn from the response itself: `read` holds each article the model was given, with its place in the keyword search, the vector search and the merged list, or why it was added (`related`, `other_year`); `search_terms` the rulebook's words added to the question; `timings_ms` and `usage` the rest. Pointing at an article lights it up on the map.

**Link previews.** A shared answer's preview image is its question beside the map of the rules, with the articles it cites lit up. The home, evals and start pages have their own. They are drawn on request with Next's own image generator, using only fonts in this repository. When the API is asleep, a preview gets a general image after four seconds instead of nothing.

**Jump anywhere** (Ctrl or Cmd + K, or the button in the top bar): type an article number ("B5.2.2", or just "5.2"), a topic, a defined term or a part of the car. It runs in the browser on the map's own data, so it's instant and works while the API is asleep. The last two rows search the full text, or hand the words to PitWall as a question.

**Regulations browser** (`/regulations`): all six sections of both seasons' rulebooks as web pages.

- **The whole rulebook** is the front page: one block for each of its 2,436 rules, by section and chapter, in the manner of the mini sectors on a timing screen. Its colour says whether the rule stayed, was reworded, is new or gone in 2027. Point at a block for its name, click to open it, or pick one kind of change to see where it falls. The page is built ahead of time from [`rulebook.json`](web/public/rulebook.json) ([`wall.py`](src/pitwall/wall.py)), so it opens while the API sleeps.

- **Pages:** a contents page per document and season (chapters, sections, clauses), one page per article, and search. Typing an article number such as "B5.2.2" or "Art. C3.10" jumps straight to it; anything else uses the same hybrid retrieval as answers, with no LLM call.
- **Article pages:** the text with the PDF's line wrapping undone (list items stay separate), the previous and next articles, the official PDF at the right page, and "Ask PitWall about this article". Article numbers in the text are links.
- **Seasons:** an article that changes has a tab for each season's text, with the words that are new and the words that go marked against the season before. The marks can be switched off. "2026 text returns" says so when a change lasts one year, "now B8.2.7" when the rule moves, and a rule that goes has a dashed tab that links to where its text went. A rule that stayed says "Word for word the same in 2026", with its page. In a rewritten passage, a few words that match by chance don't cut the marks to pieces.
- **What changed** (`/regulations/changes`): the rules that changed light up on the car, part by part; pick a part to read its changes. A board shows the numbers people know in each season, such as the electric motor's 350, 375 and 400 kW. Below, every change by chapter with a few words around each edit, from the same comparison the answers rely on.
- **The rulebook log** (`/regulations/log`): one block for each rule of today, in a picture that plays from October 2024 on. A block lights up on the day the FIA writes or rewords its rule, and cools down after that; a dot is a rule not written yet. Stop it, or go through the days with the slider or the arrow keys. Below are the rules that change most often, every issue by date, and when PitWall last looked at the FIA's page, which GitHub knows from the daily workflow. Each issue has a page with its changes word by word, every rule's page lists the issues that changed it, and [a feed](https://pitwall-web-one.vercel.app/regulations/log/feed.xml) tells feed readers. All of it is built ahead of time ([`log.ts`](web/lib/log.ts), [`replay.ts`](web/lib/replay.ts)).
- **Defined terms** are underlined with dots. Point at one, focus it or tap it, and its definition from the regulations' own appendix appears beside it. The match is by exact name and season ([`annotations.py`](src/pitwall/annotations.py)); without JavaScript the term is a link to the definition.
- **Where it belongs:** a small view of the car with the rule's part lit up, or of the map, and the five rules closest in meaning outside its own section.
- **From a citation:** "Read the full article" on a citation card opens its article with the quote highlighted and scrolled into view. The highlight uses the same matching as the API's quote check (case, whitespace and typographic quotes ignored).
- **Rendering:** pages are rendered on the server, so they work without JavaScript and every article has its own URL. API responses stay in Next's data cache for an hour, so most visits never wake the free API host; the catch is that a page can trail an API change by up to that hour. New rulebooks don't wait that long: each address names the issues the site was built for, and an API that has others answers 409, so its text is kept for a minute only. While the API wakes, a loading message explains the wait.
**For search engines.** [`sitemap.ts`](web/app/sitemap.ts) lists every page, some 2,700 of them rules, from files that are part of the site, so it needs no API. Each page names its own address, whatever quote or filter the link carried. [`robots.ts`](web/app/robots.ts) keeps crawlers out of the search and of links that fill in a question, which have no end. No link sends a question by itself, so a crawler can't use up the Gemini quota. `SITE_URL` sets the address for a copy of the site.

**For everyone.** The site works with a keyboard and a screen reader: the first press of Tab offers to skip the menu, an answer is read out when it arrives, and what the 3D pictures show is also there as text. Pages fit a screen 320 pixels wide, which is also a laptop's page at four times its size. The checker [axe](https://github.com/dequelabs/axe-core) goes over every kind of page in CI, in light and dark colours. By its makers' count it finds 57% of what can be wrong, so this is a floor, not a certificate: nobody who uses a screen reader every day has tried the site yet.

**Tests.** Unit and component tests (Vitest, Testing Library) cover the event-stream parser, conversation storage, reference linking, the chat itself against a mocked API (answers, follow-ups, refusals, errors and retry, saved conversations, citation links), the browser's text reflow, quotes, edits, terms and links marked in it, URLs, the ranking behind "Jump to", and the scene: one point per line of the rules, what becomes of each rule on the front page of the regulations, the car's geometry, the camera and speed over time, what is under the pointer, and label placement.

End-to-end tests (Playwright, [`web/e2e/`](web/e2e/)) build the app and drive it in Chromium against a mock API ([`mock-api.mjs`](web/e2e/mock-api.mjs), the same routes and shapes with canned data), so they need no key and no index:

- an answer streams its stages, then shows verified citations; a reference jumps to its card;
- a citation opens its article with the quote highlighted and in view;
- a follow-up is shown as the API rewrote it, and conversations survive a reload and can be deleted;
- refusals, a failed answer with Retry, and a rate limit without it;
- one block per rule on the front page of the regulations, each opening its rule;
- browsing from the sections to an article, between its versions and neighbours; search by article number and by topic; "Ask PitWall about this article" fills in the question without sending it;
- unknown articles and pages; no page scrolls sideways on a phone;
- from the front page to the exact words that change in 2027, the marks switched off, and a text that returns in 2028; the changes by season, document and part of the car, and the points that light up on it;
- the rulebook log: every issue and its changes, the days by mouse and keyboard, the picture playing and stopped, a rule's history, the feed;
- the contents of either season's rulebook, and what the next one does with an article: repeated, renumbered or gone;
- jumping to an article, a part of the car, a search and a question with the keyboard;
- a defined term explained to a pointer, a keyboard and a finger; an article's place and closest rules;
- an answer shared, opened from its link, and refused when the link is altered;
- a table quoted as a table with its row marked, and what a later year changes, on the answer and the article page;
- a suggested question answered within a second while the API doesn't reply, and its link;
- how an answer was found, on a new answer and on a prepared one; the evals page, from what went wrong to any question; the preview image of each kind of link;
- picking a part of the car, from the list and in the scene, and asking its question; the tour of the parts and pausing it; the page without WebGL;
- what happened typed onto the light panel, judged, and judged again with the missing fact; the verdict still there after reading its article; its link; the examples;
- nothing axe can find wrong on any page or in a conversation, in light and dark; no sideways scrolling at 320 pixels; the link that skips the menu; an answer announced to a screen reader;
- the sitemap, `robots.txt`, and one address per page for search engines;
- every test fails on a JavaScript or console error.

```bash
make web-e2e            # builds against the mock API on :8787, serves on :3100, runs the browser tests
make web-demo           # records docs/demo.webp from a site running on :3100 (needs ffmpeg)
```

## CI

Five GitHub Actions workflows:

| Workflow | Runs on | What it does |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | every push and pull request | `uv sync --locked`, `make lint` (ruff), `make test` (unit tests, and the parser on the real PDFs, which are cached between runs); the web app's `npm ci`, typecheck, tests and production build; its end-to-end tests in Chromium against the mock API; then builds the Docker image and starts it under a 512 MB memory limit to check `/health` and the page, and runs ten searches at once to check it stays within that limit |
| [`eval.yml`](.github/workflows/eval.yml) | pushes that change code that can alter an answer, the eval questions or thresholds, the pinned sources or dependencies; or by hand | downloads the pinned PDFs, chunks and indexes them, runs the 36-question subset on `hybrid` with fresh Gemini calls, asks a question again after one and three minutes if Gemini was overloaded or out of reach, and fails if a metric is outside the limits in [`evals/thresholds.json`](evals/thresholds.json) |
| [`eval-incidents.yml`](.github/workflows/eval-incidents.yml) | pushes that change code that can alter a verdict, the test incidents or their limits; or by hand | judges 20 incidents with fresh Gemini calls, and fails outside the limits in [`evals/incident_thresholds.json`](evals/incident_thresholds.json) |
| [`smoke.yml`](.github/workflows/smoke.yml) | each production deploy of the web app (Vercel's commit status); or by hand | opens the live site in Chromium, asks one real question, checks the answer cites the right article and that its share link opens, checks that a suggested question answers within a second, then opens an article, the changes page and the rulebook log: one Gemini call per deploy |
| [`rulebooks.yml`](.github/workflows/rulebooks.yml) | every day; or by hand, also as a rehearsal | compares the FIA's list of documents with the pinned ones and [puts a newer issue up for approval](#a-new-issue) as a pull request, once. It fails if the list no longer shows the pinned files, because then finding nothing would mean nothing |

The gate is citation accuracy of at least 0.84 on the subset's 22 in-scope questions, at most one of the 6 out-of-scope questions answered, no false change, and no errored question. One in-scope question is worth 0.045, so the gate allows three misses: tight enough to catch a regression, loose enough that a single changed answer doesn't fail a build. The results table goes into the job summary and log, and the per-question records are uploaded as an artifact.

The eval job needs a `GEMINI_API_KEY` repository secret (Settings → Secrets and variables → Actions). It spends about 50 free-tier calls per run, from the same daily quota as the live app, which is why it doesn't run on README, web or test-only changes, or on code that only passes answers on.

## Deploy

### API on Render

[`render.yaml`](render.yaml) deploys the API to Render's free plan as a Docker web service:

1. In the Render dashboard, choose **New → Blueprint** and pick this repository.
2. Enter `GEMINI_API_KEY` when asked (and the Langfuse keys, or leave them empty to turn tracing off). To turn tracing on later, add `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` under **Environment**; Render restarts the app with them.
3. `SHARE_SECRET`, which signs links to answers, is made up by Render. If the service existed before it was added to `render.yaml` and answers have no Share button, add it under **Environment**: any long random text.
4. Render builds the image and switches traffic once `GET /health` returns 200.

The free plan has no persistent disk, so the Docker build does the work up front:

- downloads the pinned PDFs (sha256-checked), chunks them and builds the search index;
- keeps the embedding model in the image and deletes the PDFs (image 1.2 GB, about 4 minutes to build).

At startup the app loads the index and model before taking traffic, so `/health` means ready. It returns 503 with the reason if the Gemini key or the index is missing, which fails the deploy rather than serving errors.

**Waking up.** Render stops a free service after 15 idle minutes, and the next visitor waits while it starts again. Starting needs little time on a laptop, but a free service gets a tenth of a processor, so each second of work is ten seconds of waiting. The work was cut to less than half, without changing a single search result or prompt for the 180 eval questions:

- Python's garbage collector rests while the app loads ([`serve.py`](src/pitwall/serve.py)). It would look through everything again and again, and nothing loaded there is garbage.
- The image compiles Python's own library. The official base image leaves that out, so every start did it again.
- Each word is stemmed once. The 366,000 words of the rules are only 10,400 different ones.
- One thread for the embedding model instead of one per core. Threads that wait keep spinning, and used up the small share of a processor.
- What the first page doesn't need comes later: Google's library, and the server for other assistants ([`assistants.py`](src/pitwall/assistants.py)).

| Start until `/health` answers | Before | Now |
|---|---:|---:|
| In a container with a tenth of a processor and 512 MB | 101 to 114 s | 38 s |
| Live on Render, after idling (one try each) | 61 s | 38 s |

Every page of the web app also wakes the API when it opens, so much of that passes while the visitor reads.

Measured locally in the built image with a 512 MB limit: ready 4 s after start with a whole processor, memory peaks at about 410 MB with real questions and searches at once (`hybrid_rerank` needs about 150 MB more and would be killed). The everyday questions of the rules need some 20 MB of that, and one setting in the [`Dockerfile`](Dockerfile) (`MALLOC_MMAP_THRESHOLD_`) saves 50: large blocks go back to the system as soon as they are freed, shutdown takes less than a second and flushes buffered traces.

A public demo shares one free Gemini quota, so `/ask` has guards (in memory, per instance):

| Guard | Default | Response |
|---|---|---|
| Prepared answers | the 21 suggested questions | never reach Gemini (`"prepared_on": "2026-12-22"`) |
| Checked answers | the eval's questions that were answered right | the same |
| Answer cache | 256 questions, [other wordings](#asked-before-in-other-words) included | repeat questions cost nothing (`"cached": true`) |
| Per client | 5 a minute, 50 a day | 429 with a message |
| Whole service | 300 a day | 429 with a message |
| Second model | `gemini-3.1-flash-lite`, on its own free quota | answers while the first is out of quota or overloaded; each answer names the model that wrote it |
| Both quotas used up | | 503 with a message |

The limiter remembers only the requests it let through, so its memory is bounded by the daily cap: a test sends requests from 50,000 addresses and it keeps 300 entries.

The API also serves its original single page at `/`: plain HTML, CSS and JavaScript in [`static/`](src/pitwall/static/), with no build step and nothing loaded from a CDN. Set `WEB_APP_URL` to redirect it to the web app instead.

### Web app on Vercel

The web app deploys to Vercel's free Hobby plan with no settings beyond the root folder:

1. On [vercel.com](https://vercel.com), sign in with GitHub, choose **Add New → Project** and import this repository.
2. Name the project (this one is `pitwall-web`, served at `pitwall-web-one.vercel.app`) and set **Root Directory** to `web`. Vercel detects Next.js; leave the build settings and environment variables as they are.
3. Deploy. Browsers on the site call the API directly, so its address must be an allowed origin: `CORS_ORIGIN_REGEX` in `render.yaml` allows addresses starting `https://pitwall` on `vercel.app`; for another name, add the address to `CORS_ORIGINS` on Render.

Builds on Vercel point at the Render API by default ([`next.config.ts`](web/next.config.ts)); set `NEXT_PUBLIC_API_URL` in the project to use another. Every push to the default branch redeploys, but [`vercel.json`](web/vercel.json) skips the build when nothing under `web/` changed. Vercel reports each deployment to GitHub as a commit status, which starts the [smoke test](#ci) against the production address in [`smoke.yml`](.github/workflows/smoke.yml); the `WEB_APP_URL` repository variable overrides it. `WEB_APP_URL` in `render.yaml` sends visitors of the API's own page to the web app.

## Configuration

All variables are read from the environment (or `.env`) and documented in [`.env.example`](.env.example). No secrets are committed, and every external service used has a free tier.

| Variable | Needed for |
|---|---|
| `GEMINI_API_KEY` | answer generation and the LLM judge (**required**) |
| `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL`, `JUDGE_MODEL`, `CONDENSE_MODEL`, `GEMINI_MAX_OUTPUT_TOKENS`, `GEMINI_THINKING_LEVEL` | model choice (defaults `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` for the fallback, the judge, follow-up rewrites and the searches for an incident), and how long the answering models think first (default `medium`) |
| `RETRIEVAL_SETUP`, `RETRIEVAL_CANDIDATES`, `RERANK_CANDIDATES`, `ANSWER_K`, `REFUSAL_MIN_SCORE` | retrieval (defaults `hybrid`, 100, 30, 6, -8) |
| `ASKED_PATH`, `ASKED_MODEL` | the everyday questions written for each rule, and the model that writes them (`make asked`; defaults `data/asked.json`, `gemma-4-31b-it`) |
| `EMBEDDING_MODEL`, `RERANKER_MODEL`, `MODEL_CACHE_DIR`, `MODEL_THREADS` | local models |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_PATH`, `QDRANT_COLLECTION` | Qdrant server / Cloud (unset = inside the app) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `LANGFUSE_ENVIRONMENT` | tracing (unset = timings and logs only) |
| `MODEL_PRICES` | override the per-token prices used for the cost estimate (JSON) |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY`, `DAILY_REQUEST_CAP`, `ANSWER_CACHE_SIZE` | public demo limits (defaults 5, 50, 300, 256) |
| `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` | browser origins allowed to call the API (the web app) |
| `PREPARED_ANSWERS_PATH` | the suggested questions' answers (default `web/data/answers.json`) |
| `PREPARED_VERDICTS_PATH` | the verdicts on the example incidents (default `web/data/verdicts.json`) |
| `CHECKED_ANSWERS_PATH` | the eval's right answers (default `data/checked_answers.json`) |
| `SHARE_SECRET` | signs links to answers (unset = no Share button) |
| `WEB_APP_URL` | redirect the API's own page at `/` to the web app (unset = serve it), and link to it in the MCP tools |
| `LOG_LEVEL`, `DATA_DIR` | logging (`INFO` logs one line per request) and data location |

## Project layout

```
src/pitwall/
  ingest/          download (sha256-pinned), page layout, article chunker, seasons matched and compared,
                   list of the FIA's newest issues, two issues compared word by word
  retrieval/       season asked about, glossary, everyday questions for each rule, BM25, vector (Qdrant),
                   hybrid fusion + rerank, factory
  answer/          context, prompt, Gemini generator, follow-up rewrite, quote and change checks
  stewards/        "Was that legal?": usual incidents, searches in the rulebook's words, prompt, penalties read
                   from the rules, checks, links, examples judged ahead of time
  evals/           dataset, runner, metrics, LLM judge, report, threshold check, data for the evals page,
                   incidents with the right verdict
  static/          the original single-page UI (/ redirects to the web app when WEB_APP_URL is set)
  api.py           FastAPI app: /ask, /ask/stream, /verdicts, /regulations, /shared, /feedback, /mcp, /health
  serve.py         starts the API quickly on a host that sleeps, with memory.py
  mcp_server.py    the rules as tools for other AI assistants; assistants.py: its address, /mcp
  feedback.py      visitors' verdicts on answers, kept with their traces
  library.py       regulations browser: documents, contents, entries, seasons, article lookup
  annotations.py   defined terms and article numbers found in a text
  excerpts.py      a few words around each edit; headlines.py: the numbers people know, per season
  share.py         links that carry an answer, and their signature
  prepared.py      answers the suggested questions ahead of time (make answers)
  rulelog.py       what each of the FIA's issues changed in the one before (make log)
  update.py        puts a newer issue in the place of the old one; update_report.py: what that changes;
                   labels.py: which prepared answers can stay
  atlas.py         builds the web app's map and closest rules from the index (make atlas)
  boxes.py         reads the boxes a car has to fit in from the rules; solids.py builds them,
                   measures.py finds the car's sizes and masses
  config.py        settings from env vars (pydantic-settings)
  limits.py        rate limiter and answer cache for the demo
  rephrased.py     whether two questions ask the same in other words
  tracing.py       Langfuse wrapper
  pricing.py       per-token prices and cost estimate
web/               Next.js app: chat (/), regulations browser (/regulations), evals (/evals), the start
                   of a race (/start), the car in numbers (/car), the daily question (/daily), verdicts on
                   incidents (/was-that-legal), PitWall in other assistants (/connect),
                   shared answers (/answer)
  data/            suggested questions, their prepared answers, eval results, each rule's closest rules,
                   the steps to the start, the daily questions, the rulebook log
  lib/scene/       the 3D scene: car geometry, points, camera and motion, WebGL renderer
  lib/start/       the start page: clock, grid, lights, renderer
  lib/daily/       the daily question: calendar, letters made of points, their flight
  lib/legal/       verdicts: the light panel's letters and flags, examples, the last ones in this tab
  lib/flight/      from page to page: what a scene drew, who flies where, the flight
  lib/preview/     preview images for links
  e2e/             Playwright tests, mock API, live smoke test, demo recorder
tests/             unit tests (fakes for models and Gemini); integration tests marked
evals/             questions.jsonl, search_questions.jsonl, thresholds.json, results.md, history.json
data/sources.json  pinned regulation PDFs (URLs and sha256); PDFs and index not committed
data/asked.json    everyday questions for each rule, to search with
docs/              roadmap, recording and screenshot of the app; updates/: what each new issue changed
Dockerfile, render.yaml, docker-compose.yml, Makefile; web/vercel.json
.github/workflows/ ci.yml, eval.yml, eval-incidents.yml, smoke.yml, rulebooks.yml
```

## Known limits

**Hosting and the demo**

- **Free hosting sleeps.** Render's free plan stops the service after 15 idle minutes, so the first question after that waits about 40 seconds (the page says so, and [starts the server](#deploy) as soon as it opens). The memory figures above come from local tests of the same image under a 512 MB limit.
- **Unknown article pages return HTTP 200.** They say "Not in the regulations" and tell search engines not to index them, but the loading message (shown while a sleeping API wakes) starts the response before the page knows the article is missing. Other unknown pages return 404.
- **The demo's limits are best-effort.** They live in memory, reset on restart and assume one instance. Client IPs come from proxy headers, which can be spoofed; the daily cap is what actually protects the quota.
- **Gemini free-tier quota.** `gemini-3.5-flash` allows just 20 requests per day, so answers use `gemini-3.5-flash-lite` and the judge `gemini-3.1-flash-lite`; each model has its own daily quota. Each allows 500 requests a day. A full eval of all setups is about 1,000 calls and doesn't fit in one day's quota; the runner stops on a daily-quota error and resumes on the next run. The live app, CI and local evals share these quotas when their keys come from the same Google project: a big eval can use up the live app's day (it did once, which is why there is a second model), and a CI eval can fail for lack of quota. Keys from separate projects avoid both.

**Extracting the regulations**

- **Text colour is lost.** The FIA marks this issue's changes in pink and non-binding comments in green; PitWall can't tell them apart from binding text.
- **The log can show a little too much.** A bracket that became another kind of bracket counts as a change, and so does a line that one file has in another place. Of a rule with many edits it shows the first ones, and says how many more there are.
- **Some parts of the car exist only as the FIA's CAD files**, such as the halo, so `/car` has no box for them, and the box of the energy recovery system is drawn without one of its cuts, as the page says. Where the rules only give limits for a plane, as for the cockpit, the page puts it halfway, or as far forward as it may go.
- Figures and drawings are not parsed. A table whose first column is merged over several rows has blank cells under the first one, as in the PDF.
- **"Now" is set by hand.** The season in force changes when someone changes one line in `data/sources.json` and one in `web/lib/season.ts`, and runs the evals. It doesn't happen by itself on 1 January.
- **Two seasons fit in the free host's memory.** Whether a third does hasn't been tried.
- A 2027 rule counts as the same one as in 2026 when at least half of its words are, in the same order. One that was rewritten more than that shows as removed and new, unless its heading gives it away.
- **Two things are not in the rules at all:** what the teams really spend, and how the prize money is shared. Questions about them are refused.

**Retrieval and answers**

- **The first search still misses about one new everyday question in four.** Before PitWall refuses one of these, [it looks again](#when-it-refuses) with the rulebook's words, which finds some of them. Real questions from the live app are the best source of what is missing.
- Broad questions ("what changes in 2027?") see at most six articles and what belongs with them, so the answer can be right but incomplete. For that one there is a [page with all of them](https://pitwall-web-one.vercel.app/regulations/changes).
- The false-change check reads years and articles, not meaning: a claim that names the right article and year but words the change wrongly is left to the prompt and the judge.
- **Seven of 253 answers leave out something they should say**, mostly an exception. The eval [finds these](#what-an-answer-leaves-out), but only for facts on its lists.
- **The short answer can be too short.** An answer starts with the shortest reply to the question. For a rule with a value for each of several cases, that can read like a note ("Hard 2, Medium 3, Soft 8; Alternative: 2, 4, 6").
- Quote verification proves a snippet exists in the cited article, not that it supports the answer; faithfulness is measured separately by the LLM judge.
- The retrieval-gate threshold (-8, `hybrid_rerank` only) is a first guess from a handful of questions. In-scope and out-of-scope scores overlap above it, so most refusals rely on the model and the quote check.
- The flash-lite models answer these lookups well, but harder multi-article questions may do better on a larger model; `GEMINI_MODEL` switches it.

**Evals**

- **The questions were drafted from the regulation text** (by Claude, then reviewed by a person, except the 23 that name a season, the 31 on the general, financial and operational rules, the 108 newest in everyday words, and the twelve whose expected answers have changed since), so the first 100 share the articles' vocabulary and overstate how well search works for a visitor. The 35 everyday questions were added to measure that gap. Their review corrected seven: `e028` said the 2027 red-flag text is the same as today's, when it drops a sentence, and the other six left out a detail or an article. An eighth, `e029` ("What is a Rain Hazard?"), had the right label but a poor answer, "not covered": PitWall now says the rule was deleted. Of the unreviewed ones, Claude read the 28 newest once more against the full articles and made one expected answer (`r012`) more complete; that isn't a second opinion, because it wrote them too. One label was widened after checking the text: `s035` also accepts B5.13.2, which states the same ten-car-length rule as B5.15.2.
- **One judge, not yet compared with a person.** Faithfulness is a single LLM judge's verdict. It is [tested with mistakes planted on purpose](#is-the-judge-any-good), but nobody has marked the same answers by hand; "partially supported" counts as a fail.
- **255 in-scope questions is small.** One question is 0.4 points, and nearly a point in everyday words, so differences of a few points between setups are noise.
- Latency in the eval is mostly Gemini network time and varies with load between runs, so compare setups on quality, not latency.

**Cost and privacy**

- **Cost figures are estimates.** The `gemini-3.5-flash-lite` price comes from third-party listings (Google's pricing page wasn't reachable when it was added), and prices change: check them against [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) and override with `MODEL_PRICES`. `output_tokens` includes thinking tokens, which `GEMINI_THINKING_LEVEL` decides.
- **A shared answer can't be taken back.** Anyone with the link can read the question and answer in it. Changing `SHARE_SECRET` stops all links at once, not one of them.
- **With tracing on, questions, answers and visitors' ratings are stored in the Langfuse project**, without the visitor's address, and the web app says so. The request log never includes the question text.

## Licence

The code is under the [MIT licence](LICENSE). It doesn't cover the regulations, which belong to the FIA: the PDFs are downloaded from fia.com when the project is built, and answers quote short passages with their source. The Archivo font is under the [SIL Open Font License](web/app/fonts/OFL.txt). PitWall is not affiliated with the FIA or Formula 1.
