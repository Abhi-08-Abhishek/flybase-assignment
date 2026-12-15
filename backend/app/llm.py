"""The only place that talks to Gemini: one client, one rate limit, one retry policy."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from functools import lru_cache
from typing import Any, Callable

import numpy as np
from google import genai
from google.genai import errors, types

from .config import settings

logger = logging.getLogger(__name__)
PAUSE_SEC = 60
EMBED_BATCH_SIZE = 100
_paused_until = 0.0
_pause_reason: Exception | None = None
_spent: list = ["", 0]  # UTC day, calls made that day
_spent_lock = threading.Lock()


class RateLimited(Exception):
    """No free request slot soon enough, or the daily limit is used up."""


class RateLimiter:
    """At most `rpm` requests in any 60 seconds; 0 means unlimited."""

    def __init__(self, rpm: int, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.rpm = rpm
        self._clock = clock
        self._sleep = sleep
        self._sent: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self, slots: int = 1, max_wait: float | None = None) -> bool:
        if self.rpm <= 0:
            return True
        slots = min(slots, self.rpm)
        while True:
            with self._lock:
                now = self._clock()
                while self._sent and now - self._sent[0] >= 60:
                    self._sent.popleft()
                missing = len(self._sent) + slots - self.rpm
                if missing <= 0:
                    self._sent.extend([now] * slots)
                    return True
                wait = 60 - (now - self._sent[missing - 1])
            if max_wait is not None and wait > max_wait:
                return False
            self._sleep(wait + 0.05)


# Stay slightly below the quota because SDK retries also count as requests.
limiter = RateLimiter(max(1, settings.gemini_rpm - 2) if settings.gemini_rpm > 0 else 0)


@lru_cache(maxsize=2)
def _client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(
        timeout=30000, retry_options=types.HttpRetryOptions(attempts=5, initial_delay=5, max_delay=60),
    ))


def get_client() -> genai.Client | None:
    key = settings.gemini_api_key.strip()
    return _client(key) if key else None


def ensure_available(calls: int = 1) -> None:
    """Count calls against the daily limit. Raise at once while Gemini is refusing, instead of making everyone wait."""
    if _pause_reason is not None and time.monotonic() < _paused_until:
        raise _pause_reason
    with _spent_lock:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if _spent[0] != today:
            _spent[:] = [today, 0]
        if 0 < settings.gemini_daily_calls < _spent[1] + calls:
            raise RateLimited
        _spent[1] += calls


def _is_outage(error: Exception) -> bool:
    code = getattr(error, "code", None) or 0
    return code in (401, 403, 429) or code >= 500 or "Timeout" in type(error).__name__


def _record_outage(error: Exception) -> None:
    global _paused_until, _pause_reason
    if _is_outage(error):
        _paused_until, _pause_reason = time.monotonic() + PAUSE_SEC, error


def _require_client() -> genai.Client:
    client = get_client()
    if client is None:
        raise RuntimeError("No Gemini API key configured")
    return client


def generate(contents: Any, config: types.GenerateContentConfig) -> types.GenerateContentResponse:
    """Wait for a slot, then call the configured model. Raises on failure, and pauses further calls during an outage."""
    client = _require_client()
    ensure_available()
    limiter.acquire()
    try:
        return client.models.generate_content(model=settings.gemini_vlm_model, contents=contents, config=config)
    except Exception as exc:
        _record_outage(exc)
        raise


def _l2_normalize(values: list[float]) -> list[float]:
    arr = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    return (arr / norm).tolist() if norm > 0 else arr.tolist()


def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    """Generate L2-normalized embeddings in batches via the configured Gemini embedding model."""
    if not texts:
        return []
    client = _require_client()
    vectors: list[list[float]] = []
    config = types.EmbedContentConfig(output_dimensionality=settings.embed_dim, task_type=task_type)
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        batch = texts[start : start + EMBED_BATCH_SIZE]
        ensure_available()
        limiter.acquire()
        try:
            response = client.models.embed_content(model=settings.gemini_embed_model, contents=batch, config=config)
        except Exception as exc:
            _record_outage(exc)
            raise
        if len(response.embeddings or []) != len(batch):
            raise RuntimeError("Gemini embedding count mismatch")
        vectors.extend(_l2_normalize(item.values) for item in response.embeddings)
    return vectors


def describe_error(error: Exception) -> str:
    """Short reason shown to operators; details go to the log."""
    logger.warning("Gemini call failed: %s: %s", type(error).__name__, str(error)[:300])
    if isinstance(error, RateLimited) or getattr(error, "code", None) == 429:
        return "rate limit"
    if isinstance(error, errors.ClientError):
        return "API key rejected" if error.code in (401, 403) else "AI request rejected"
    if isinstance(error, errors.ServerError):
        return "AI service busy"
    if isinstance(error, TimeoutError) or "Timeout" in type(error).__name__:
        return "AI timed out"
    return "invalid AI reply" if isinstance(error, (ValueError, TypeError)) else "AI unavailable"
