"""Production store factory wiring PostgreSQL + Pinecone."""
from __future__ import annotations

from ..config import Settings, settings
from .common import IndexStore, MissionDeleted
from .pinecone_store import PineconeVectorStore
from .postgres_store import PostgresIndexStore

__all__ = ["IndexStore", "MissionDeleted", "PineconeVectorStore", "PostgresIndexStore", "create_store", "storage_mode"]


def storage_mode(cfg: Settings = settings) -> str:
    return "postgres+pinecone"


def create_store(cfg: Settings = settings) -> PostgresIndexStore:
    vectors = PineconeVectorStore(
        api_key=cfg.pinecone_api_key,
        index_name=cfg.pinecone_index_name,
        cloud=cfg.pinecone_cloud,
        region=cfg.pinecone_region,
        dimension=cfg.embed_dim,
        ready_timeout=cfg.pinecone_ready_timeout,
    )
    return PostgresIndexStore(cfg.resolved_database_url, vectors=vectors)
