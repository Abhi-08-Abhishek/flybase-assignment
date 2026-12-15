"""Pytest configuration: isolated PostgreSQL test_suite schema and offline test doubles."""
from __future__ import annotations

import hashlib
import json
import re
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import app.config as config
import app.llm as llm
from tests.text_patrol import save_patrol
from app.index import VectorsUnavailable
from app.index.postgres_store import PostgresIndexStore


def _fake_vec(text: str, dim: int = 768) -> list[float]:
    vec = np.zeros(dim, dtype=np.float32)
    tokens = re.sub(r"[^a-z0-9\s_]", " ", text.lower()).split()
    feats = list(tokens) + [t[i : i + 3] for t in tokens if len(t) >= 3 for i in range(len(t) - 2)]
    for feat in feats:
        d = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        vec[int.from_bytes(d[:4], "little") % dim] += 1.0 if (d[4] & 1) == 0 else -1.0
    norm = float(np.linalg.norm(vec))
    return (vec / norm).tolist() if norm > 0 else vec.tolist()


class _TestVectorDouble:
    """In-memory Pinecone for tests. Set `down` to act like an outage."""

    embed_model = "fake-model"

    def __init__(self) -> None:
        self.down = False
        self._by_mission: dict[str, list[dict[str, Any]]] = {}

    def _check(self) -> None:
        if self.down:
            raise VectorsUnavailable("Pinecone is down")

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        self._check()
        return [_fake_vec(t) for t in texts]

    def upsert_frames(self, mission_id: str, items: list[dict[str, Any]]) -> None:
        self._check()
        bucket = {it["id"]: it for it in self._by_mission.get(mission_id, [])}
        for it in items:
            bucket[it["id"]] = it
        self._by_mission[mission_id] = list(bucket.values())

    def query_frames(
        self,
        mission_id: str,
        vector: list[float],
        top_k: int,
        metadata_filter: dict[str, Any] | None = None,
    ) -> dict[int, float]:
        self._check()
        q = np.asarray(vector, dtype=np.float32)
        scored: list[tuple[int, float]] = []
        for item in self._by_mission.get(mission_id, []):
            meta = item.get("metadata") or {}
            if metadata_filter and not _match_filter(meta, metadata_filter):
                continue
            score = float(np.dot(q, np.asarray(item["values"], dtype=np.float32)))
            scored.append((int(item["id"]), score))
        scored.sort(key=lambda pair: (-pair[1], pair[0]))
        return dict(scored[:top_k])

    def delete_mission(self, mission_id: str) -> None:
        self._check()
        self._by_mission.pop(mission_id, None)

    def clear(self) -> None:
        self._by_mission.clear()
        self.down = False


def _match_filter(meta: dict[str, Any], flt: dict[str, Any]) -> bool:
    for key, cond in flt.items():
        val = meta.get(key)
        if "$eq" in cond and val != cond["$eq"]:
            return False
        if "$gte" in cond and (val is None or val < cond["$gte"]):
            return False
        if "$lte" in cond and (val is None or val > cond["$lte"]):
            return False
    return True


def _reset_pg_store(store: PostgresIndexStore) -> PostgresIndexStore:
    assert isinstance(store.vectors, _TestVectorDouble)
    store.vectors.clear()
    with store._connect() as conn:
        with conn.transaction():
            conn.execute("TRUNCATE TABLE missions RESTART IDENTITY CASCADE")
    return store


@pytest.fixture(scope="session")
def _pg_session_store():
    db_url = config.settings.resolved_database_url
    if not db_url:
        raise RuntimeError("DATABASE_URL is required to run backend tests.")
    vectors = _TestVectorDouble()
    store = PostgresIndexStore(db_url, vectors=vectors, schema="test_suite")
    store._ensure_ready()
    original_close = store.close
    store.close = lambda: None  # keep session pool warm across TestClient lifespans
    try:
        yield store
    finally:
        original_close()


@pytest.fixture
def pg_store(_pg_session_store: PostgresIndexStore) -> PostgresIndexStore:
    return _reset_pg_store(_pg_session_store)


@pytest.fixture(autouse=True)
def no_live_ai(monkeypatch):
    """Tests must never spend AI quota or hit Pinecone."""
    monkeypatch.setattr(config.settings, "gemini_api_key", "")
    monkeypatch.setattr(config.settings, "pinecone_api_key", "")


@pytest.fixture
def fake_ai(monkeypatch, no_live_ai):
    """Stands in for Gemini: it sees an empty scene in every frame."""
    def generate(contents, _config):
        if isinstance(contents, str):  # The briefing at the end of a patrol.
            return SimpleNamespace(text=json.dumps({"summary": "The patrol saw an empty scene.", "recommendations": []}))
        numbers = [int(part.split()[1].rstrip(":")) for part in contents[1:] if isinstance(part, str)]
        return SimpleNamespace(text=json.dumps({"frames": [
            {"frame_number": n, "caption": "An empty scene.", "objects": [], "activity": "clear_patrol", "person_behavior": "none", "hazards": []} for n in numbers
        ]}))
    monkeypatch.setattr(config.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(llm, "get_client", lambda: object() if config.settings.gemini_api_key else None)
    monkeypatch.setattr(llm, "generate", generate)


@pytest.fixture
def demo_store(pg_store: PostgresIndexStore) -> PostgresIndexStore:
    save_patrol(pg_store)
    return pg_store
