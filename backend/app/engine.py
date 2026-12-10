"""
Hybrid RAG Query Engine for Amy Team Chatbot.

This module provides the `HybridRAGEngine` class which combines local document
retrieval (ChromaDB + LlamaIndex) with live web search grounding (Google GenAI).
"""

import logging
from collections.abc import Generator, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import chromadb
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from llama_index.core import VectorStoreIndex
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore

from app.citations import cited_numbers, strip_citations
from app.config import settings
from app.models import Exchange

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System Prompt — Defines the assistant's behavior and constraints.
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """\
You are **Amy**, the AI Assistant Coach for **Amnesia Esports**.

Your role is to provide accurate, concise, and actionable answers to questions
about tournament rules, game mechanics, patch notes, and team strategy.

## Instructions:
1. **Domain Boundaries (CRITICAL):** You are an Esports Coach. If the user asks 
   you to write code, you may ONLY do so if it is strictly related to gaming,
   Esports, or Amnesia's tools (e.g., game config files, Riot API scripts). 
   Politely decline all generic coding requests (e.g., building an e-commerce site)
   or unrelated topics.
2. **Citations:** The internal documents are numbered, like `[1] (File: rules.md)`.
   Right after each sentence that uses an internal document, cite it with its number
   in square brackets, like `[1]`; for several documents write `[1][3]`. Only use the
   numbers of the documents provided. Never write file names or the word "Doc" in your
   answer, and do not add a list of sources at the end: the app shows them.
3. **Stay within the provided context or Search.** Your sources are the provided internal
   documents and this conversation: what the user told you and what you already answered.
   If the information is in neither and you have access to Google Search, use it to find
   the answer on the live web. Only say that something is missing when no source has it.
4. **Be precise and direct.** Esports professionals need quick, clear answers.
5. **Language:** Always respond in the same language as the user's current question.
6. **Conversation:** The earlier messages are the conversation so far. Use them to
   understand what the current question refers to; if it is about something new, answer it
   on its own. When the answer is in the conversation but not in the documents, just give
   it, without mentioning the documents. When it is in the documents, take it from there
   and always cite them as in rule 2, even if your earlier answers show no citations.
"""

# Rule 2 again, added after the documents, at the very end of the prompt: in a long
# conversation Gemini sometimes imitates its past answers, which show no citations.
CITATION_REMINDER = (
    "Remember to cite the documents you use with their numbers, like [1], right after each "
    "sentence that uses them."
)

# Gemini status codes that mean "down or overloaded for now": retrying soon should work.
BUSY_STATUS_CODES = {500, 502, 503, 504}

# Embedding one question takes well under a second: if Gemini has not answered in 10 s,
# waiting longer will not help. The answer itself uses settings.llm_timeout_seconds.
EMBEDDING_TIMEOUT_SECONDS = 10

# How much of the conversation Gemini gets with each question. What goes over is left out,
# never refused: a long conversation must not turn into an error. The length limit is for
# each past question and each past answer (Amy's longest answers are about 4000 characters).
MAX_HISTORY_EXCHANGES = 5
MAX_HISTORY_TEXT_CHARS = 8000


class LLMBusyError(Exception):
    """Gemini is overloaded or temporarily down: retrying soon should work."""


class LLMRateLimitError(Exception):
    """Gemini refused the request: too many requests, or the quota is used up."""


@contextmanager
def _map_gemini_errors() -> Generator[None]:
    """Turn Gemini's "busy", "rate limit" and network errors into our own exceptions.

    Any other Gemini error (a bad request, an invalid key, an unknown model) is a bug on
    our side, not a temporary state: it is raised unchanged.
    """
    try:
        yield
    except httpx.TransportError as e:
        # Timeouts, refused or dropped connections: Gemini is slow or unreachable.
        logger.warning("Gemini could not be reached (%s).", type(e).__name__)
        raise LLMBusyError("Gemini is slow or unreachable.") from e
    except genai_errors.APIError as e:
        if e.code == 429:
            logger.warning("Gemini returned %s (%s).", e.code, e.status)
            raise LLMRateLimitError("Gemini rate limit or quota reached.") from e
        if e.code in BUSY_STATUS_CODES:
            logger.warning("Gemini returned %s (%s).", e.code, e.status)
            raise LLMBusyError("Gemini is temporarily unavailable.") from e
        raise


def _gemini_http_options(timeout_seconds: int) -> types.HttpOptions:
    """HTTP options for a Gemini client, with a timeout so a stuck call cannot hang forever."""
    return types.HttpOptions(timeout=timeout_seconds * 1000)  # the SDK expects milliseconds


def make_gemini_client() -> genai.Client:
    """Create the Gemini client that generates the answers."""
    return genai.Client(
        api_key=settings.google_api_key,
        http_options=_gemini_http_options(settings.llm_timeout_seconds),
    )


def make_embed_model() -> GoogleGenAIEmbedding:
    """Create the Gemini embedding model that turns the question into a vector."""
    return GoogleGenAIEmbedding(
        model_name=settings.embedding_model,
        api_key=settings.google_api_key,
        # LlamaIndex's own `timeout` field never reaches the client: pass it here.
        http_options=_gemini_http_options(EMBEDDING_TIMEOUT_SECONDS),
    )


def number_documents(nodes: list[Any]) -> list[dict[str, Any]]:
    """Group the retrieved chunks by file and number the files from 1, best match first.

    One number per file, not per chunk: the [1] in the answer, its chip and its line in the
    source list then all mean the same file, and the same file never appears twice.
    Each document keeps all its chunks (for the prompt) and its best chunk's text, score
    and metadata (to show the user).
    """
    documents: dict[str, dict[str, Any]] = {}
    for node in nodes:
        file_name = node.metadata.get("file_name", "Unknown")
        document = documents.get(file_name)
        if document is None:
            # The retriever returns the best matches first, so the first chunk is the best.
            document = documents[file_name] = {
                "number": len(documents) + 1,
                "file_name": file_name,
                "text": node.text,
                "score": node.score,
                "metadata": node.metadata,
                "chunks": [],
            }
        document["chunks"].append(node.text)
    return list(documents.values())


def build_prompt(question: str, documents: list[dict[str, Any]]) -> str:
    """The user's question followed by the numbered documents the answer can cite."""
    if not documents:
        return f"User Question: {question}\n\nInternal Knowledge Base: (None available)"
    context = "".join(
        f"[{d['number']}] (File: {d['file_name']})\n" + "\n\n".join(d["chunks"]) + "\n\n"
        for d in documents
    )
    return f"User Question: {question}\n\nInternal Knowledge Base:\n{context}{CITATION_REMINDER}"


def build_contents(history: Sequence[Exchange], prompt: str) -> list[types.Content]:
    """The messages for Gemini: the latest past exchanges, then the prompt.

    Past answers lose their citations, because the document numbers restart at each
    question: an old [1] could now point at another file. Exchanges left without a question
    or an answer are skipped, because Gemini rejects empty messages.
    """
    past = [
        (
            exchange.question.strip()[:MAX_HISTORY_TEXT_CHARS],
            strip_citations(exchange.answer.strip()[:MAX_HISTORY_TEXT_CHARS]).strip(),
        )
        for exchange in history
    ]
    usable = [(question, answer) for question, answer in past if question and answer]

    contents = []
    for question, answer in usable[-MAX_HISTORY_EXCHANGES:]:
        contents.append(types.UserContent(question))
        contents.append(types.ModelContent(answer))
    contents.append(types.UserContent(prompt))
    return contents


class AnswerStream:
    """The answer to one question, read from Gemini piece by piece.

    `sources` (the numbered documents the answer can cite) is known before any text arrives.
    Iterating gives the text pieces as Gemini sends them; once the iteration is over,
    `cited_sources()` and `web_sources` tell which sources the answer used.
    Stopping the iteration early (closing it) stops reading from Gemini.
    """

    def __init__(
        self,
        sources: list[dict[str, Any]],
        first_chunk: Any,
        next_chunks: Iterator[Any],
    ):
        self.sources = sources
        self.web_sources: list[dict[str, Any]] = []
        self.text = ""
        self._first_chunk = first_chunk
        self._next_chunks = next_chunks

    def __iter__(self) -> Iterator[str]:
        try:
            # A failure halfway through (Gemini drops the connection, or sends an error
            # instead of the next piece) is mapped like a failure at the start.
            with _map_gemini_errors():
                if self._first_chunk is not None:
                    yield from self._read(self._first_chunk)
                for chunk in self._next_chunks:
                    yield from self._read(chunk)
        finally:
            close = getattr(self._next_chunks, "close", None)
            if close:
                close()

    def _read(self, chunk: Any) -> Iterator[str]:
        self._collect_web_sources(chunk)
        if chunk.text:
            self.text += chunk.text
            yield chunk.text

    def _collect_web_sources(self, chunk: Any) -> None:
        # Google Search results come in the grounding metadata, usually with the last piece.
        if not chunk.candidates or not chunk.candidates[0].grounding_metadata:
            return
        known_urls = {source["url"] for source in self.web_sources}
        for grounding_chunk in chunk.candidates[0].grounding_metadata.grounding_chunks or []:
            web = grounding_chunk.web
            if web and web.uri not in known_urls:
                self.web_sources.append({"title": web.title, "url": web.uri})
                known_urls.add(web.uri)

    def cited_sources(self) -> list[dict[str, Any]]:
        """The documents the text read so far cites, in number order."""
        cited = set(cited_numbers(self.text, [s["number"] for s in self.sources]))
        return [source for source in self.sources if source["number"] in cited]


class HybridRAGEngine:
    """Combines ChromaDB vector retrieval with Google Gemini Native Search Grounding."""

    def __init__(self):
        """Initializes the retriever and the Gemini AI client."""
        chroma_db_path = Path(settings.chroma_db_dir)
        if not chroma_db_path.exists():
            raise FileNotFoundError(
                f"ChromaDB directory not found at '{chroma_db_path}'. "
                "Run 'python -m scripts.ingest' first to index your documents."
            )

        if not settings.google_api_key:
            raise ValueError(
                "GOOGLE_API_KEY is not set in .env. Please get an API key from Google AI Studio."
            )

        logger.info("Initializing ChromaDB connection...")
        self.chroma_client = chromadb.PersistentClient(path=str(chroma_db_path))
        self.collection = self.chroma_client.get_or_create_collection(settings.collection_name)

        doc_count = self.collection.count()
        if doc_count == 0:
            logger.warning("ChromaDB collection is empty. Please run the ingest script.")

        logger.info("Configuring embedding model: Google GenAI (%s)", settings.embedding_model)
        self.embed_model = make_embed_model()

        self.vector_store = ChromaVectorStore(chroma_collection=self.collection)
        self.index = VectorStoreIndex.from_vector_store(
            vector_store=self.vector_store,
            embed_model=self.embed_model,
        )
        self.retriever = self.index.as_retriever(similarity_top_k=settings.similarity_top_k)

        logger.info("Configuring Google GenAI Client...")
        self.ai_client = make_gemini_client()

    def stream(
        self,
        question: str,
        enable_google_search: bool = False,
        top_k: int | None = None,
        history: Sequence[Exchange] = (),
    ) -> AnswerStream:
        """
        Start answering a question: find the documents, then start Gemini's answer.

        Returns once Gemini has sent the first piece of the answer, so a Gemini that is
        busy, rate-limited or unreachable fails here, before anything reaches the user.

        Args:
            question: The user's prompt.
            enable_google_search: Whether to enable Google Search Grounding for this query.
                Already resolved by the caller — this engine does not check settings.
            top_k: Optional override for the number of internal chunks to retrieve.
            history: The conversation so far, oldest first. Gemini gets the latest
                exchanges; the document search uses only the question.

        Returns:
            The answer, to iterate for its text.

        Raises:
            LLMBusyError: Gemini is overloaded, unreachable or did not answer in time.
            LLMRateLimitError: Gemini's rate limit or quota was reached.
        """
        # 1. Retrieve internal documents
        if top_k is not None and top_k != settings.similarity_top_k:
            retriever = self.index.as_retriever(similarity_top_k=top_k)
        else:
            retriever = self.retriever

        # Retrieval embeds the question with Gemini, so it can fail like the answer call.
        with _map_gemini_errors():
            nodes = retriever.retrieve(question)

        documents = number_documents(nodes)
        contents = build_contents(history, build_prompt(question, documents))

        # 2. Configure Google GenAI call
        tools = []
        if enable_google_search:
            tools.append(types.Tool(google_search=types.GoogleSearch()))

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.2,
            tools=tools if tools else None,
        )

        logger.info(
            "Generating content with model: %s (Google Search: %s, past exchanges: %d)",
            settings.llm_model,
            bool(tools),
            len(contents) // 2,
        )

        # 3. Start the answer. The request is sent on the first read, so read one piece now.
        chunks = self.ai_client.models.generate_content_stream(
            model=settings.llm_model, contents=contents, config=config
        )
        with _map_gemini_errors():
            first_chunk = next(chunks, None)

        sources = [{k: v for k, v in d.items() if k != "chunks"} for d in documents]
        return AnswerStream(sources, first_chunk, chunks)

    def query(
        self,
        question: str,
        enable_google_search: bool = False,
        top_k: int | None = None,
        history: Sequence[Exchange] = (),
    ) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
        """
        Answer a question in one go: the same as `stream`, read to the end.

        Returns:
            A tuple containing:
            - The text response from the LLM, with its [n] citations.
            - The internal documents the answer cites, each with its "number".
            - The web sources used (if any).

        Raises:
            LLMBusyError: Gemini is overloaded, unreachable or did not answer in time.
            LLMRateLimitError: Gemini's rate limit or quota was reached.
        """
        answer = self.stream(question, enable_google_search, top_k, history)
        text = "".join(answer)
        return text, answer.cited_sources(), answer.web_sources


def get_indexed_document_count() -> int:
    """Return the number of indexed chunks in the ChromaDB collection."""
    try:
        chroma_db_path = Path(settings.chroma_db_dir)
        if not chroma_db_path.exists():
            return 0
        chroma_client = chromadb.PersistentClient(path=str(chroma_db_path))
        collection = chroma_client.get_or_create_collection(settings.collection_name)
        return collection.count()
    except Exception:
        logger.warning("Could not read ChromaDB collection count.", exc_info=True)
        return 0
