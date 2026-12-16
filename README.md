# PitWall

Ask a question about the FIA Formula 1 Sporting or Technical Regulations and get an answer that cites the exact article (e.g. *Sporting Regulations, Art. 33.4*), with the quoted text it relied on. If the regulations don't support an answer, PitWall says so instead of guessing.

> **Status:** work in progress. Milestone 1 (scaffold) done.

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
make run                # API on http://localhost:8000  (GET /health)
make up                 # or: Qdrant + API in Docker
```

Put the regulation PDFs in `data/raw/` (they are not committed).

### Environment variables

All are documented in [`.env.example`](.env.example). Every external service used has a free tier.

| Variable | Needed for |
|---|---|
| `GEMINI_API_KEY` | answer generation, LLM judge |
| `QDRANT_URL`, `QDRANT_API_KEY` | vector store (key only for Qdrant Cloud) |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | tracing |

## Evals

_TBD (milestone 5)._

## Project layout

```
src/pitwall/    application code
tests/          unit tests
evals/          eval questions, thresholds, results
data/raw/       regulation PDFs (not committed)
```

## Known limits

_TBD._
