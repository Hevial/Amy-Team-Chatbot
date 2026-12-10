"""
FastAPI entry point for the Amy Team Chatbot API.

Provides endpoints for health checking and RAG querying. The LlamaIndex
query engine is initialized once during the application lifespan to
minimize latency on incoming requests.

"""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import __version__
from app.config import settings
from app.engine import (
    AnswerStream,
    HybridRAGEngine,
    LLMBusyError,
    LLMRateLimitError,
    get_indexed_document_count,
)
from app.models import (
    HealthResponse,
    QueryRequest,
    QueryResponse,
    SourceNode,
    StreamDeltaEvent,
    StreamDoneEvent,
    StreamErrorEvent,
    StreamSourcesEvent,
    TTSRequest,
)
from app.tts import TextToSpeechService, TTSBusyError, TTSProviderError, TTSQuotaError

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)

logger = logging.getLogger(__name__)

# Global reference to the query engine
query_engine = None
tts_service = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler for FastAPI.

    Initializes the RAG query engine at startup and cleans up at shutdown.
    This ensures the vector store is loaded into memory only once.
    """
    global query_engine
    global tts_service

    logger.info("Initializing application lifespan...")

    try:
        query_engine = HybridRAGEngine()
        logger.info("Hybrid RAG Engine initialized successfully.")
    except Exception as e:  # noqa: BLE001
        logger.error("Failed to initialize query engine: %s", e)
        # We don't raise here to allow the API to start (e.g., for health checks)
        # but the /query endpoint will fail gracefully.

    if settings.enable_tts:
        try:
            tts_service = TextToSpeechService()
            logger.info("Text-to-speech initialized (model: %s).", settings.elevenlabs_model)
        except Exception as e:  # noqa: BLE001
            logger.error("Failed to initialize text-to-speech: %s", e)
    else:
        logger.info("Text-to-speech is disabled (ENABLE_TTS is not set).")

    yield

    logger.info("Application shutting down...")
    query_engine = None
    tts_service = None


# Initialize FastAPI app
app = FastAPI(
    title="Amy Team Chatbot API",
    description="RAG-powered Assistant Coach for Amnesia Esports.",
    version=__version__,
    lifespan=lifespan,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", include_in_schema=False)
async def root():
    """Redirect root to Swagger UI documentation."""
    from fastapi.responses import RedirectResponse

    return RedirectResponse(url="/docs")


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["System"],
    summary="Check API and Database Health",
)
async def health_check():
    """Verify that the API is running and the vector database is accessible."""
    doc_count = get_indexed_document_count()
    return HealthResponse(
        status="healthy" if doc_count > 0 else "degraded",
        version=__version__,
        documents_indexed=doc_count,
        environment=settings.log_level,
        llm_model=settings.llm_model,
        embedding_model=settings.embedding_model,
        google_search_enabled=settings.enable_google_search,
        tts_enabled=tts_service is not None,
    )


@app.post(
    "/tts",
    tags=["Voice"],
    summary="Read text aloud with ElevenLabs",
    response_class=Response,
    responses={200: {"content": {"audio/mpeg": {}}}},
)
async def text_to_speech(request: TTSRequest):
    """
    Convert text to speech using ElevenLabs and return the audio as MP3.

    Args:
        request: TTSRequest containing the text to be converted.

    Returns:
        Response: The audio file as an MP3.
    """
    if tts_service is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Text-to-speech is not available.",
        )

    try:
        audio = await tts_service.synthesize(request.text)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from e
    except TTSQuotaError as e:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="The voice quota has been reached. Please try again later.",
        ) from e
    except TTSBusyError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The voice service is busy. Please try again in a moment.",
            headers={"Retry-After": "5"},
        ) from e
    except TTSProviderError as e:
        logger.exception("Text-to-speech failed.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The voice service failed to generate the audio.",
        ) from e

    return Response(content=audio, media_type="audio/mpeg")


# What the user reads when the answer fails. Shared by /query and /query/stream.
BUSY_DETAIL = "Amy is very busy right now. Please try again in a moment."
RATE_LIMIT_DETAIL = "Amy has received too many questions. Please try again later."
FAILED_DETAIL = "An error occurred while generating the response."

# Longest document excerpt sent to the frontend.
SOURCE_EXCERPT_CHARS = 500


def _resolve_google_search(request: QueryRequest) -> bool:
    """The request's choice if it made one, otherwise the server default."""
    if request.enable_google_search is not None:
        return request.enable_google_search
    return settings.enable_google_search


def _require_engine() -> HybridRAGEngine:
    if query_engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Query engine is not initialized. Check server logs.",
        )
    return query_engine


def _answer_failed(error: Exception, question: str) -> HTTPException:
    """The HTTP error to send when the answer fails before any of it reached the user."""
    if isinstance(error, LLMBusyError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=BUSY_DETAIL,
            headers={"Retry-After": "10"},
        )
    if isinstance(error, LLMRateLimitError):
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=RATE_LIMIT_DETAIL
        )
    # Busy and rate limit are expected and the engine already logged them; anything else
    # is a bug, so it gets the full traceback.
    logger.error("Error processing query for question: '%s'", question, exc_info=error)
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=FAILED_DETAIL)


def _document_source(document: dict[str, Any]) -> SourceNode:
    text = document["text"]
    if len(text) > SOURCE_EXCERPT_CHARS:
        text = text[:SOURCE_EXCERPT_CHARS] + "..."
    return SourceNode(
        source_type="document",
        id=document.get("number"),
        text=text,
        file_name=document.get("file_name", "Unknown"),
        score=document.get("score"),
        metadata=document.get("metadata", {}),
    )


def _web_source(web: dict[str, Any]) -> SourceNode:
    # Web results from Google Search grounding only carry a title and a URL.
    return SourceNode(source_type="web", text=web["title"], url=web["url"], title=web["title"])


@app.post(
    "/query",
    response_model=QueryResponse,
    tags=["RAG"],
    summary="Query the Assistant Coach",
)
def query_assistant(request: QueryRequest):
    """
    Ask a question to the Amy Assistant Coach and get the whole answer at once.

    A plain `def`, not `async def`: the engine makes blocking calls to Gemini, so FastAPI
    runs this endpoint in a worker thread and the server keeps answering other requests.

    The engine retrieves relevant context from the team's documents and generates a
    precise answer with Google Gemini, citing the documents as [n]. To show the answer
    while it is being written, use /query/stream.
    """
    engine = _require_engine()
    start_time = time.perf_counter()

    try:
        logger.info("Executing hybrid query: '%s'", request.question)
        answer, documents, web_results = engine.query(
            question=request.question,
            enable_google_search=_resolve_google_search(request),
            top_k=request.top_k,
            history=request.history,
        )
    except Exception as e:
        raise _answer_failed(e, request.question) from e

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    logger.info("Query completed in %.2f ms.", elapsed_ms)

    return QueryResponse(
        answer=answer,
        sources=[_document_source(d) for d in documents] + [_web_source(w) for w in web_results],
        llm_model=settings.llm_model,
        query_time_ms=elapsed_ms,
    )


def _sse(event: str, data: BaseModel) -> str:
    """One Server-Sent Event. JSON never contains a raw newline, so one data line is enough."""
    return f"event: {event}\ndata: {data.model_dump_json()}\n\n"


async def _answer_events(answer: AnswerStream, start_time: float) -> AsyncIterator[str]:
    """The events of /query/stream: sources, then the answer piece by piece, then done.

    Reading the next piece blocks until Gemini sends it, so it runs in a worker thread.
    If the user leaves, the server stops sending and the `finally` stops reading from
    Gemini.
    """
    yield _sse("sources", StreamSourcesEvent(sources=[_document_source(d) for d in answer.sources]))

    pieces = iter(answer)
    first_text_ms = None
    try:
        while (text := await run_in_threadpool(next, pieces, None)) is not None:
            if first_text_ms is None:
                first_text_ms = (time.perf_counter() - start_time) * 1000
            yield _sse("delta", StreamDeltaEvent(text=text))
    except LLMBusyError:
        yield _sse("error", StreamErrorEvent(detail=BUSY_DETAIL))
        return
    except LLMRateLimitError:
        yield _sse("error", StreamErrorEvent(detail=RATE_LIMIT_DETAIL))
        return
    except Exception:
        logger.exception("The answer failed while streaming.")
        yield _sse("error", StreamErrorEvent(detail=FAILED_DETAIL))
        return
    finally:
        pieces.close()

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    if first_text_ms is None:
        logger.info("Answer streamed in %.2f ms (no text).", elapsed_ms)
    else:
        logger.info(
            "Answer streamed in %.2f ms (first text after %.2f ms).", elapsed_ms, first_text_ms
        )
    yield _sse(
        "done",
        StreamDoneEvent(
            cited_ids=[d["number"] for d in answer.cited_sources()],
            web_sources=[_web_source(w) for w in answer.web_sources],
            llm_model=settings.llm_model,
            query_time_ms=elapsed_ms,
        ),
    )


@app.post(
    "/query/stream",
    tags=["RAG"],
    summary="Query the Assistant Coach, streaming the answer",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "Server-Sent Events: sources, delta (many), then done or error.",
            "content": {"text/event-stream": {}},
        },
        429: {"description": "Gemini's rate limit or quota was reached."},
        503: {"description": "Gemini is busy, or the query engine is not ready."},
    },
)
def stream_query(request: QueryRequest):
    """
    Ask a question and receive the answer while it is being written.

    The response is a stream of Server-Sent Events, each with a JSON `data`:

    1. `sources`: the documents found for the question, numbered (`id`) as the answer
       cites them, `[1]`, `[2]`.
    2. `delta`, many times: the next piece of the answer text.
    3. `done`: the answer is complete; `cited_ids` lists the documents it cites.
       Or `error`, if the answer fails halfway: `detail` says why.

    Errors before the first piece of text (Gemini busy or rate-limited) are sent as
    normal HTTP errors, with the same status codes as /query.
    """
    engine = _require_engine()
    start_time = time.perf_counter()

    try:
        logger.info("Executing streamed hybrid query: '%s'", request.question)
        # Blocks until Gemini sends the first piece: fine, this endpoint runs in a thread.
        answer = engine.stream(
            question=request.question,
            enable_google_search=_resolve_google_search(request),
            top_k=request.top_k,
            history=request.history,
        )
    except Exception as e:
        raise _answer_failed(e, request.question) from e

    return StreamingResponse(
        _answer_events(answer, start_time),
        media_type="text/event-stream",
        # No caching, and no proxy buffering: each event must reach the browser right away.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# The React build lives in frontend/dist at the repository root. The container mirrors
# this layout (/app/backend/app and /app/frontend/dist), so the same path works in both.
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# Mount static files for the React frontend (must be at the bottom to avoid hijacking API routes)
if FRONTEND_DIST_DIR.is_dir():
    # Remove the root route if we are mounting static files on /
    app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/"]
    app.mount("/", StaticFiles(directory=FRONTEND_DIST_DIR, html=True), name="frontend")
else:
    logger.warning(
        "Frontend build not found at '%s': serving the API only. "
        "Run 'npm run build' in frontend/ to serve the UI.",
        FRONTEND_DIST_DIR,
    )
