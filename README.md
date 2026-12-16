# PitWall

Ask a question about the FIA Formula 1 Sporting or Technical Regulations and get an answer that cites the exact article (e.g. *Sporting Regulations, Art. 33.4*), with the quoted text it relied on. If the regulations don't support an answer, PitWall says so instead of guessing.

> **Status:** work in progress. Milestones 1 (scaffold) and 2 (ingestion) done.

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
make run                # API on http://localhost:8000  (GET /health)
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

- **Text colour is lost in extraction.** The FIA marks changes in pink and non-binding comments in green; PitWall can't tell them apart from binding text. Struck-through text is kept, so an amended value can read "290km 305km" (old and new side by side).
- Figures and drawings are not parsed. Tables come through as flattened text.
