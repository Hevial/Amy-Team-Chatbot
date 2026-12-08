"""
Centralized application configuration using Pydantic Settings.

All settings are loaded from environment variables or a `.env` file.
This module provides a single, validated, and typed configuration object
that is shared across the entire application.

Usage:
    from app.config import settings
    print(settings.llm_model)
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Attributes:
        google_api_key (str | None): API key for Google AI Studio (Gemini).
        elevenlabs_api_key (str | None): API key for ElevenLabs text-to-speech.
        elevenlabs_voice_id (str): ID of the ElevenLabs voice that reads the answers.
        elevenlabs_model (str): ElevenLabs text-to-speech model identifier.
        tts_max_chars (int): Maximum number of characters accepted by one
            text-to-speech request, to cap the credits a single request can spend.
        enable_tts (bool): Toggle to enable or disable text-to-speech. Off by default,
            so the app runs without an ElevenLabs key.
        tts_max_concurrency (int): Maximum number of ElevenLabs calls at once. Match the
            plan's limit (2 on the free plan); extra requests wait for a free slot.
        llm_model (str): Primary LLM identifier, loaded from LLM_MODEL.
        llm_timeout_seconds (int): How long to wait for Gemini to generate the answer
            before giving up and telling the user to try again.
        embedding_model (str): Primary embedding model identifier, loaded from EMBEDDING_MODEL.
        enable_google_search (bool): Toggle to enable or disable native Google Search grounding.
        google_cloud_project (str | None): Google Cloud Project ID for deployment.
        google_cloud_location (str): Google Cloud region (default: europe-west1).
        data_dir (str): Path to the directory containing source documents.
        chroma_db_dir (str): Path for ChromaDB persistent storage on disk.
        collection_name (str): Name of the ChromaDB collection to use.
        host (str): Host address for the FastAPI server.
        port (int): Port number for the FastAPI server.
        log_level (str): Logging verbosity level.
        similarity_top_k (int): Number of top similar chunks to retrieve per query.
        chunk_size (int): Maximum number of tokens per document chunk.
        chunk_overlap (int): Number of overlapping tokens between consecutive chunks.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ---- Integrations ----
    # API Keys are automatically loaded from the .env file
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    # groq_api_key is removed

    # ---- ElevenLabs Settings ----
    elevenlabs_api_key: str | None = Field(default=None, alias="ELEVENLABS_API_KEY")
    elevenlabs_voice_id: str = Field(default="cgSgspJ2msm6clMCkdW9", alias="ELEVENLABS_VOICE_ID")
    elevenlabs_model: str = Field(default="eleven_v4_turbo", alias="ELEVENLABS_MODEL")
    tts_max_chars: int = Field(default=3000, alias="TTS_MAX_CHARS")
    enable_tts: bool = Field(default=False, alias="ENABLE_TTS")
    tts_max_concurrency: int = Field(ge=1, default=2, alias="TTS_MAX_CONCURRENCY")

    # ---- Models & Capabilities ----
    llm_model: str = Field(default="gemini-3.5-flash-lite", alias="LLM_MODEL")
    llm_timeout_seconds: int = Field(ge=1, default=60, alias="LLM_TIMEOUT_SECONDS")
    embedding_model: str = Field(default="gemini-embedding-2", alias="EMBEDDING_MODEL")
    enable_google_search: bool = Field(default=False, alias="ENABLE_GOOGLE_SEARCH")

    # ---- Google Cloud Platform Settings ----
    google_cloud_project: str | None = Field(default=None, alias="GOOGLE_CLOUD_PROJECT")
    google_cloud_location: str = Field(default="europe-west1", alias="GOOGLE_CLOUD_LOCATION")

    # --- Data & Storage Paths ---
    data_dir: str = "./data/samples"
    chroma_db_dir: str = "./chroma_db"
    collection_name: str = "amnesia_docs"

    # --- Server ---
    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "info"

    # --- RAG Engine ---
    similarity_top_k: int = 5
    chunk_size: int = 1024
    chunk_overlap: int = 128


# Singleton instance — import this across the application.
settings = Settings()
