"""HTTP API: GET / (web page), GET /health, POST /ask."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pitwall import __version__
from pitwall.answer import Answerer, AskRequest, AskResponse
from pitwall.answer.generator import is_quota_error
from pitwall.config import Settings, get_settings
from pitwall.limits import AnswerCache, RateLimiter
from pitwall.tracing import Tracer, make_tracer

logger = logging.getLogger("pitwall.api")
STATIC_DIR = Path(__file__).parent / "static"

LIMIT_MESSAGES = {
    "client_minute": "You're asking quickly: please wait a minute and try again.",
    "client_day": "You've reached today's question limit for this demo. Try again tomorrow.",
    "daily_cap": (
        "The demo has used today's free question allowance. Try again tomorrow, or run "
        "PitWall locally with your own key."
    ),
}


class Health(BaseModel):
    status: str
    version: str
    retrieval_setup: str | None = None
    detail: str | None = None


class NotConfiguredError(RuntimeError):
    pass


@lru_cache
def get_tracer() -> Tracer:
    return make_tracer(get_settings())


@lru_cache
def get_limiter() -> RateLimiter:
    s = get_settings()
    return RateLimiter(s.rate_limit_per_minute, s.rate_limit_per_day, s.daily_request_cap)


@lru_cache
def get_cache() -> AnswerCache:
    return AnswerCache(get_settings().answer_cache_size)


def build_answerer(settings: Settings, tracer: Tracer | None = None) -> Answerer:
    from pitwall.answer.generator import GeminiGenerator
    from pitwall.answer.service import make_answerer
    from pitwall.retrieval import RetrievalComponents

    if settings.gemini_api_key is None:
        raise NotConfiguredError("GEMINI_API_KEY is not set")
    try:
        retriever = RetrievalComponents(settings).build(settings.retrieval_setup)
    except (FileNotFoundError, RuntimeError) as exc:
        raise NotConfiguredError(str(exc)) from exc
    generator = GeminiGenerator(
        settings.gemini_api_key.get_secret_value(),
        settings.gemini_model,
        settings.gemini_thinking_budget,
        settings.gemini_max_output_tokens,
    )
    return make_answerer(retriever, generator, settings, tracer)


@lru_cache
def _answerer() -> Answerer:
    return build_answerer(get_settings(), get_tracer())


def get_answerer() -> Answerer:
    try:
        return _answerer()
    except NotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=f"Service not configured: {exc}") from exc


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info("tracing: %s", "langfuse" if get_tracer().enabled else "off (timings only)")
    try:  # load the index and models now, so the first visitor doesn't wait for them
        answerer = _answerer()
        answerer.retriever.search("warm-up", k=1)
        logger.info("ready: %s", answerer.retriever.name)
    except NotConfiguredError as exc:
        logger.error("not ready: %s", exc)
    yield
    get_tracer().shutdown()  # flush buffered spans before the process exits


app = FastAPI(
    lifespan=lifespan,
    title="PitWall",
    version=__version__,
    description="Cited answers from the 2026 FIA F1 Sporting and Technical Regulations.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", response_model=Health, responses={503: {"model": Health}})
def health():
    """Ready = index, models and Gemini key loaded. Render's health check uses this."""
    try:
        answerer = _answerer()
    except NotConfiguredError as exc:
        body = Health(status="unavailable", version=__version__, detail=str(exc))
        return JSONResponse(status_code=503, content=body.model_dump())
    return Health(status="ok", version=__version__, retrieval_setup=answerer.retriever.name)


@app.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    http: Request,
    answerer: Annotated[Answerer, Depends(get_answerer)],
) -> AskResponse:
    question = request.question.strip()
    cache = get_cache()
    if (hit := cache.get(question)) is not None:
        return hit
    client = http.client.host if http.client else "unknown"
    if (reason := get_limiter().check(client)) is not None:
        raise HTTPException(status_code=429, detail=LIMIT_MESSAGES[reason])
    try:
        response = answerer.ask(question)
    except Exception as exc:  # LLM/API failure: log it, don't leak internals to the client
        if is_quota_error(exc):
            logger.warning("gemini quota exhausted")
            raise HTTPException(
                status_code=503,
                detail="The free Gemini quota is used up for now. Please try again later.",
            ) from exc
        logger.exception("answer generation failed")
        raise HTTPException(status_code=502, detail="Answer generation failed") from exc
    cache.put(response)
    return response
