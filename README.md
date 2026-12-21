# PitWall

[![CI](https://github.com/adityakad/Pitwall/actions/workflows/ci.yml/badge.svg)](https://github.com/adityakad/Pitwall/actions/workflows/ci.yml) [![Eval](https://github.com/adityakad/Pitwall/actions/workflows/eval.yml/badge.svg)](https://github.com/adityakad/Pitwall/actions/workflows/eval.yml)

Ask a question about the FIA Formula 1 Sporting or Technical Regulations and get an answer that cites the exact article (e.g. *Sporting Regulations, Art. 33.4*), with the quoted text it relied on. If the regulations don't support an answer, PitWall says so instead of guessing.

> **Status:** milestones 1–8 done (scaffold, ingestion, retrieval, `/ask`, evals, CI, tracing, web page and Render deploy config); the architecture diagram and README polish are next.

| | |
|---|---|
| Live demo | **[pitwall-r64n.onrender.com](https://pitwall-r64n.onrender.com)** (free plan: the first question after 15 idle minutes waits for a cold start) |
| Eval results | [`evals/results.md`](evals/results.md): 94% hit@5, 93% citation accuracy, 95% faithfulness, 100% refusal accuracy (`hybrid`, the deployed setup) |

![PitWall answering a question about tyre rules, citing Art. B6.3.6 with the quoted text](docs/screenshot.png)

## Architecture

_Mermaid diagram arrives in milestone 9._

Planned pipeline: PDF → article-level chunks → hybrid retrieval (BM25 + embeddings in Qdrant) → cross-encoder rerank → Gemini answer with citations → refusal check. Every request is traced in Langfuse.

## Run locally

Requirements: [uv](https://docs.astral.sh/uv/) and Python 3.12 (uv installs it if needed). Docker is optional.

```bash
cp .env.example .env    # fill in keys; see below
make install            # creates .venv, installs deps
make check              # lint + tests
make download           # fetch the pinned FIA PDFs into data/raw/
make ingest             # parse them into data/processed/chunks.jsonl
make index              # embed chunks into Qdrant (~1 min on CPU)
make search Q="How many drivers can a team use?"   # compare retrieval setups
make run                # web page and API on http://localhost:8000  (POST /ask, GET /health, docs at /docs)
make up                 # or: the same in Docker, index built into the image
```

The regulation PDFs are not committed. `make download` fetches the exact issues pinned in [`data/sources.json`](data/sources.json) from fia.com and checks their sha256.

### Source documents

| Document | Issue | Date |
|---|---|---|
| 2026 F1 Regulations, Section B [Sporting] | Issue 09 | 01/10/2026 |
| 2026 F1 Regulations, Section C [Technical] | Issue 21 | 19/10/2026 |

## Ingestion

`pitwall.ingest` turns each PDF into article-level chunks:

- Article ids follow the 2026 numbering, with the section letter: `B1.7.4`, `C3.10`. Each chunk is the deepest numbered unit, so a citation names the exact clause, and it keeps its heading (`Changes Of Driver`), heading path, PDF page range, document and issue.
- Contents pages and the per-page header band are dropped. A line that starts with an article id only opens a new chunk if the id plausibly follows the previous one; this keeps wrapped cross-references ("…Article ⏎ B5.9 will be followed.") and summary-table rows inside their article.
- Definitions appendices give one chunk per defined term (`Appendix C1`, "Aerodynamic Seal").
- *Approved changes for subsequent years* (Appendix B5) re-use article ids; those chunks carry `applies_from: 2027` and an id like `sporting:B2.5.2@2027`, so they never shadow the current rule.
- Articles longer than 2000 characters are split at line breaks into parts that keep the same article id.

A test checks that every sub-article listed in each document's table of contents ends up in a chunk.

## Retrieval

Four setups share one interface, `Retriever.search(query, k) -> list[RetrievedChunk]`, so the API and evals switch between them with one setting (`RETRIEVAL_SETUP`):

| Setup | How it works |
|---|---|
| `bm25` | BM25 (`rank-bm25`) over Snowball-stemmed tokens; article ids like `b1.7.4` stay single tokens |
| `vector` | `BAAI/bge-small-en-v1.5` embeddings (384-d) in Qdrant, cosine similarity |
| `hybrid` | top 30 from each, merged with reciprocal rank fusion (k=60): rank-based, so no score normalisation |
| `hybrid_rerank` | hybrid top 30 re-scored by the `ms-marco-MiniLM-L-6-v2` cross-encoder |

`hybrid` is the default and the deployed setup. On the full eval it matched `hybrid_rerank` on answer quality, it answers in about half the time (no ~0.9 s rerank), and it peaks near 400 MB of RAM against `hybrid_rerank`'s ~560 MB, which matters on a 512 MB free host.

Each result keeps every stage's score (`{"bm25": …, "vector": …, "rrf": …, "rerank": …}`) for tracing. BM25, the embedder and the reranker all see the chunk with its heading path and title prepended, so a short clause like "B1.7.1 …" still carries "Changes Of Driver".

Models run locally through [fastembed](https://github.com/qdrant/fastembed) (ONNX, CPU, no torch; ~150 MB in total) and download from Hugging Face on first use. Qdrant runs embedded on disk by default (`data/qdrant`), so nothing else needs to be running; set `QDRANT_URL` to use a Qdrant server (`docker compose --profile qdrant up -d qdrant`) or Qdrant Cloud. Unit tests use a fake embedder and reranker with in-memory Qdrant; `make test-integration` runs the real models.

### Environment variables

All are documented in [`.env.example`](.env.example). Every external service used has a free tier.

| Variable | Needed for |
|---|---|
| `GEMINI_API_KEY` | answer generation, LLM judge |
| `QDRANT_URL`, `QDRANT_API_KEY` | Qdrant server / Cloud (unset = embedded on disk) |
| `EMBEDDING_MODEL`, `RERANKER_MODEL`, `RETRIEVAL_SETUP` | retrieval (defaults are sensible) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `LANGFUSE_ENVIRONMENT` | tracing (unset = timings and logs only) |
| `MODEL_PRICES` | override the per-token prices used for the cost estimate |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY`, `DAILY_REQUEST_CAP`, `ANSWER_CACHE_SIZE` | public demo limits (defaults 5, 50, 300, 256) |
| `LOG_LEVEL` | API log level (`INFO` logs one line per request) |

## Answering

`POST /ask {"question": "..."}` retrieves the top 6 chunks (`hybrid` by default), asks Gemini for a JSON answer, then checks it before returning:

Real response (`gemini-3.5-flash`, `hybrid_rerank`), abridged:

```json
{
  "question": "When is the pit lane exit opened before the race for reconnaissance laps?",
  "answer": "For each Race, the pit lane exit is opened forty (40) minutes before the scheduled start of the formation lap and remains open for ten (10) minutes (Art. B5.2.2). From 2027 this changes to allow the FIA, at its sole discretion, to define the maximum number of reconnaissance laps each driver is permitted to cover (Art. B5.2.2, from 2027).",
  "refused": false,
  "cited_article_ids": ["B5.2.2"],
  "citations": [
    {"article_id": "B5.2.2", "title": "Reconnaissance Lap(s)", "page": 35, "applies_from": null,
     "quote": "For each Race, the Pit Lane exit will be opened forty (40) minutes before the scheduled start of the formation lap"},
    {"article_id": "B5.2.2", "title": "Reconnaissance Lap(s)", "page": 96, "applies_from": 2027,
     "quote": "At the sole discretion of the FIA, the maximum number of reconnaissance lap(s) each driver is permitted to cover"}
  ],
  "retrieval_setup": "hybrid_rerank",
  "usage": {"model": "gemini-3.5-flash", "input_tokens": 2086, "output_tokens": 2827}
}
```

It refuses rather than guesses, at three points:

| Check | When it refuses | `refusal_reason` |
|---|---|---|
| Retrieval gate | best cross-encoder score below `REFUSAL_MIN_SCORE` (-8); no LLM call | `no_relevant_text` |
| Model judgement | the model reports the passages don't contain the answer | `not_supported` |
| Quote verification | no citation quotes its passage verbatim (case, whitespace and typographic quotes ignored) | `unverified_citations` |

Citations whose quote isn't in the cited passage are dropped even when others survive, so every returned snippet exists in the regulations.

One exception, a repair rather than a pass: models sometimes miscopy a long quote by a single word (seen live: "must use at / at least" where the PDF wraps "must use at / least"), which refused a correctly grounded answer in 4 of the 12 attempts observed on that question. If a quote of 8+ words differs from a window of its passage by at most one word per 20, and no changed word contains a digit, the citation is kept with the **passage's own text** swapped in. A changed number is never repaired, because in regulations the number is the rule. Repairs are counted in the `verify` span. Passages from approved future changes are labelled in the prompt as not yet in force: answers give the current rule and may add "From 2027 this changes to …", with that citation's `applies_from` set.

## Evals

[`evals/questions.jsonl`](evals/questions.jsonl) holds 100 questions: 85 answerable from the regulations, each with the article ids a correct answer should cite (plus a short reference answer for reviewers), and 15 out-of-scope questions that must be refused (race results, people, the Financial regulations, other series, general knowledge). 20 of them (`"ci": true`) form the CI subset.

| Metric | What it measures |
|---|---|
| Hit@5, MRR@5 | is an expected article in the top 5 retrieved chunks, and how high |
| Citation accuracy | answered *and* cites an expected article with a verified quote (refusal = miss) |
| Faithfulness | LLM judge: every claim in the answer is backed by the cited passages |
| Refusal accuracy | out-of-scope questions refused |

```bash
make eval-retrieval   # retrieval metrics for all 4 setups, no LLM calls (~1 min)
make eval             # everything: answers + judge for all setups
make eval-ci          # the 20-question subset on hybrid_rerank
```

Every question's retrieved chunks, answer, citations and judge verdict are saved to `evals/runs/<setup>.jsonl`; re-runs reuse finished records and retry errored ones, so a run interrupted by rate limits can resume. Results: [`evals/results.md`](evals/results.md).

Full run, 85 in-scope + 15 out-of-scope questions per setup (answers: `gemini-3.5-flash-lite`, judge: `gemini-3.1-flash-lite`):

| Setup | Hit@5 | MRR@5 | Citation acc. | Answer rate | Faithfulness | Refusal acc. |
|---|---|---|---|---|---|---|
| `bm25` | 91.8% | 0.762 | 90.6% | 90.6% | 98.7% | 100% |
| `vector` | 94.1% | 0.844 | **94.1%** | **96.5%** | 96.3% | 100% |
| `hybrid` | 94.1% | 0.852 | 92.9% | 92.9% | 94.9% | 100% |
| `hybrid_rerank` | **95.3%** | **0.864** | 91.8% | 94.1% | 96.2% | 100% |

Reranking gives the best retrieval, but that doesn't carry through to citation accuracy: the setups differ by a few questions out of 85, which is within noise for this dataset. So the deployed default is `hybrid`, which also uses less memory and time (see [Retrieval](#retrieval)). What it gives up is the retrieval-gate refusal, which needs cross-encoder scores; refusal accuracy stayed at 100% without it, because the model and the quote check catch out-of-scope questions. [`evals/results.md`](evals/results.md) lists every miss, per setup, with what was retrieved and cited.

The judge is a different model from the answerer, so it never grades its own output. It sees the same passage headers as the answerer (including "approved future change, applies from 2027"); without them it marked correct "From 2027 …" sentences as unsupported.

## CI

Two GitHub Actions workflows:

| Workflow | Runs on | What it does |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | every push and pull request | `uv sync --locked`, `make lint` (ruff), `make test` (unit tests, no network), then builds the Docker image and starts it under a 512 MB memory limit to check `/health` and the page |
| [`eval.yml`](.github/workflows/eval.yml) | pushes that change `src/`, the eval questions or thresholds, the pinned sources or dependencies; or by hand | downloads the pinned PDFs, chunks and indexes them, runs the 20-question subset on `hybrid` (the deployed setup) with fresh Gemini calls, and fails if a metric is below [`evals/thresholds.json`](evals/thresholds.json) |

The gate is citation accuracy of at least 0.80 on the subset's 15 in-scope questions (it scores 0.867), with no errored questions. One question is worth 0.067, so the gate allows three misses: tight enough to catch a regression, loose enough that a single changed answer doesn't fail a build. The subset's results table goes into the job summary, and the per-question records are uploaded as an artifact.

The eval job needs a `GEMINI_API_KEY` repository secret (Settings → Secrets and variables → Actions) and spends about 35 free-tier calls per run, which is why it doesn't run on README or test-only changes. Locally: `make eval-ci`.

## Web page

`GET /` serves a single page (plain HTML, CSS and JavaScript in [`src/pitwall/static/`](src/pitwall/static/), no build step, nothing loaded from a CDN). It shows the answer, each cited article with its title, page and quoted text, a badge on approved changes not yet in force, and the model, tokens, cost estimate and latency. Every value from the API is inserted as text, never as HTML. It works on phones, follows the system dark mode, and refusals show why PitWall didn't answer.

## Deploy

[`render.yaml`](render.yaml) deploys PitWall to Render's free plan as a Docker web service:

1. In the Render dashboard, choose **New → Blueprint** and pick this repository.
2. Enter `GEMINI_API_KEY` when asked (and the Langfuse keys, or leave them empty to turn tracing off).
3. Render builds the image and switches traffic once `GET /health` returns 200.

The free plan has no persistent disk, so the Docker build downloads the pinned PDFs (sha256-checked), chunks them, builds the embedded Qdrant index and keeps the embedding model in the image (1.2 GB, about 2 minutes to build); the PDFs themselves are not kept. At startup the app loads the index and model before taking traffic, so `/health` means ready, and it returns 503 with the reason if the Gemini key or the index is missing, which fails the deploy rather than serving errors.

Measured locally in the built image with a 512 MB limit: ready 4 s after start, memory peaks at about 395 MB while answering (`hybrid_rerank` would peak near 560 MB and be killed), shutdown takes 1 s and flushes buffered traces.

A public demo shares one free Gemini quota, so `/ask` has guards (in memory, per instance):

| Guard | Default | Response |
|---|---|---|
| Answer cache | 256 questions, case and whitespace ignored | repeat questions cost nothing (`"cached": true`) |
| Per client | 5 a minute, 50 a day | 429 with a message |
| Whole service | 300 a day | 429 with a message |
| Gemini quota used up anyway | | 503 with a message |

## Observability

Every `/ask` request is one Langfuse trace when `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` are set (a free [Langfuse Cloud](https://cloud.langfuse.com) Hobby project works):

```
ask                         question in; answer, refusal reason, cited ids out
├── retrieval   (retriever) top-k article ids and scores
│   ├── hybrid  (retriever) 30 fused candidates
│   │   ├── bm25    (retriever)
│   │   └── vector  (retriever)
│   └── rerank              cross-encoder scores
├── generation  (generation) model, prompt, JSON answer, input/output tokens, cost
└── verify                  citations proposed vs. quote-verified
```

Langfuse shows each span's latency; the generation span carries token counts and a cost estimate, so Langfuse's cost dashboards work without configuring model prices there. Spans are opened through [`src/pitwall/tracing.py`](src/pitwall/tracing.py), a thin wrapper over the Langfuse SDK. It uses a context variable, so the retrievers add spans without a tracer being passed through them. Tracing can never fail a request: a Langfuse error is logged and the request carries on untraced. Without keys the same spans still time themselves.

Each response includes `usage.cost_usd`, `latency_ms`, per-stage `timings_ms` and the `trace_id`. The API also logs one JSON line per request, without the question text:

```json
{"event": "ask", "setup": "hybrid_rerank", "refused": false, "refusal_reason": null, "latency_ms": 2369.6,
 "timings_ms": {"bm25": 3.1, "vector": 33.6, "hybrid": 37.2, "rerank": 870.7, "retrieval": 908.2, "generation": 1459.9, "verify": 0.9},
 "model": "gemini-3.5-flash-lite", "input_tokens": 1828, "output_tokens": 303, "cost_usd": 0.0013059, "trace_id": "3451d2cd31edd2264cfb61a2e4af819a"}
```

**Cost** is estimated from Gemini's paid-tier list prices per 1M tokens ([`src/pitwall/pricing.py`](src/pitwall/pricing.py); thinking tokens count as output). The free tier PitWall runs on is billed $0, so the figure shows what the same traffic would cost on a paid key: about **$0.0013 per answer**, or $0.81 per 1,000 eval questions (refusals made before the LLM call cost nothing). A model without a known price gets `null`, not a guess.

The unit tests run the real Langfuse SDK with spans exported to memory, and check the span tree, observation types, token usage and cost (`tests/test_tracing.py`).

## Project layout

```
src/pitwall/    application code
tests/          unit tests
evals/          eval questions, thresholds, results
data/raw/       regulation PDFs (not committed)
```

## Known limits

- **Free hosting sleeps.** Render's free plan stops the service after 15 idle minutes, so the first question after that waits for a cold start (the page says so after a few seconds). The memory figures above come from local tests of the same image under a 512 MB limit.
- **The demo's limits are best-effort.** They live in memory, reset on restart and assume one instance, and client IPs come from proxy headers, which can be spoofed; the daily cap is what actually protects the quota.
- **Gemini free-tier quota.** PitWall uses the free tier only. `gemini-3.5-flash` allows just 20 requests per day, so answers use `gemini-3.5-flash-lite` and the judge `gemini-3.1-flash-lite`; each model has its own daily quota. A full eval is about 740 calls (4 setups x 100 answers, plus judgements) and ran out of one day's quota a dozen questions short of the end. The runner stops on a daily-quota error, keeps finished records and resumes on the next run. The 20-question CI subset needs about 35 calls, so many eval runs in one day can still exhaust it and fail the Eval workflow; re-run it the next day.
- **Lite models.** The flash-lite models answer well on these lookups, but harder multi-article questions may do better on a larger model; `GEMINI_MODEL` switches it.
- **One judge, no human calibration yet.** Faithfulness is a single LLM judge's verdict, with no human-labelled agreement check; "partially supported" counts as a fail.
- **p50 latency in the eval is mostly Gemini network time** and varies with load between runs (the setups ran at different times), so compare setups on quality, not latency.
- **Eval questions were drafted from the regulation text** (by Claude, then reviewed by a person), so they share the articles' vocabulary and likely overstate retrieval quality. One label was widened after checking the text: `s035` also accepts B5.13.2, which states the same ten-car-length rule as B5.15.2. `s042` ("internal combustion engines … in a season") misses in every setup because the article says "Championship", not "season".

- **Text colour is lost in extraction.** The FIA marks changes in pink and non-binding comments in green; PitWall can't tell them apart from binding text. Struck-through text is kept, so an amended value can read "290km 305km" (old and new side by side).
- Approved future changes (2027+) are indexed alongside current rules and labelled `applies_from`; they can take several of the top-5 slots for questions about those articles.
- The cross-encoder adds roughly 1 s per query on CPU (30 candidates).
- The retrieval-gate threshold (-8) is a first guess from a handful of questions; in-scope and out-of-scope scores overlap above it, so most refusals rely on the model and the quote check.
- `output_tokens` includes any thinking tokens. The larger flash model often used 1-3k per answer; flash-lite averages about 130. `GEMINI_THINKING_BUDGET` caps it.
- Quote verification proves a snippet exists in the cited article, not that it supports the answer; faithfulness is measured separately by the LLM judge.
- **Cost figures are estimates.** The `gemini-3.5-flash-lite` price comes from third-party listings (Google's pricing page wasn't reachable when it was added), and prices change: check them against [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) and override with `MODEL_PRICES`.
- With tracing on, questions and answers are stored in the Langfuse project; the request log never includes the question text.
- Figures and drawings are not parsed. Tables come through as flattened text.
