# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies first, so code changes don't bust the dependency layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

# Run as a non-root user. The code and venv stay root-owned (read-only); only data/ and the
# model cache are writable.
RUN useradd --create-home --uid 1000 pitwall && mkdir -p data .cache && chown pitwall data .cache
USER pitwall
ENV PATH="/app/.venv/bin:$PATH"

# Build the regulation index into the image: Render's free plan has no persistent disk.
# Downloads the pinned PDFs (sha256-checked), chunks them, embeds them into embedded Qdrant
# and keeps the embedding model; the PDFs themselves are not kept.
COPY --chown=pitwall data/sources.json data/sources.json
ARG HF_HUB_DISABLE_XET=
RUN python -m pitwall.ingest download \
 && python -m pitwall.ingest build \
 && python -m pitwall.retrieval index \
 && rm -f data/raw/*.pdf

# The suggested questions' answers, shared with the web app. After the index: a new answer
# shouldn't rebuild it.
COPY web/data/answers.json web/data/answers.json
COPY data/checked_answers.json data/checked_answers.json

# glibc keeps separate memory pools per thread, up to 8 per core, and gives little back. Two are
# plenty here and save about 60 MB under load (Render's free plan stops the app at 512 MB).
ENV MALLOC_ARENA_MAX=2

# uvicorn takes the client IP from X-Forwarded-For (Render's proxy), for per-client limits.
ENV PORT=8000 \
    FORWARDED_ALLOW_IPS="*"
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=2)"

# Render sets $PORT; default to 8000 locally.
# exec: uvicorn gets SIGTERM directly, so it shuts down cleanly and flushes traces.
CMD ["sh", "-c", "exec uvicorn pitwall.api:app --host 0.0.0.0 --port ${PORT}"]
