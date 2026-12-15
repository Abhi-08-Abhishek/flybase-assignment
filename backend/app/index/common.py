"""Shared domain helpers and typed contract across index store and test doubles."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol

from ..schemas import AlertIncident, EntityTrack, IndexedFrame, MissionDetail, MissionInfo, SearchMode
from ..vocab import index_terms


class MissionDeleted(Exception):
    """The mission was removed while work on it was still running."""


class VectorsUnavailable(Exception):
    """Pinecone is not configured or not answering. Everything except similarity search still works."""


class IndexStore(Protocol):
    def save_mission(
        self,
        mission: MissionInfo,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict | None = None,
    ) -> MissionDetail: ...

    def append_frames(
        self,
        mission_id: str,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict,
        summary: str | None = None,
    ) -> tuple[list[IndexedFrame], list[AlertIncident]]: ...

    def finish_mission(self, mission_id: str, summary: str, recommendations: dict[int, str]) -> None: ...
    def set_status_detail(self, mission_id: str, text: str) -> bool: ...
    def fail_mission(self, mission_id: str, reason: str) -> None: ...
    def remove_alert(self, mission_id: str, alert_id: int, tracker_snapshot: dict, summary: str) -> None: ...
    def remove_object(self, mission_id: str, ref: str, frames: list[IndexedFrame], tracker_snapshot: dict, summary: str) -> None: ...
    def fail_interrupted(self) -> None: ...
    def list_missions(self) -> list[MissionInfo]: ...
    def get_mission_detail(self, mission_id: str) -> MissionDetail | None: ...
    def has_mission(self, mission_id: str) -> bool: ...
    def get_tracker_snapshot(self, mission_id: str) -> dict | None: ...

    def search_frames(
        self,
        mission_id: str,
        query: str = "",
        obj_filter: str = "",
        zone_filter: str = "",
        start_sec: int | None = None,
        end_sec: int | None = None,
        mode: SearchMode = "hybrid",
        limit: int = 50,
        clock_window: tuple[str, str] | None = None,
    ) -> list[IndexedFrame]: ...

    def delete_mission(self, mission_id: str) -> bool: ...
    def sync_pending_vectors(self) -> int: ...
    def count_pending_vectors(self) -> int: ...
    def close(self) -> None: ...

    @staticmethod
    def now_iso() -> str: ...


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def objects_text_for(frame: IndexedFrame) -> str:
    return " ".join([*(index_terms(o) for o in frame.objects), *(h.replace("_", " ") for h in frame.hazards)])


def embed_document_text(frame: IndexedFrame) -> str:
    zone = frame.zone.replace("_", " ")
    return f"{frame.clock_time} {zone} {frame.caption} {frame.log_line} {objects_text_for(frame)}".strip()


def _parse_json_field(value: Any) -> list:
    return json.loads(value) if isinstance(value, str) else list(value or [])


def row_to_frame(row: Mapping[str, Any], score: float | None = None) -> IndexedFrame:
    data = dict(row)
    objects = _parse_json_field(data.pop("objects_json"))
    hazards = _parse_json_field(data.pop("hazards_json"))
    for column in ("objects_text", "objects_tsv", "search_tsv", "vector_model"):
        data.pop(column, None)
    return IndexedFrame(**data, objects=objects, hazards=hazards, score=score)


def row_to_mission(row: Mapping[str, Any]) -> MissionInfo:
    return MissionInfo(**row)


def rrf_fuse(fts_ids_ordered: list[int], vector_scores: dict[int, float], limit: int) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion over ordered FTS frame IDs and vector similarity scores."""
    if not fts_ids_ordered:
        return []
    text_rank = {fid: rank for rank, fid in enumerate(fts_ids_ordered, 1)}
    vec_ordered = sorted(fts_ids_ordered, key=lambda fid: (-vector_scores.get(fid, 0.0), fid))
    vector_rank = {fid: rank for rank, fid in enumerate(vec_ordered, 1)}
    fused = {
        fid: round(1.5 / (20 + text_rank[fid]) + 1.0 / (20 + vector_rank[fid]), 5)
        for fid in fts_ids_ordered
    }
    best = sorted(fused, key=lambda fid: (-fused[fid], fid))
    return [(fid, fused[fid]) for fid in best[:limit]]
