"""
FastAPI entry point for the Amy Team Chatbot API.

Provides endpoints for health checking and RAG querying. The LlamaIndex
query engine is initialized once during the application lifespan to
minimize latency on incoming requests.

"""

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import settings
from app.engine import (
    HybridRAGEngine,
    LLMBusyError,
    LLMRateLimitError,
    get_indexed_document_count,
)
from app.models import HealthResponse, QueryRequest, QueryResponse, SourceNode, TTSRequest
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


@app.post(
    "/query",
    response_model=QueryResponse,
    tags=["RAG"],
    summary="Query the Assistant Coach",
)
def query_assistant(request: QueryRequest):
    """
    Ask a question to the Amy Assistant Coach.

    A plain `def`, not `async def`: the engine makes blocking calls to Gemini, so FastAPI
    runs this endpoint in a worker thread and the server keeps answering other requests.

    The engine retrieves relevant context from the team's documents and
    generates a precise, cited answer using Google Gemini.
    """

    if query_engine is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Query engine is not initialized. Check server logs.",
        )

    start_time = time.perf_counter()

    try:
        # Resolve Google Search: explicit request value takes priority, otherwise use server default
        resolved_google_search = (
            request.enable_google_search
            if request.enable_google_search is not None
            else settings.enable_google_search
        )

        # Execute the Hybrid RAG query
        logger.info("Executing hybrid query: '%s'", request.question)
        answer, internal_nodes, web_nodes = query_engine.query(
            question=request.question,
            enable_google_search=resolved_google_search,
            top_k=request.top_k,
        )

        # Parse the source nodes used for the answer
        sources = []

        # Internal Document Citations
        for node in internal_nodes:
            text_content = node["text"]
            text_snippet = text_content[:500] + "..." if len(text_content) > 500 else text_content
            sources.append(
                SourceNode(
                    source_type="document",
                    text=text_snippet,
                    file_name=node.get("file_name", "Unknown"),
                    score=node.get("score"),
                    metadata=node.get("metadata", {}),
                )
            )

        # Web Search Citations
        for node in web_nodes:
            sources.append(
                SourceNode(
                    source_type="web",
                    text=node[
                        "title"
                    ],  # Web chunks typically only contain URI/Title in Grounding metadata
                    url=node["url"],
                    title=node["title"],
                )
            )

        elapsed_ms = (time.perf_counter() - start_time) * 1000
        logger.info("Query completed in %.2f ms.", elapsed_ms)

        return QueryResponse(
            answer=answer,
            sources=sources,
            llm_model=settings.llm_model,
            query_time_ms=elapsed_ms,
        )

    except LLMBusyError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Amy is very busy right now. Please try again in a moment.",
            headers={"Retry-After": "10"},
        ) from e
    except LLMRateLimitError as e:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Amy has received too many questions. Please try again later.",
        ) from e
    except Exception as e:
        logger.exception("Error processing query for question: '%s'", request.question)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while generating the response.",
        ) from e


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
