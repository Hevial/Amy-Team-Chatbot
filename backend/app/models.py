"""
Pydantic models for API request and response schemas.

These models define the contracts for the FastAPI endpoints and provide
automatic validation and documentation in the Swagger UI.
"""

from typing import Any

from pydantic import BaseModel, Field


class TTSRequest(BaseModel):
    """Payload for the text-to-speech endpoint."""

    text: str = Field(
        ...,
        description=(
            "The text to read aloud, usually an answer from /query. Markdown and [n] "
            "citations are stripped before synthesis, and the cleaned text must fit the "
            "server's TTS_MAX_CHARS limit."
        ),
        examples=["**Group stage:** Bo3. **Playoffs:** Bo5, with a Bo5 grand final."],
        min_length=1,
        max_length=20_000,
    )


class Exchange(BaseModel):
    """One earlier question of the conversation, with the answer it got."""

    question: str = Field(..., description="What the user asked.")
    answer: str = Field(..., description="What Amy answered; its [n] citations are ignored.")


class QueryRequest(BaseModel):
    """Payload for the RAG query endpoint."""

    question: str = Field(
        ...,
        description="The question to ask the Assistant Coach.",
        examples=["What is the disconnection rule for Valorant tournaments?"],
    )
    top_k: int | None = Field(
        default=None,
        description="Override the default number of similar chunks to retrieve.",
        ge=1,
        le=20,
    )
    enable_google_search: bool | None = Field(
        default=None,
        description="Whether to use Google Search Grounding for live web info. If omitted, the server default from ENABLE_GOOGLE_SEARCH is used.",
    )
    history: list[Exchange] = Field(
        default_factory=list,
        description=(
            "The conversation so far, oldest first, so follow-up questions make sense. "
            "Only the latest exchanges are used, and very long texts are cut."
        ),
        examples=[
            [
                {
                    "question": "How long is a tactical pause?",
                    "answer": "A tactical pause lasts at most 60 seconds [1].",
                }
            ]
        ],
    )


class SourceNode(BaseModel):
    """Represents a retrieved document chunk or web search result used to generate the answer."""

    source_type: str = Field(..., description="Type of source: 'document' or 'web'.")
    id: int | None = Field(
        default=None,
        description="The number the answer uses to cite this document, as [n] (documents only).",
    )
    text: str = Field(..., description="The text content or snippet of the retrieved chunk.")
    file_name: str | None = Field(default=None, description="The source file name (if document).")
    url: str | None = Field(default=None, description="The source URL (if web search).")
    title: str | None = Field(default=None, description="Title of the web page or document.")
    score: float | None = Field(default=None, description="Similarity score of the chunk.")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional chunk metadata.")


class QueryResponse(BaseModel):
    """Response payload containing the LLM answer and source citations."""

    answer: str = Field(
        ..., description="The generated answer, citing documents as [n] (see SourceNode.id)."
    )
    sources: list[SourceNode] = Field(
        default_factory=list,
        description="The documents the answer cites, then the web results used (if any).",
    )
    llm_model: str | None = Field(default=None, description="The LLM model used for generation.")
    query_time_ms: float = Field(
        ..., description="Time taken to process the query in milliseconds."
    )


# ---- /query/stream events ----
# Each one is sent as a Server-Sent Event: "event: <name>" and "data: <the model as JSON>".


class StreamSourcesEvent(BaseModel):
    """First event ("sources"): the numbered documents the answer can cite."""

    sources: list[SourceNode]


class StreamDeltaEvent(BaseModel):
    """A piece of the answer ("delta"): append it to the text received so far."""

    text: str


class StreamDoneEvent(BaseModel):
    """Last event ("done"): the answer is complete."""

    cited_ids: list[int] = Field(
        ..., description="The ids of the documents the answer cites, from the sources event."
    )
    web_sources: list[SourceNode] = Field(
        default_factory=list, description="The web results used (if any)."
    )
    llm_model: str | None = Field(default=None, description="The LLM model used for generation.")
    query_time_ms: float = Field(
        ..., description="Time taken to produce the whole answer, in milliseconds."
    )


class StreamErrorEvent(BaseModel):
    """Last event ("error") when the answer fails halfway: the text so far is incomplete."""

    detail: str


class HealthResponse(BaseModel):
    """Response payload for the health check endpoint."""

    status: str = Field(..., description="Current status of the API.")
    version: str = Field(..., description="API version.")
    documents_indexed: int = Field(
        ..., description="Number of document chunks currently in the vector store."
    )
    environment: str = Field(..., description="Current deployment environment.")
    llm_model: str = Field(..., description="Configured LLM model.")
    embedding_model: str = Field(..., description="Configured embedding model.")
    google_search_enabled: bool = Field(
        ..., description="Whether Google Search Grounding is enabled globally."
    )
    tts_enabled: bool = Field(
        ...,
        description="Whether text-to-speech is available (ENABLE_TTS is set and an ElevenLabs key is configured).",
    )
