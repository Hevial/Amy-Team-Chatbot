"""
Text-to-speech with ElevenLabs.

Turns an answer into MP3 audio. This module knows nothing about HTTP: it raises its
own exceptions, and the API layer (app/main.py) maps them to status codes.
"""

import hashlib
import logging
import re
from collections import OrderedDict

from elevenlabs.client import AsyncElevenLabs
from elevenlabs.core.api_error import ApiError

from app.config import settings

logger = logging.getLogger(__name__)

# MP3 at 44.1 kHz / 128 kbps: available on every ElevenLabs plan and playable in every browser.
OUTPUT_FORMAT = "mp3_44100_128"
# MP3 at 128 kbps is about 1 KB per character: a typical answer is under 1 MB,
# the longest allowed (TTS_MAX_CHARS) about 3 MB. 20 entries stay within ~60 MB.
CACHE_SIZE = 20


class TTSUnavailableError(Exception):
    """Text-to-speech is disabled or not configured."""


class TTSQuotaError(Exception):
    """The ElevenLabs credit quota or rate limit was reached."""


class TTSProviderError(Exception):
    """ElevenLabs failed to generate the audio."""


def clean_text_for_speech(text: str) -> str:
    """Strip Markdown so the voice reads the words, not the symbols.

    The order matters: whole blocks first, then the markers at the start of a line,
    then inline markup. Line breaks are kept, because the voice reads them as pauses.
    """
    # Blocks
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)  # drop code blocks entirely
    text = re.sub(r"```.*", "", text, flags=re.DOTALL)  # unclosed block: drop to the end
    text = re.sub(r"^\s*([-*_]\s*){3,}$", "", text, flags=re.MULTILINE)  # --- or *** rules
    text = re.sub(r"^\s*\|?[\s:|-]*-[\s:|-]*$", "", text, flags=re.MULTILINE)  # table separators
    # Markers at the start of a line
    text = re.sub(r"^\s*>\s*", "", text, flags=re.MULTILINE)  # > blockquotes
    text = re.sub(r"^\s*#+\s*", "", text, flags=re.MULTILINE)  # headings
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)  # list markers
    # Inline markup
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # ![alt](url) → alt (before links)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # [text](url) → text
    text = re.sub(r"https?://\S+", "", text)  # bare URLs (after links), else spelled out
    text = re.sub(r"</?[a-zA-Z][^>]*>", " ", text)  # <br> and other HTML tags, as a space
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # **bold** → bold
    # Emphasis must touch its markers: *word* is italic, the * in 2 * 3 is not.
    text = re.sub(r"\*(?=\S)(.+?)(?<=\S)\*", r"\1", text)  # *italic* → italic
    # No letter just outside the markers, so snake_case names are left alone.
    text = re.sub(r"(?<!\w)__(.+?)__(?!\w)", r"\1", text)  # __bold__ → bold
    text = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"\1", text)  # _italic_ → italic
    text = re.sub(r"~~(.+?)~~", r"\1", text)  # ~~strikethrough~~ → text
    text = re.sub(r"`([^`]+)`", r"\1", text)  # `code` → code
    text = text.replace("|", " ")  # table cell borders
    # One line per sentence or item, with single spaces and no empty lines.
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


class TextToSpeechService:
    """Generates speech with ElevenLabs and caches recent results."""

    def __init__(self) -> None:
        if not settings.enable_tts or not settings.elevenlabs_api_key:
            raise TTSUnavailableError("Text-to-speech is disabled or the API key is missing.")
        self.client = AsyncElevenLabs(api_key=settings.elevenlabs_api_key, timeout=30)
        self._cache: OrderedDict[str, bytes] = OrderedDict()

    async def synthesize(self, text: str) -> bytes:
        """Return the MP3 audio for the given text."""

        # clean the text and build the cache key
        cleaned_text = clean_text_for_speech(text)
        if len(cleaned_text) > settings.tts_max_chars:
            raise ValueError(f"Text exceeds maximum length of {settings.tts_max_chars} characters.")

        if len(cleaned_text) == 0:
            raise ValueError("Text is empty after cleaning.")

        key = hashlib.sha256(
            f"{settings.elevenlabs_voice_id}:{settings.elevenlabs_model}:{cleaned_text}".encode()
        ).hexdigest()

        # return the cached audio if present
        if key in self._cache:
            logger.debug("Returning cached audio for key: %s", key)
            self._cache.move_to_end(key)  # mark as recently used
            return self._cache[key]

        # call ElevenLabs, map its errors, store the result in the cache
        try:
            chunks = []
            async for chunk in self.client.text_to_speech.convert(
                voice_id=settings.elevenlabs_voice_id,
                text=cleaned_text,
                model_id=settings.elevenlabs_model,
                output_format=OUTPUT_FORMAT,
            ):
                chunks.append(chunk)
        except ApiError as e:
            if e.status_code == 429 or "quota_exceeded" in str(e.body):
                raise TTSQuotaError("ElevenLabs quota or rate limit reached.") from e
            if e.status_code == 402:
                raise TTSProviderError(
                    "The configured voice requires a paid ElevenLabs plan."
                ) from e
            raise TTSProviderError(f"ElevenLabs returned status {e.status_code}.") from e
        except Exception as e:
            raise TTSProviderError("Could not reach ElevenLabs.") from e

        audio_bytes = b"".join(chunks)

        if len(audio_bytes) == 0:
            raise TTSProviderError("ElevenLabs returned empty audio.")

        logger.info("Generated speech for %d characters.", len(cleaned_text))
        self._cache[key] = audio_bytes

        # Keep the cache size within the limit
        if len(self._cache) > CACHE_SIZE:
            # Remove the oldest item
            self._cache.popitem(last=False)

        logger.debug("Cached audio for key: %s", key)

        return audio_bytes
