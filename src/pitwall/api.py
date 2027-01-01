"""HTTP API.

- `GET /` (simple web page), `GET /health`
- `POST /ask` (one JSON answer) and `POST /ask/stream` (progress events, then the answer)
- `POST /verdicts` and `POST /verdicts/stream`: was what someone describes legal?
- `GET /shared/{token}`, `GET /verdicts/{token}`: the answer or verdict carried by a share link
- `GET /regulations...`: documents, contents, entries, changes and search for the browser
- `POST /mcp`: the rules for other AI assistants (see pitwall.mcp_server)
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.routing import Route

from pitwall import __version__, feedback
from pitwall.answer import Answerer, AskRequest, AskResponse, Turn
from pitwall.answer.generator import is_quota_error
from pitwall.assistants import MCP_HEADERS, Assistants
from pitwall.config import Settings, get_settings
from pitwall.headlines import Headline, headlines
from pitwall.ingest.chunker import without_table_marks
from pitwall.ingest.models import Chunk
from pitwall.ingest.updates import edition as edition_of
from pitwall.library import (
    ChangedEntry,
    Contents,
    Document,
    Entry,
    EntrySummary,
    Library,
    entry_id,
)
from pitwall.limits import AnswerCache, RateLimiter, VerdictCache
from pitwall.memory import finish_loading
from pitwall.prepared import named, servable
from pitwall.share import MAX_TOKEN_CHARS, SharedAnswer, make_token, read_token
from pitwall.stewards import IncidentRequest, Stewards, Verdict
from pitwall.stewards import prepared as examples
from pitwall.stewards import share as verdict_share
from pitwall.stewards.service import UNCONFIRMED
from pitwall.tracing import Tracer, make_tracer

if TYPE_CHECKING:
    from mcp.server import MCPServer

    from pitwall.mcp_server import Rulebook

logger = logging.getLogger("pitwall.api")
STATIC_DIR = Path(__file__).parent / "static"
# Regulation text only changes with a new deploy: let browsers and the CDN cache it.
BROWSE_CACHE = "public, max-age=3600"

LIMIT_MESSAGES = {
    "client_minute": "You're asking quickly: please wait a minute and try again.",
    "client_day": "You've reached today's question limit for this demo. Try again tomorrow.",
    "daily_cap": (
        "The demo has used today's free question allowance. Try again tomorrow, or run "
        "PitWall locally with your own key."
    ),
}
QUOTA_MESSAGE = "The free Gemini quota is used up for now. Please try again later."


class Health(BaseModel):
    status: str
    version: str
    retrieval_setup: str | None = None
    detail: str | None = None
    records_questions: bool = Field(
        default=False,
        description="Tracing is on: questions and answers are kept, without who asked them.",
    )


class SearchHit(BaseModel):
    entry: EntrySummary
    snippet: str
    exact: bool = False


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
def get_rating_limiter() -> RateLimiter:
    """A rating costs no Gemini call, but it shouldn't fill the tracing quota either."""
    return RateLimiter(per_minute=10, per_day=100, daily_cap=1000)


def prepared_answers() -> list[AskResponse]:
    """Answers to the suggested questions, and those that the eval marked as right. Each is
    checked against the regulations and signed."""
    settings = get_settings()
    try:
        answers = [
            answer
            for path in (settings.checked_answers_path, settings.prepared_answers_path)
            for answer in servable(path, _library().parts)
        ]
    except FileNotFoundError:  # no regulations: nothing to check them against
        return []
    if secret := settings.share_secret:
        for answer in answers:
            answer.share = make_token(answer, secret.get_secret_value(), answer.prepared_on)
    return answers


@lru_cache
def get_cache() -> AnswerCache:
    return AnswerCache(get_settings().answer_cache_size, prepared_answers(), _this_season())


def prepared_verdicts() -> list[Verdict]:
    """Verdicts on the examples that the web app shows, checked against the regulations."""
    settings = get_settings()
    try:
        verdicts = examples.servable(settings.prepared_verdicts_path, _library().parts)
    except FileNotFoundError:
        return []
    if secret := settings.share_secret:
        for verdict in verdicts:
            key, day = secret.get_secret_value(), verdict.prepared_on
            verdict.share = verdict_share.make_token(verdict, key, day)
    return verdicts


@lru_cache
def get_verdict_cache() -> VerdictCache:
    return VerdictCache(get_settings().answer_cache_size, prepared_verdicts())


@lru_cache(maxsize=1)
def _chunks(path: Path) -> list[Chunk]:
    """The regulations' text, once: search and the browser share it."""
    from pitwall.retrieval.base import load_chunks

    return load_chunks(path)


def _this_season() -> int:
    from pitwall.retrieval.seasons import Seasons

    try:
        return Seasons(_chunks(get_settings().chunks_path)).asked("")
    except FileNotFoundError:
        return 0


def build_answerer(settings: Settings, tracer: Tracer | None = None) -> Answerer:
    from pitwall.answer.condense import GeminiCondenser
    from pitwall.answer.context import Context
    from pitwall.answer.generator import FallbackGenerator, GeminiGenerator
    from pitwall.answer.service import make_answerer
    from pitwall.answer.wording import QUESTIONS, GeminiWording
    from pitwall.retrieval import RetrievalComponents

    if settings.gemini_api_key is None:
        raise NotConfiguredError("GEMINI_API_KEY is not set")
    try:
        components = RetrievalComponents(settings, chunks=_chunks(settings.chunks_path))
        retriever = components.build(settings.retrieval_setup)
        context = Context(components.chunks)
    except (FileNotFoundError, RuntimeError) as exc:
        raise NotConfiguredError(str(exc)) from exc
    key = settings.gemini_api_key.get_secret_value()
    second = settings.gemini_fallback_model
    options = (settings.gemini_thinking_level, settings.gemini_max_output_tokens)
    if second and second != settings.gemini_model:
        # Fewer retries on the first model: the second is quicker than waiting.
        generator = FallbackGenerator(
            GeminiGenerator(key, settings.gemini_model, *options, attempts=2),
            GeminiGenerator(key, second, *options),
        )
    else:
        generator = GeminiGenerator(key, settings.gemini_model, *options)
    condenser = GeminiCondenser(key, settings.condense_model)
    wording = GeminiWording(key, settings.condense_model, QUESTIONS)
    return make_answerer(retriever, generator, settings, tracer, condenser, context, wording)


@lru_cache
def _answerer() -> Answerer:
    return build_answerer(get_settings(), get_tracer())


def get_answerer() -> Answerer:
    try:
        return _answerer()
    except NotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=f"Service not configured: {exc}") from exc


def build_stewards(
    settings: Settings, answerer: Answerer, tracer: Tracer | None = None
) -> Stewards:
    """They search with the answerer's index and models, so they take hardly any more memory."""
    from pitwall.answer.generator import FallbackGenerator
    from pitwall.answer.wording import GeminiWording
    from pitwall.stewards import GeminiDrafter

    key = settings.gemini_api_key.get_secret_value()
    options = (settings.gemini_thinking_level, settings.gemini_max_output_tokens)
    first, second = settings.gemini_model, settings.gemini_fallback_model
    if second and second != first:
        drafter = FallbackGenerator(
            GeminiDrafter(key, first, *options, attempts=2), GeminiDrafter(key, second, *options)
        )
    else:
        drafter = GeminiDrafter(key, first, *options)
    return Stewards(
        answerer.retriever,
        drafter,
        _chunks(settings.chunks_path),
        answerer.context,
        k=settings.answer_k,
        tracer=tracer,
        prices=settings.model_prices,
        wording=GeminiWording(key, settings.condense_model),
    )


@lru_cache
def _stewards() -> Stewards:
    return build_stewards(get_settings(), _answerer(), get_tracer())


def get_stewards() -> Stewards:
    try:
        return _stewards()
    except NotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=f"Service not configured: {exc}") from exc


@lru_cache
def _library() -> Library:
    settings = get_settings()
    return Library.load(settings.chunks_path, settings.sources_path, _chunks(settings.chunks_path))


def get_library() -> Library:
    try:
        return _library()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=f"Regulations not loaded: {exc}") from exc


@lru_cache
def _rulebook() -> "Rulebook":
    """What other assistants get: the same rules and the same search as here."""
    from pitwall.mcp_server import Rulebook

    retriever = _answerer().retriever
    return Rulebook(
        _library(), lambda query, k: retriever.search(query, k=k), get_settings().web_app_url
    )


def _assistant_server() -> "MCPServer":
    from pitwall.mcp_server import make_server

    return make_server(lambda: _rulebook())


assistants = Assistants(
    _assistant_server, get_settings().trusts_origin, get_settings().connect_page
)


def _load_the_rest() -> None:
    """What the first question needs, but the first page doesn't."""
    from google import genai  # noqa: F401

    finish_loading()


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
        entries = len(_library())
        logger.info(
            "ready: %s, %d regulation entries, %d prepared answers",
            answerer.retriever.name,
            entries,
            get_cache().prepared,
        )
    except (NotConfiguredError, FileNotFoundError) as exc:
        logger.error("not ready: %s", exc)
    rest = asyncio.create_task(run_in_threadpool(_load_the_rest))
    async with assistants.run():
        yield
    await rest
    get_tracer().shutdown()  # flush buffered spans before the process exits


app = FastAPI(
    lifespan=lifespan,
    title="PitWall",
    version=__version__,
    description="Cited answers from all six sections of the FIA F1 Regulations: the rules in "
    "force, and those already approved for later seasons.",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def add_cors(target: FastAPI, settings: Settings) -> None:
    """Let the web app (another origin, e.g. Vercel) call the API from the browser. Browsers
    call the API directly rather than through the web app's server, so the rate limits see
    each visitor's own address."""
    if settings.cors_origin_list or settings.cors_origin_regex:
        target.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_origin_regex=settings.cors_origin_regex,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", *MCP_HEADERS],
            max_age=600,
        )


add_cors(app, get_settings())
app.router.routes.append(Route("/mcp", endpoint=assistants))


@app.get("/", include_in_schema=False)
def index() -> Response:
    """The simple built-in page, or a redirect to the web app when WEB_APP_URL is set."""
    if url := get_settings().web_app_url:
        return RedirectResponse(url, status_code=307)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", response_model=Health, responses={503: {"model": Health}})
def health():
    """Ready = index, models and Gemini key loaded. Render's health check uses this."""
    try:
        answerer = _answerer()
    except NotConfiguredError as exc:
        body = Health(status="unavailable", version=__version__, detail=str(exc))
        return JSONResponse(status_code=503, content=body.model_dump())
    return Health(
        status="ok",
        version=__version__,
        retrieval_setup=answerer.retriever.name,
        records_questions=get_tracer().enabled,
    )


# --- answering ------------------------------------------------------------------------


def _asked_before(answerer: Answerer, question: str) -> AskResponse | None:
    """The answer to a question that asks the same in other words. The words have to agree (see
    pitwall.rephrased), and then the search as well: it has to find, for this question too, every
    article that the answer cites."""
    if not (alike := get_cache().alike(question)):
        return None
    hits = answerer.passages(question, answerer.search(question))
    found = {entry_id(hit.chunk) for hit in hits}
    return next((a for a in alike if {c.entry_id for c in a.citations} <= found), None)


def _admit(answerer: Answerer, request: AskRequest, http: Request) -> AskResponse | None:
    """A cached answer, or None once the request is within limits (raises 429 otherwise).
    Follow-ups depend on the conversation, so only standalone questions use the cache."""
    if not request.history and not request.fresh:
        question = request.question.strip()
        if hit := get_cache().get(question) or _asked_before(answerer, question):
            return hit
    _within_limits(http)
    return None


def _within_limits(http: Request) -> None:
    """Questions and incidents count together: they share the free allowance."""
    client = http.client.host if http.client else "unknown"
    if (reason := get_limiter().check(client)) is not None:
        raise HTTPException(status_code=429, detail=LIMIT_MESSAGES[reason])


def _failure(exc: Exception) -> tuple[int, str]:
    """LLM/API failure -> status and a message that doesn't leak internals."""
    if is_quota_error(exc):
        logger.warning("gemini quota exhausted")
        return 503, QUOTA_MESSAGE
    logger.error("answer generation failed", exc_info=exc)
    return 502, "Answer generation failed"


def _answer(
    answerer: Answerer, question: str, history: Sequence[Turn], on_event=None
) -> AskResponse:
    response = answerer.ask(question, history, on_event=on_event)
    if secret := get_settings().share_secret:
        response.share = make_token(response, secret.get_secret_value())
    if not history:
        get_cache().put(response)
    return response


@app.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    http: Request,
    answerer: Annotated[Answerer, Depends(get_answerer)],
) -> AskResponse:
    """Answer one question. Pass earlier turns in `history` to ask a follow-up."""
    question = request.question.strip()
    if (cached := _admit(answerer, request, http)) is not None:
        return cached
    try:
        return _answer(answerer, question, request.history)
    except Exception as exc:
        status, detail = _failure(exc)
        raise HTTPException(status_code=status, detail=detail) from exc


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.post(
    "/ask/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def ask_stream(
    request: AskRequest,
    http: Request,
    answerer: Annotated[Answerer, Depends(get_answerer)],
) -> StreamingResponse:
    """Server-sent events as each stage starts, then the answer:

    - `stage` `{"stage": "condensing" | "retrieving" | "generating" | "searching_again" |
      "verifying"}`, where `searching_again` comes before a refusal, and then `generating` again
    - `rewritten` `{"question": ...}`: the follow-up as a standalone question
    - `sources` `{"passages": [...]}`: the articles retrieved, before the answer is written
    - `answer`: the same body as `POST /ask`; or `error` `{"status": ..., "detail": ...}`

    The answer text arrives whole, after its quotes are verified: streaming it token by token
    would show citations that might then be dropped. Limits give a 429 before the stream.
    """
    question = request.question.strip()
    cached = await run_in_threadpool(_admit, answerer, request, http)  # it may search
    return _stream(
        "answer",
        cached,
        lambda emit: _answer(answerer, question, request.history, on_event=emit),
    )


Emit = Callable[[str, dict], None]


def _stream(
    name: str, ready: BaseModel | None, work: Callable[[Emit], BaseModel]
) -> StreamingResponse:
    """`work`'s progress events as they come, then its result as an event called `name`, or
    `error`. Only the result if it is `ready`."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, dict] | None] = asyncio.Queue()

    def emit(event: str, data: dict) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, (event, data))

    def run() -> None:
        try:
            emit(name, work(emit).model_dump(mode="json"))
        except Exception as exc:
            status, detail = _failure(exc)
            emit("error", {"status": status, "detail": detail})
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    async def events() -> AsyncIterator[str]:
        if ready is not None:
            yield sse(name, ready.model_dump(mode="json"))
            return
        worker = loop.run_in_executor(None, run)
        while (item := await queue.get()) is not None:
            yield sse(*item)
        await worker

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get(
    "/shared/{token}",
    response_model=SharedAnswer,
    responses={404: {"description": "Not a link PitWall made"}},
)
def shared(
    token: Annotated[str, PathParam(max_length=MAX_TOKEN_CHARS)],
    response: Response,
    library: Annotated[Library, Depends(get_library)],
) -> SharedAnswer:
    """The answer carried by a share link (`share` in the answer). Nothing is looked up: the
    link holds the answer, and its signature proves PitWall wrote it."""
    secret = get_settings().share_secret
    answer = secret and read_token(token, secret.get_secret_value(), library.parts)
    if not answer:
        raise HTTPException(status_code=404, detail="This isn't a link PitWall made.")
    response.headers["Cache-Control"] = BROWSE_CACHE
    return answer


# --- was that legal? ------------------------------------------------------------------


def _judged_before(request: IncidentRequest, http: Request) -> Verdict | None:
    """A verdict on the same words, or None once the request is within limits."""
    if (known := get_verdict_cache().get(request.incident)) is not None:
        return known
    _within_limits(http)
    return None


def _judge(stewards: Stewards, incident: str, on_event: Emit | None = None) -> Verdict:
    verdict = stewards.judge(incident, on_event=on_event)
    if secret := get_settings().share_secret:
        verdict.share = verdict_share.make_token(verdict, secret.get_secret_value())
    if verdict.reason != UNCONFIRMED:  # another try may do better
        get_verdict_cache().put(verdict)
    return verdict


@app.post("/verdicts", response_model=Verdict)
def verdict(
    request: IncidentRequest,
    http: Request,
    stewards: Annotated[Stewards, Depends(get_stewards)],
) -> Verdict:
    """Was what someone describes legal? The outcome, the rules that decide it and the penalties
    they name, each quoted word for word."""
    if (known := _judged_before(request, http)) is not None:
        return known
    try:
        return _judge(stewards, request.incident)
    except Exception as exc:
        status, detail = _failure(exc)
        raise HTTPException(status_code=status, detail=detail) from exc


@app.post(
    "/verdicts/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def verdict_stream(
    request: IncidentRequest,
    http: Request,
    stewards: Annotated[Stewards, Depends(get_stewards)],
) -> StreamingResponse:
    """As `POST /ask/stream`, with `verdict` as the last event: the same body as
    `POST /verdicts`."""
    known = _judged_before(request, http)
    return _stream("verdict", known, lambda emit: _judge(stewards, request.incident, emit))


@app.get(
    "/verdicts/{token}",
    response_model=verdict_share.SharedVerdict,
    responses={404: {"description": "Not a link PitWall made"}},
)
def shared_verdict(
    token: Annotated[str, PathParam(max_length=MAX_TOKEN_CHARS)],
    response: Response,
    library: Annotated[Library, Depends(get_library)],
) -> verdict_share.SharedVerdict:
    """The verdict carried by a share link (`share` in the verdict)."""
    secret = get_settings().share_secret
    chunks = _chunks(get_settings().chunks_path)
    found = secret and verdict_share.read_token(
        token, secret.get_secret_value(), library.parts, chunks
    )
    if not found:
        raise HTTPException(status_code=404, detail="This isn't a link PitWall made.")
    response.headers["Cache-Control"] = BROWSE_CACHE
    return found


def _given(share: str, secret: str, library: Library) -> SharedAnswer | None:
    """The answer or verdict that a rating is about, if PitWall gave it."""
    if "." in share:
        return read_token(share, secret, library.parts) or _given_verdict(share, secret, library)
    prepared = named(get_settings().prepared_answers_path, share)
    return prepared and SharedAnswer(
        question=prepared.question,
        answer=prepared.answer,
        refused=prepared.refused,
        citations=prepared.citations,
        answered_on=prepared.prepared_on,
    )


def _given_verdict(share: str, secret: str, library: Library) -> SharedAnswer | None:
    chunks = _chunks(get_settings().chunks_path)
    found = verdict_share.read_token(share, secret, library.parts, chunks)
    return found and SharedAnswer(
        question=f"{feedback.INCIDENT}{found.verdict.incident}",
        answer=f"{found.verdict.outcome}: {found.verdict.reason}",
        refused=found.verdict.outcome == "not_covered",
        citations=found.verdict.rules,
        answered_on=found.judged_on,
        trace_id=found.verdict.trace_id,
    )


@app.post(
    "/feedback",
    status_code=204,
    responses={
        400: {"description": "Not an answer PitWall gave"},
        404: {"description": "Ratings aren't kept here: no tracing, or no SHARE_SECRET"},
        429: {"description": "Too many ratings"},
    },
)
def rate(
    rating: feedback.Rating, http: Request, library: Annotated[Library, Depends(get_library)]
) -> None:
    """Say whether an answer was right. It is kept with the answer's trace, without who said it;
    a second rating of the same answer replaces the first."""
    secret, tracer = get_settings().share_secret, get_tracer()
    if not (secret and tracer.enabled):
        raise HTTPException(status_code=404, detail="Ratings aren't kept here.")
    key = secret.get_secret_value()
    answer = _given(rating.share, key, library)
    if answer is None:
        raise HTTPException(status_code=400, detail="This isn't an answer PitWall gave.")
    client = http.client.host if http.client else "unknown"
    if get_rating_limiter().check(client) is not None:
        raise HTTPException(status_code=429, detail="That's a lot of ratings. Try again later.")
    if not feedback.keep(tracer, rating, answer, feedback.rating_id(key, client, rating.share)):
        raise HTTPException(status_code=502, detail="The rating couldn't be saved.")
    if not rating.right:
        get_cache().forget(answer.question)
        get_verdict_cache().forget(answer.question.removeprefix(feedback.INCIDENT))


# --- regulations browser --------------------------------------------------------------


def browsed_library(
    library: Annotated[Library, Depends(get_library)],
    edition: Annotated[
        str | None, Query(description="Only answer from these issues, e.g. 2026-09-21-2027-02-05")
    ] = None,
) -> Library:
    """The web app is deployed minutes before this API and keeps what it gets for an hour. It says
    which issues and season it was built for, so that it doesn't keep the text of the ones
    before."""
    if edition:
        books = [book for d in library.documents() for book in (d, *d.earlier, *d.later)]
        ours = edition_of((book.pdf_url for book in books if book.pdf_url), library.now)
        if ours and edition != ours:
            raise HTTPException(status_code=409, detail=f"This API has edition {ours}")
    return library


@app.get("/regulations", response_model=list[Document])
def regulations(
    response: Response, library: Annotated[Library, Depends(browsed_library)]
) -> list[Document]:
    """The indexed regulation documents."""
    response.headers["Cache-Control"] = BROWSE_CACHE
    return library.documents()


@app.get("/regulations/changes", response_model=list[ChangedEntry])
def changes(
    response: Response, library: Annotated[Library, Depends(browsed_library)]
) -> list[ChangedEntry]:
    """Every approved change for a later season, with its first edits. An article's own page has
    them all."""
    response.headers["Cache-Control"] = BROWSE_CACHE
    return library.changes()


@app.get("/regulations/changes/numbers", response_model=list[Headline])
def changed_numbers(
    response: Response, library: Annotated[Library, Depends(browsed_library)]
) -> list[Headline]:
    """Well-known numbers that change, with their value in every season: race distance, electric
    power, turbo pressure and so on."""
    response.headers["Cache-Control"] = BROWSE_CACHE
    return headlines(library)


def snippet(text: str, chars: int = 220) -> str:
    flat = " ".join(without_table_marks(text).split())
    return flat if len(flat) <= chars else flat[:chars].rsplit(" ", 1)[0] + " …"


@app.get("/regulations/search", response_model=list[SearchHit])
def search(
    q: Annotated[str, Query(min_length=2, max_length=200)],
    library: Annotated[Library, Depends(browsed_library)],
    answerer: Annotated[Answerer, Depends(get_answerer)],
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> list[SearchHit]:
    """Find articles: an exact article id ("B1.7.1") first, then the same hybrid retrieval the
    answers use. No LLM call, so it doesn't count against the question limits."""
    hits: list[SearchHit] = []
    seen: set[str] = set()
    for found in library.find_article(q):
        entry = library.entry(found.id)
        text = entry.text if entry else ""
        hits.append(SearchHit(entry=found, snippet=snippet(text), exact=True))
        seen.add(found.id)
    for hit in answerer.retriever.search(q, k=limit):
        eid = entry_id(hit.chunk)
        if eid in seen or (entry := library.entry(eid)) is None:
            continue
        seen.add(eid)
        summary = EntrySummary.model_validate(entry.model_dump())
        hits.append(SearchHit(entry=summary, snippet=snippet(hit.chunk.text)))
    return hits[:limit]


@app.get(
    "/regulations/{document}/contents",
    response_model=Contents,
    responses={404: {"description": "Unknown document or season"}},
)
def contents(
    document: str,
    response: Response,
    library: Annotated[Library, Depends(browsed_library)],
    season: Annotated[int | None, Query(description="A later season's rulebook")] = None,
) -> Contents:
    """Table of contents: chapters, sections and their entries, in reading order."""
    toc = library.contents(document, season)
    if toc is None:
        raise HTTPException(status_code=404, detail=f"No document {document!r} for that season")
    response.headers["Cache-Control"] = BROWSE_CACHE
    return toc


@app.get(
    "/regulations/entries/{entry:path}",
    response_model=Entry,
    responses={404: {"description": "Unknown entry"}},
)
def regulation_entry(
    entry: str, response: Response, library: Annotated[Library, Depends(browsed_library)]
) -> Entry:
    """One article (or definition, or appendix) in full, with its other versions (current rule,
    approved future change) and its neighbours. Ids look like `sporting:B1.7.1`."""
    found = library.entry(entry)
    if found is None:
        raise HTTPException(status_code=404, detail=f"No entry {entry!r}")
    response.headers["Cache-Control"] = BROWSE_CACHE
    return found
