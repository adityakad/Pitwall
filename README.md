# PitWall

Ask a question about the FIA Formula 1 Sporting or Technical Regulations and get an answer that cites the exact article (e.g. *Sporting Regulations, Art. 33.4*), with the quoted text it relied on. If the regulations don't support an answer, PitWall says so instead of guessing.

> **Status:** work in progress. Milestones 1–4 done; milestone 5 (evals) in progress.

| | |
|---|---|
| Live demo | _TBD (milestone 8)_ |
| Eval results | _TBD (milestone 5), see `evals/results.md`_ |

## Architecture

_Mermaid diagram arrives in milestone 9._

Planned pipeline: PDF → article-level chunks → hybrid retrieval (BM25 + embeddings in Qdrant) → cross-encoder rerank → Gemini answer with citations → refusal check. Every request is traced in Langfuse.

## Run locally

Requirements: [uv](https://docs.astral.sh/uv/), Docker (for Qdrant), Python 3.12 (uv installs it if needed).

```bash
cp .env.example .env    # fill in keys; see below
make install            # creates .venv, installs deps
make check              # lint + tests
make download           # fetch the pinned FIA PDFs into data/raw/
make ingest             # parse them into data/processed/chunks.jsonl
make index              # embed chunks into Qdrant (~1 min on CPU)
make search Q="How many drivers can a team use?"   # compare retrieval setups
make run                # API on http://localhost:8000  (GET /health, POST /ask, docs at /docs)
make up                 # or: Qdrant + API in Docker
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

Each result keeps every stage's score (`{"bm25": …, "vector": …, "rrf": …, "rerank": …}`) for tracing. BM25, the embedder and the reranker all see the chunk with its heading path and title prepended, so a short clause like "B1.7.1 …" still carries "Changes Of Driver".

Models run locally through [fastembed](https://github.com/qdrant/fastembed) (ONNX, CPU, no torch; ~150 MB in total) and download from Hugging Face on first use. Qdrant runs embedded on disk by default (`data/qdrant`), so nothing else needs to be running; set `QDRANT_URL` to use the Docker service (`make up`) or Qdrant Cloud. Unit tests use a fake embedder and reranker with in-memory Qdrant; `make test-integration` runs the real models.

### Environment variables

All are documented in [`.env.example`](.env.example). Every external service used has a free tier.

| Variable | Needed for |
|---|---|
| `GEMINI_API_KEY` | answer generation, LLM judge |
| `QDRANT_URL`, `QDRANT_API_KEY` | Qdrant server / Cloud (unset = embedded on disk) |
| `EMBEDDING_MODEL`, `RERANKER_MODEL`, `RETRIEVAL_SETUP` | retrieval (defaults are sensible) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | tracing |

## Answering

`POST /ask {"question": "..."}` retrieves the top 6 chunks (`hybrid_rerank` by default), asks Gemini for a JSON answer, then checks it before returning:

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

Citations whose quote isn't in the cited passage are dropped even when others survive, so every returned snippet exists in the regulations. Passages from approved future changes are labelled in the prompt as not yet in force: answers give the current rule and may add "From 2027 this changes to …", with that citation's `applies_from` set.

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

Retrieval, 85 in-scope questions:

| Setup | Hit@5 | MRR@5 |
|---|---|---|
| `bm25` | 91.8% | 0.759 |
| `vector` | 94.1% | 0.844 |
| `hybrid` | 94.1% | 0.850 |
| `hybrid_rerank` | **95.3%** | **0.864** |

Answer-level metrics are pending: see [Known limits](#known-limits) on the Gemini free-tier quota.

## Project layout

```
src/pitwall/    application code
tests/          unit tests
evals/          eval questions, thresholds, results
data/raw/       regulation PDFs (not committed)
```

## Known limits

- **Gemini free-tier quota.** `gemini-3.5-flash` allows 20 requests per day per project on the free tier. A full eval needs about 730 calls (4 setups x 100 answers + judge) and the CI subset about 35, so answer-level metrics need either a model with a larger free quota or a paid key.
- **Eval questions were drafted from the regulation text** (by Claude, pending human review), so they share the articles' vocabulary and likely overstate retrieval quality. `s042` ("internal combustion engines … in a season") misses in every setup because the article says "Championship", not "season".

- **Text colour is lost in extraction.** The FIA marks changes in pink and non-binding comments in green; PitWall can't tell them apart from binding text. Struck-through text is kept, so an amended value can read "290km 305km" (old and new side by side).
- Approved future changes (2027+) are indexed alongside current rules and labelled `applies_from`; they can take several of the top-5 slots for questions about those articles.
- The cross-encoder adds roughly 1 s per query on CPU (30 candidates).
- The retrieval-gate threshold (-8) is a first guess from a handful of questions; in-scope and out-of-scope scores overlap above it, so most refusals rely on the model and the quote check.
- `output_tokens` includes the model's thinking tokens (often 1-3k per answer), which dominates latency; `GEMINI_THINKING_BUDGET` can cap it.
- Quote verification proves a snippet exists in the cited article, not that it supports the answer; faithfulness is measured separately (LLM judge, milestone 5).
- Figures and drawings are not parsed. Tables come through as flattened text.
