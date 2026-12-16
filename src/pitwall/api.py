"""HTTP API: GET /health, POST /ask."""

import logging
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from pitwall import __version__
from pitwall.answer import Answerer, AskRequest, AskResponse
from pitwall.config import Settings, get_settings

logger = logging.getLogger("pitwall.api")


class Health(BaseModel):
    status: str
    version: str


app = FastAPI(
    title="PitWall",
    version=__version__,
    description="Cited answers from the 2026 FIA F1 Sporting and Technical Regulations.",
)


class NotConfiguredError(RuntimeError):
    pass


def build_answerer(settings: Settings) -> Answerer:
    from pitwall.answer.generator import GeminiGenerator
    from pitwall.retrieval import RetrievalComponents

    if settings.gemini_api_key is None:
        raise NotConfiguredError("GEMINI_API_KEY is not set")
    setup = settings.retrieval_setup
    try:
        retriever = RetrievalComponents(settings).build(setup)
    except (FileNotFoundError, RuntimeError) as exc:
        raise NotConfiguredError(str(exc)) from exc
    generator = GeminiGenerator(
        settings.gemini_api_key.get_secret_value(),
        settings.gemini_model,
        settings.gemini_thinking_budget,
        settings.gemini_max_output_tokens,
    )
    min_score = settings.refusal_min_score if setup.endswith("_rerank") else None
    return Answerer(retriever, generator, k=settings.answer_k, min_score=min_score)


@lru_cache
def _answerer() -> Answerer:
    return build_answerer(get_settings())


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
