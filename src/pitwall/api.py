"""HTTP API: GET /health, POST /ask."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from pitwall import __version__
from pitwall.answer import Answerer, AskRequest, AskResponse
from pitwall.config import Settings, get_settings
from pitwall.tracing import Tracer, make_tracer

logger = logging.getLogger("pitwall.api")


class Health(BaseModel):
    status: str
    version: str


@lru_cache
def get_tracer() -> Tracer:
    return make_tracer(get_settings())


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger.info("tracing: %s", "langfuse" if get_tracer().enabled else "off (timings only)")
    yield
    get_tracer().shutdown()  # flush buffered spans before the process exits


app = FastAPI(
    lifespan=lifespan,
    title="PitWall",
    version=__version__,
    description="Cited answers from the 2026 FIA F1 Sporting and Technical Regulations.",
)


class NotConfiguredError(RuntimeError):
    pass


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


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(status="ok", version=__version__)


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, answerer: Annotated[Answerer, Depends(get_answerer)]) -> AskResponse:
    try:
        return answerer.ask(request.question.strip())
    except Exception as exc:  # LLM/API failure: log it, don't leak internals to the client
        logger.exception("answer generation failed")
        raise HTTPException(status_code=502, detail="Answer generation failed") from exc
