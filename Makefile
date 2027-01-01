.DEFAULT_GOAL := help
.PHONY: help install lint format test test-integration check download ingest index search eval eval-ci eval-judge eval-publish eval-ratings eval-rephrased eval-retrieval eval-search run up down logs docker-build clean web-install web-dev web-check web-demo web-e2e atlas answers verdicts eval-incidents eval-incidents-ci test-documents update update-report log asked

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Create .venv with Python 3.12 and install all deps
	uv sync

lint: ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

format: ## Auto-fix lint issues and format
	uv run ruff check --fix .
	uv run ruff format .

test: ## Run unit tests (no network, no model downloads)
	uv run pytest

test-integration: ## Run tests that download models / call external services
	uv run pytest -m integration

check: lint test ## Lint + tests (what CI runs)

download: ## Fetch the pinned regulation PDFs into data/raw (sha256-checked)
	uv run python -m pitwall.ingest download

test-documents: ## Fetch the issues that tests/test_ingest_pdf.py knows by heart
	uv run python -m pitwall.ingest download --manifest tests/issues.json

ingest: ## Parse the pinned PDFs into data/processed/chunks.jsonl
	uv run python -m pitwall.ingest build

asked: ## Write everyday questions for the rules that have none yet, to search with (Gemini, a few calls)
	uv run python -m pitwall.retrieval asked

index: ## Embed the chunks and their everyday questions and save the vectors in data/qdrant (or in Qdrant, if QDRANT_URL is set)
	uv run python -m pitwall.retrieval index

atlas: ## Rebuild what the web app shows of the rulebook without asking the API: map, wall, closest rules, examples
	uv run --with scikit-learn python -m pitwall.atlas
	uv run python -m pitwall.solids
	WEB_APP_URL=https://pitwall-web-one.vercel.app uv run python -m pitwall.mcp_server web/data/connect.json

answers: ## Answer the web app's suggested questions ahead of time (Gemini calls only for what changed)
	uv run python -m pitwall.prepared $(ANSWERS_ARGS)

verdicts: ## Judge the example incidents of "Was that legal?" ahead of time (Gemini calls only for what changed)
	uv run python -m pitwall.stewards.prepared $(VERDICTS_ARGS)

update: ## Has the FIA published a newer issue? Then read it and put it in the place of the old one
	uv run python -m pitwall.update prepare $(if $(REHEARSE),--rehearse $(REHEARSE))

update-report: ## What the update changes, word by word (after make update index atlas answers verdicts)
	uv run python -m pitwall.update report

log: ## Add the issues that the FIA lists to the rulebook log, each compared with the one before it
	uv run python -m pitwall.rulelog $(if $(AGAIN),--again $(AGAIN))

search: ## Compare retrieval setups: make search Q="your question"
	uv run python -m pitwall.retrieval search "$(Q)"

eval: ## Full eval (all setups and questions, answers + judge) -> evals/results.md
	uv run python -m pitwall.evals run

eval-publish: ## Put the last full eval on the web app's evals page: make eval-publish NAME="..." CHANGED="..."
	uv run python -m pitwall.evals publish --name "$(NAME)" --changed "$(CHANGED)"

eval-ratings: ## Draft eval questions from the answers visitors marked as wrong (reads Langfuse)
	uv run python -m pitwall.evals ratings

eval-judge: ## Does the judge see mistakes planted on purpose? (about 65 calls)
	uv run python -m pitwall.evals judge-check

eval-rephrased: ## Is a question asked again in other words told from a different one? (no LLM calls)
	uv run python -m pitwall.evals rephrased

eval-ci: ## CI subset on the deployed setup; fails below evals/thresholds.json
	uv run python -m pitwall.evals run --subset ci --setups hybrid --check evals/thresholds.json $(EVAL_ARGS)

eval-retrieval: ## Retrieval metrics only (no LLM calls, no API key needed)
	uv run python -m pitwall.evals run --retrieval-only

eval-search: ## Does the first search find the right rule? (no LLM calls) -> evals/search.md
	uv run python -m pitwall.evals search --check evals/search_thresholds.json

eval-incidents: ## Are the verdicts of "Was that legal?" right? All test incidents (up to 240 calls) -> evals/incidents.md
	uv run python -m pitwall.evals incidents --publish

eval-incidents-ci: ## The incidents CI judges; fails below evals/incident_thresholds.json
	uv run python -m pitwall.evals incidents --subset ci --out evals/incidents-ci.md --check evals/incident_thresholds.json $(EVAL_ARGS)

run: ## Run the API locally with reload on :8000
	uv run uvicorn pitwall.api:app --reload --port 8000

up: ## Start the API in Docker (index built into the image), http://localhost:8000
	docker compose up --build -d

down: ## Stop Docker services
	docker compose down

logs: ## Tail Docker logs
	docker compose logs -f

docker-build: ## Build the API image
	docker build -t pitwall:local .

web-install: ## Install the web app's dependencies (Node 22+)
	cd web && npm ci

web-dev: ## Run the web app on http://localhost:3000 against the API on :8000 (make run)
	cd web && NEXT_PUBLIC_API_URL=$${NEXT_PUBLIC_API_URL:-http://localhost:8000} npm run dev

web-check: ## Typecheck, test and build the web app (what CI runs)
	cd web && npm run typecheck && npm test && npm run build

clean: ## Remove caches
	rm -rf .pytest_cache .ruff_cache **/__pycache__

web-e2e: ## Browser tests of the web app against a mock API (Playwright; builds the app)
	cd web && npm run e2e

web-demo: ## Record docs/demo.webp, the README's film, from a site running on :3100 (needs ffmpeg)
	cd web && node e2e/record.mjs http://localhost:3100 ../docs/demo.webp
