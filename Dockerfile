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

# The base image comes without Python's own library compiled, and uv compiles only the packages.
# Without this, every start compiles both again, on a host with a tenth of a processor.
RUN python -m compileall -q --invalidation-mode unchecked-hash \
      "$(python -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')" src

# Run as a non-root user. The code and venv stay root-owned (read-only); only data/ and the
# model cache are writable.
RUN useradd --create-home --uid 1000 pitwall && mkdir -p data .cache && chown pitwall data .cache
USER pitwall
ENV PATH="/app/.venv/bin:$PATH"

# Build the regulation index into the image: Render's free plan has no persistent disk.
# Downloads the pinned PDFs (sha256-checked), chunks them, embeds them into embedded Qdrant
# and keeps the embedding model; the PDFs themselves are not kept.
COPY --chown=pitwall data/sources.json data/asked.json data/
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

# Blocks above 1 MB, such as the vectors, go straight back to the system when they are freed. glibc
# raises that limit by itself after the first big one, and the app then peaked at 440 to 470 MB, not
# 410. It costs a search about 3 ms.
ENV MALLOC_MMAP_THRESHOLD_=1048576

# One thread for the embedding model and for numpy, not one per core of the host: threads that wait
# keep spinning, and use up a tenth of a processor.
ENV MODEL_THREADS=1 \
    OPENBLAS_NUM_THREADS=1

# uvicorn takes the client IP from X-Forwarded-For (Render's proxy), for per-client limits.
ENV PORT=8000 \
    FORWARDED_ALLOW_IPS="*"
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=2)"

# Render sets $PORT; default to 8000 locally.
# No shell in between: the app gets SIGTERM directly, so it shuts down cleanly and flushes traces.
CMD ["python", "-m", "pitwall.serve"]
