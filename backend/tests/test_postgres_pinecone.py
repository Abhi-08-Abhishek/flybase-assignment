"""Offline unit tests for PostgreSQL/Pinecone wiring, config normalization, and Gemini embeddings."""
from types import SimpleNamespace

import numpy as np
import pytest

import app.llm as llm
from app.config import Settings
from app.index import PineconeVectorStore, PostgresIndexStore, create_store, storage_mode
from app.index.common import rrf_fuse


def test_database_url_normalizes_scheme_and_render_ssl():
    cfg = Settings(database_url="postgres://u:p@dpg-abc.oregon-postgres.render.com/mydb")
    assert cfg.resolved_database_url == "postgresql://u:p@dpg-abc.oregon-postgres.render.com/mydb?sslmode=require"

    local = Settings(database_url="postgresql://u:p@localhost:5432/mydb")
    assert local.resolved_database_url == "postgresql://u:p@localhost:5432/mydb"


def test_create_store_requires_postgres_and_pinecone_credentials():
    pg_cfg = Settings(
        database_url="postgresql://u:p@localhost:5432/db",
        pinecone_api_key="pc-test",
        pinecone_index_name="my-index",
    )
    assert storage_mode(pg_cfg) == "postgres+pinecone"
    created = create_store(pg_cfg)
    assert isinstance(created, PostgresIndexStore)
    assert isinstance(created.vectors, PineconeVectorStore)

    empty_pg = PostgresIndexStore("")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        empty_pg.list_missions()

    bad_vectors = PineconeVectorStore(api_key="pc-test", index_name="", cloud="aws", region="us-east-1", dimension=768)
    with pytest.raises(ValueError, match="PINECONE_INDEX_NAME"):
        bad_vectors.query_frames("m1", [0.1] * 768, top_k=5)


def test_embed_texts_requires_key_and_normalizes(monkeypatch):
    with pytest.raises(RuntimeError, match="No Gemini API key"):
        llm.embed_texts(["truck at gate"])

    captured = {}

    def fake_embed(model, contents, config):
        captured["model"] = model
        captured["contents"] = contents
        captured["dim"] = config.output_dimensionality
        captured["task"] = config.task_type
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0, 0.0])])

    monkeypatch.setattr(llm, "get_client", lambda: SimpleNamespace(models=SimpleNamespace(embed_content=fake_embed)))
    monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: True)
    vecs = llm.embed_texts(["Blue Ford F150"], task_type="RETRIEVAL_QUERY")
    assert captured["model"] == "gemini-embedding-001"
    assert captured["dim"] == 768
    assert captured["task"] == "RETRIEVAL_QUERY"
    assert np.isclose(np.linalg.norm(vecs[0]), 1.0)
    assert np.allclose(vecs[0], [0.6, 0.8, 0.0])


def test_rrf_fuse_orders_by_combined_text_and_vector_rank():
    fused = rrf_fuse([10, 20, 30], {30: 0.95, 10: 0.40, 20: 0.85}, limit=3)
    assert fused[0][0] == 10
    assert {fid for fid, _ in fused} == {10, 20, 30}
