"""Store factory: PostgreSQL holds all data, Pinecone adds similarity search."""
from __future__ import annotations

from ..config import Settings, settings
from .common import IndexStore, MissionDeleted, VectorsUnavailable
from .pinecone_store import PineconeVectorStore
from .postgres_store import PostgresIndexStore

__all__ = ["IndexStore", "MissionDeleted", "PineconeVectorStore", "PostgresIndexStore", "VectorsUnavailable", "create_store"]


def create_store(cfg: Settings = settings) -> PostgresIndexStore:
    vectors = PineconeVectorStore(
        api_key=cfg.pinecone_api_key,
        index_name=cfg.pinecone_index_name,
        cloud=cfg.pinecone_cloud,
        region=cfg.pinecone_region,
        embed_model=cfg.pinecone_embed_model,
        dimension=cfg.embed_dim,
        ready_timeout=cfg.pinecone_ready_timeout,
        # Two environments may hold the same sample missions, so their vectors must not share a namespace.
        namespace_prefix="" if cfg.database_schema == "public" else f"{cfg.database_schema}.",
    )
    return PostgresIndexStore(cfg.resolved_database_url, vectors=vectors, schema=cfg.database_schema)
