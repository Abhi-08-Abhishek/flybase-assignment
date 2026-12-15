"""Pinecone Serverless: makes the embeddings and searches them, one namespace per mission."""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator, Literal

from pinecone import Pinecone, RetryConfig, ServerlessSpec
from pinecone.exceptions import NotFoundException

from .common import VectorsUnavailable

logger = logging.getLogger(__name__)
BATCH_SIZE = 96  # Most texts Pinecone accepts in one embedding request.
PAUSE_SEC = 60


class PineconeVectorStore:
    """Every failure becomes VectorsUnavailable, and calls pause for a minute so nobody waits for a dead service."""

    def __init__(
        self,
        api_key: str,
        index_name: str,
        cloud: str,
        region: str,
        embed_model: str,
        dimension: int,
        ready_timeout: int = 180,
        namespace_prefix: str = "",
    ):
        self.api_key = api_key.strip()
        self.index_name = index_name.strip()
        self.cloud = cloud.strip()
        self.region = region.strip()
        self.embed_model = embed_model.strip()
        self.dimension = dimension
        self.ready_timeout = ready_timeout
        self.namespace_prefix = namespace_prefix
        self._lock = threading.Lock()
        self._client: Any = None
        self._index: Any = None
        self._paused_until = 0.0

    def _connect(self) -> None:
        with self._lock:
            if self._index is not None:
                return
            client = Pinecone(api_key=self.api_key, timeout=10, retry_config=RetryConfig(max_retries=1, max_wait=5))
            existing = {info.name: info for info in client.list_indexes()}
            if self.index_name not in existing:
                client.create_index(
                    name=self.index_name,
                    dimension=self.dimension,
                    metric="cosine",
                    spec=ServerlessSpec(cloud=self.cloud, region=self.region),
                    timeout=self.ready_timeout,
                )
            elif existing[self.index_name].dimension != self.dimension:
                raise ValueError(f"Pinecone index '{self.index_name}' has dimension {existing[self.index_name].dimension}, expected {self.dimension}")
            self._client, self._index = client, client.Index(self.index_name)

    @contextmanager
    def _request(self) -> Iterator[None]:
        if not self.api_key or not self.index_name:
            raise VectorsUnavailable("PINECONE_API_KEY and PINECONE_INDEX_NAME are not set")
        if time.monotonic() < self._paused_until:
            raise VectorsUnavailable("Pinecone failed a moment ago")
        try:
            if self._index is None:
                self._connect()
            yield
        except NotFoundException:
            raise
        except Exception as exc:
            self._paused_until = time.monotonic() + PAUSE_SEC
            logger.warning("Pinecone call failed: %s: %s", type(exc).__name__, str(exc)[:300])
            raise VectorsUnavailable(str(exc)) from exc

    def _namespace(self, mission_id: str) -> str:
        return f"{self.namespace_prefix}{mission_id}"

    def embed(self, texts: list[str], kind: Literal["passage", "query"]) -> list[list[float]]:
        """Stored text and search text must use the same model: vectors of different models cannot be compared."""
        vectors: list[list[float]] = []
        with self._request():
            for start in range(0, len(texts), BATCH_SIZE):
                reply = self._client.inference.embed(
                    model=self.embed_model, inputs=texts[start : start + BATCH_SIZE],
                    parameters={"input_type": kind, "dimension": self.dimension, "truncate": "END"},
                )
                vectors.extend(list(item.values) for item in reply)
            if len(vectors) != len(texts):
                raise RuntimeError("Pinecone returned a different number of embeddings")
        return vectors

    def upsert_frames(self, mission_id: str, items: list[dict[str, Any]]) -> None:
        """Save {'id', 'values', 'metadata'} items in the mission's namespace."""
        with self._request():
            for start in range(0, len(items), BATCH_SIZE):
                self._index.upsert(vectors=items[start : start + BATCH_SIZE], namespace=self._namespace(mission_id))

    def query_frames(
        self,
        mission_id: str,
        vector: list[float],
        top_k: int,
        metadata_filter: dict[str, Any] | None = None,
    ) -> dict[int, float]:
        """Return {frame_id: cosine_score} for one mission."""
        try:
            with self._request():
                reply = self._index.query(
                    namespace=self._namespace(mission_id), vector=vector, top_k=top_k,
                    filter=metadata_filter or None, include_metadata=False,
                )
                return {int(match.id): float(match.score) for match in reply.matches}
        except NotFoundException:
            return {}

    def delete_mission(self, mission_id: str) -> None:
        try:
            with self._request():
                self._index.delete(delete_all=True, namespace=self._namespace(mission_id))
        except NotFoundException:
            pass
