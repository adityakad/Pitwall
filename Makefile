.DEFAULT_GOAL := help
.PHONY: help install lint format test test-integration check download ingest index search eval eval-ci eval-retrieval run up down logs docker-build clean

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

ingest: ## Parse data/raw/*.pdf into data/processed/chunks.jsonl
	uv run python -m pitwall.ingest build

index: ## Embed chunks into Qdrant (embedded on disk unless QDRANT_URL is set)
	uv run python -m pitwall.retrieval index

search: ## Compare retrieval setups: make search Q="your question"
	uv run python -m pitwall.retrieval search "$(Q)"

eval: ## Full eval (all setups, 100 questions, answers + judge) -> evals/results.md
	uv run python -m pitwall.evals run

eval-ci: ## 20-question CI subset on the deployed setup; fails below evals/thresholds.json
	uv run python -m pitwall.evals run --subset ci --setups hybrid --check evals/thresholds.json $(EVAL_ARGS)

eval-retrieval: ## Retrieval metrics only (no LLM calls, no API key needed)
	uv run python -m pitwall.evals run --retrieval-only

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

clean: ## Remove caches
	rm -rf .pytest_cache .ruff_cache **/__pycache__
