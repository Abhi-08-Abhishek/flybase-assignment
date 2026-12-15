"""Pinecone Serverless vector store partitioned per mission namespace."""
from __future__ import annotations

import threading
from typing import Any

from pinecone import Pinecone, ServerlessSpec
from pinecone.exceptions import NotFoundException

UPSERT_BATCH_SIZE = 100


class PineconeVectorStore:
    """Stores and queries normalized frame embeddings inside one Pinecone Serverless index."""

    def __init__(
        self,
        api_key: str,
        index_name: str,
        cloud: str,
        region: str,
        dimension: int,
        ready_timeout: int = 180,
    ):
        self.api_key = api_key.strip()
        self.index_name = index_name.strip()
        self.cloud = cloud.strip()
        self.region = region.strip()
        self.dimension = dimension
        self.ready_timeout = ready_timeout
        self._lock = threading.Lock()
        self._index: Any = None

    def _validate(self) -> None:
        if not self.api_key:
            raise ValueError("PINECONE_API_KEY is required for PineconeVectorStore")
        if not self.index_name:
            raise ValueError("PINECONE_INDEX_NAME is required for PineconeVectorStore")
        if not self.cloud or not self.region:
            raise ValueError("PINECONE_CLOUD and PINECONE_REGION are required for PineconeVectorStore")

    def _get_index(self) -> Any:
        self._validate()
        if self._index is not None:
            return self._index
        with self._lock:
            if self._index is not None:
                return self._index
            pc = Pinecone(api_key=self.api_key)
            existing = {info.name: info for info in pc.list_indexes()}
            if self.index_name not in existing:
                pc.create_index(
                    name=self.index_name,
                    dimension=self.dimension,
                    metric="cosine",
                    spec=ServerlessSpec(cloud=self.cloud, region=self.region),
                    timeout=self.ready_timeout,
                )
            else:
                info = existing[self.index_name]
                if getattr(info, "dimension", self.dimension) != self.dimension:
                    raise ValueError(
                        f"Pinecone index '{self.index_name}' has dimension {info.dimension}, expected {self.dimension}"
                    )
            self._index = pc.Index(self.index_name)
            return self._index

    def upsert_frames(self, mission_id: str, items: list[dict[str, Any]]) -> None:
        """Upsert pre-formatted {'id', 'values', 'metadata'} dicts into the mission namespace."""
        if not items:
            return
        index = self._get_index()
        for start in range(0, len(items), UPSERT_BATCH_SIZE):
            index.upsert(vectors=items[start : start + UPSERT_BATCH_SIZE], namespace=mission_id)

    def query_frames(
        self,
        mission_id: str,
        vector: list[float],
        top_k: int,
        metadata_filter: dict[str, Any] | None = None,
    ) -> dict[int, float]:
        """Return {frame_id: cosine_score} for the mission namespace."""
        if top_k <= 0:
            return {}
        index = self._get_index()
        try:
            res = index.query(
                namespace=mission_id,
                vector=vector,
                top_k=top_k,
                filter=metadata_filter or None,
                include_metadata=False,
            )
        except NotFoundException:
            return {}
        matches = getattr(res, "matches", None) or []
        return {int(match.id): float(match.score) for match in matches}

    def delete_mission(self, mission_id: str) -> None:
        index = self._get_index()
        try:
            index.delete(delete_all=True, namespace=mission_id)
        except NotFoundException:
            pass
