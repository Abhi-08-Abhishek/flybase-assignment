from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from typing import Iterator
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

from ..time_utils import clock_in_window
from ..vocab import content_terms, index_terms, required_groups
from ..schemas import (
    AlertIncident,
    DetectedObject,
    EntityTrack,
    IndexedFrame,
    MissionDetail,
    MissionInfo,
    SearchMode,
)


EMBED_DIM = 256


def compute_text_embedding(text: str) -> np.ndarray:
    """Compute a normalized 256-dim signed n-gram + token projection embedding locally."""
    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    cleaned = re.sub(r"[^a-z0-9\s_]", " ", text.lower())
    tokens = cleaned.split()
    features: list[str] = list(tokens)
    for tok in tokens:
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                features.append(tok[i : i + 3])
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[h % EMBED_DIM] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def _fts_any(terms: list[str]) -> str:
    """Whole-word match; longer words also match their endings (enter -> entering)."""
    return "(" + " OR ".join(f'"{t}"*' if len(t) >= 4 else f'"{t}"' for t in terms) + ")"


class MissionDeleted(Exception):
    """The mission was removed while work on it was still running."""


class SecurityIndexStore:
    """SQLite + FTS5 + NumPy vector store for frame-by-frame drone telemetry & vision events."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode = WAL;

                CREATE TABLE IF NOT EXISTS missions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    one_line_summary TEXT NOT NULL,
                    video_url TEXT,
                    total_frames INTEGER NOT NULL DEFAULT 0,
                    keyframes_analyzed INTEGER NOT NULL DEFAULT 0,
                    vlm_savings_pct REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ready',
                    status_detail TEXT NOT NULL DEFAULT '',
                    expected_frames INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS frame_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    frame_index INTEGER NOT NULL,
                    timestamp_sec INTEGER NOT NULL,
                    clock_time TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    altitude_m REAL NOT NULL,
                    battery_pct INTEGER NOT NULL,
                    drone_mode TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    log_line TEXT NOT NULL,
                    activity TEXT NOT NULL,
                    objects_json TEXT NOT NULL,
                    hazards_json TEXT NOT NULL DEFAULT '[]',
                    image_url TEXT,
                    motion_score REAL NOT NULL DEFAULT 0.0,
                    is_keyframe INTEGER NOT NULL DEFAULT 1,
                    analyzer_mode TEXT NOT NULL DEFAULT 'cached'
                );

                CREATE INDEX IF NOT EXISTS idx_frames_mission_time
                    ON frame_events(mission_id, timestamp_sec);
                CREATE INDEX IF NOT EXISTS idx_frames_mission_zone
                    ON frame_events(mission_id, zone);

                CREATE TABLE IF NOT EXISTS tracker_snapshots (
                    mission_id TEXT PRIMARY KEY REFERENCES missions(id) ON DELETE CASCADE,
                    state_json TEXT NOT NULL
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(
                    frame_id UNINDEXED,
                    mission_id UNINDEXED,
                    caption,
                    log_line,
                    objects_text,
                    zone
                );

                CREATE TABLE IF NOT EXISTS frame_embeddings (
                    frame_id INTEGER PRIMARY KEY REFERENCES frame_events(id) ON DELETE CASCADE,
                    mission_id TEXT NOT NULL,
                    vector BLOB NOT NULL
                );

                CREATE TABLE IF NOT EXISTS entity_tracks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    canonical_key TEXT NOT NULL,
                    display_label TEXT NOT NULL,
                    category TEXT NOT NULL,
                    seen_count INTEGER NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    zones_json TEXT NOT NULL,
                    consecutive_zone_frames INTEGER NOT NULL DEFAULT 1,
                    ref TEXT NOT NULL DEFAULT '',
                    max_count INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS alert_incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                    frame_id INTEGER NOT NULL REFERENCES frame_events(id) ON DELETE CASCADE,
                    clock_time TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    rule_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    recommendation TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_alerts_mission ON alert_incidents(mission_id);
                CREATE INDEX IF NOT EXISTS idx_entities_mission ON entity_tracks(mission_id);
                CREATE INDEX IF NOT EXISTS idx_embeddings_mission ON frame_embeddings(mission_id);
                """
            )
            # Databases created before these columns existed.
            self._add_column(conn, "missions", "status", "TEXT NOT NULL DEFAULT 'ready'")
            self._add_column(conn, "missions", "status_detail", "TEXT NOT NULL DEFAULT ''")
            self._add_column(conn, "missions", "expected_frames", "INTEGER NOT NULL DEFAULT 0")
            self._add_column(conn, "frame_events", "hazards_json", "TEXT NOT NULL DEFAULT '[]'")
            self._add_column(conn, "entity_tracks", "ref", "TEXT NOT NULL DEFAULT ''")
            self._add_column(conn, "entity_tracks", "max_count", "INTEGER NOT NULL DEFAULT 1")

    @staticmethod
    def _add_column(conn: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
        if column not in {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")

    def _row_to_frame(self, row: sqlite3.Row, score: float | None = None) -> IndexedFrame:
        raw_objs = json.loads(row["objects_json"])
        objects = [DetectedObject.model_validate(o) for o in raw_objs]
        return IndexedFrame(
            id=row["id"],
            mission_id=row["mission_id"],
            frame_index=row["frame_index"],
            timestamp_sec=row["timestamp_sec"],
            clock_time=row["clock_time"],
            zone=row["zone"],
            lat=row["lat"],
            lon=row["lon"],
            altitude_m=row["altitude_m"],
            battery_pct=row["battery_pct"],
            drone_mode=row["drone_mode"],
            caption=row["caption"],
            log_line=row["log_line"],
            activity=row["activity"],
            objects=objects,
            hazards=json.loads(row["hazards_json"]),
            image_url=row["image_url"],
            motion_score=row["motion_score"],
            is_keyframe=bool(row["is_keyframe"]),
            analyzer_mode=row["analyzer_mode"],
            score=score,
        )

    def save_mission(
        self,
        mission: MissionInfo,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict | None = None,
    ) -> MissionDetail:
        """Atomically persist or replace a complete mission and all indexed frames/alerts."""
        with self._connect() as conn:
            conn.execute("DELETE FROM frames_fts WHERE mission_id = ?", (mission.id,))
            conn.execute("DELETE FROM missions WHERE id = ?", (mission.id,))
            self._insert(conn, "missions", {
                "id": mission.id, "title": mission.title, "source_type": mission.source_type,
                "one_line_summary": mission.one_line_summary, "video_url": mission.video_url,
                "total_frames": mission.total_frames, "keyframes_analyzed": mission.keyframes_analyzed,
                "vlm_savings_pct": mission.vlm_savings_pct, "created_at": mission.created_at,
                "status": mission.status, "status_detail": mission.status_detail, "expected_frames": mission.expected_frames,
            })
            self._write_block(conn, mission.id, frames, alerts, entities, tracker_snapshot)
        detail = self.get_mission_detail(mission.id)
        assert detail is not None
        return detail

    def append_frames(
        self,
        mission_id: str,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict,
        summary: str | None = None,
    ) -> tuple[list[IndexedFrame], list[AlertIncident]]:
        """Add newly processed frames to an existing mission in one transaction."""
        with self._connect() as conn:
            if conn.execute("UPDATE missions SET id = id WHERE id = ?", (mission_id,)).rowcount == 0:
                raise MissionDeleted(mission_id)
            ids, saved_alerts = self._write_block(conn, mission_id, frames, alerts, entities, tracker_snapshot)
            conn.execute(
                """
                UPDATE missions SET
                    total_frames = (SELECT COUNT(*) FROM frame_events WHERE mission_id = :id),
                    keyframes_analyzed = (SELECT COALESCE(SUM(is_keyframe), 0) FROM frame_events WHERE mission_id = :id),
                    vlm_savings_pct = (SELECT ROUND(100.0 * (COUNT(*) - SUM(is_keyframe)) / COUNT(*), 1) FROM frame_events WHERE mission_id = :id),
                    one_line_summary = COALESCE(:summary, one_line_summary)
                WHERE id = :id
                """,
                {"id": mission_id, "summary": summary},
            )
        return [f.model_copy(update={"id": ids[f.id]}) for f in frames], saved_alerts

    def finish_mission(self, mission_id: str, summary: str, recommendations: dict[int, str]) -> None:
        with self._connect() as conn:
            updated = conn.execute("UPDATE missions SET status = 'ready', one_line_summary = ? WHERE id = ?", (summary, mission_id))
            if updated.rowcount == 0:
                raise MissionDeleted(mission_id)
            conn.executemany("UPDATE alert_incidents SET recommendation = ? WHERE id = ?", [(text, alert_id) for alert_id, text in recommendations.items()])

    def fail_mission(self, mission_id: str, reason: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE missions SET status = 'failed', status_detail = ? WHERE id = ?", (reason, mission_id))

    def fail_interrupted(self) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE missions SET status = 'failed', status_detail = 'Interrupted by a restart. Please upload the video again.' WHERE status = 'processing'")

    @staticmethod
    def _insert(conn: sqlite3.Connection, table: str, values: dict[str, object]) -> int:
        columns, marks = ", ".join(values), ", ".join("?" * len(values))
        return int(conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(values.values())).lastrowid)

    def _write_block(
        self,
        conn: sqlite3.Connection,
        mission_id: str,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict | None,
    ) -> tuple[dict[int, int], list[AlertIncident]]:
        """Insert frames and alerts, replace object groups. Returns local frame id -> database id."""
        ids: dict[int, int] = {}
        for f in frames:
            db_id = self._insert(conn, "frame_events", {
                "mission_id": mission_id, "frame_index": f.frame_index, "timestamp_sec": f.timestamp_sec,
                "clock_time": f.clock_time, "zone": f.zone, "lat": f.lat, "lon": f.lon, "altitude_m": f.altitude_m,
                "battery_pct": f.battery_pct, "drone_mode": f.drone_mode, "caption": f.caption, "log_line": f.log_line,
                "activity": f.activity, "objects_json": json.dumps([o.model_dump() for o in f.objects]),
                "hazards_json": json.dumps(f.hazards), "image_url": f.image_url, "motion_score": f.motion_score,
                "is_keyframe": int(f.is_keyframe), "analyzer_mode": f.analyzer_mode,
            })
            ids[f.id] = db_id
            zone = f.zone.replace("_", " ")
            objects_text = " ".join([*(index_terms(o) for o in f.objects), *(h.replace("_", " ") for h in f.hazards)])
            self._insert(conn, "frames_fts", {
                "frame_id": db_id, "mission_id": mission_id, "caption": f.caption, "log_line": f.log_line,
                "objects_text": objects_text, "zone": zone,
            })
            self._insert(conn, "frame_embeddings", {
                "frame_id": db_id, "mission_id": mission_id,
                "vector": compute_text_embedding(f"{f.clock_time} {zone} {f.caption} {f.log_line} {objects_text}").tobytes(),
            })
        conn.execute("DELETE FROM entity_tracks WHERE mission_id = ?", (mission_id,))
        for e in entities:
            self._insert(conn, "entity_tracks", {
                "mission_id": mission_id, "canonical_key": e.canonical_key, "display_label": e.display_label,
                "category": e.category, "seen_count": e.seen_count, "first_seen": e.first_seen, "last_seen": e.last_seen,
                "zones_json": json.dumps(e.zones_visited), "ref": e.ref, "max_count": e.max_count,
            })
        saved_alerts = []
        for a in alerts:
            frame_id = ids[a.frame_id]
            alert_id = self._insert(conn, "alert_incidents", {
                "mission_id": mission_id, "frame_id": frame_id, "clock_time": a.clock_time, "zone": a.zone,
                "severity": a.severity, "rule_id": a.rule_id, "title": a.title, "recommendation": a.recommendation,
            })
            saved_alerts.append(a.model_copy(update={"id": alert_id, "frame_id": frame_id}))
        if tracker_snapshot is not None:
            conn.execute(
                "INSERT INTO tracker_snapshots (mission_id, state_json) VALUES (?, ?) ON CONFLICT(mission_id) DO UPDATE SET state_json = excluded.state_json",
                (mission_id, json.dumps(tracker_snapshot)),
            )
        return ids, saved_alerts

    def list_missions(self) -> list[MissionInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.*, COUNT(a.id) AS alert_count
                FROM missions m
                LEFT JOIN alert_incidents a ON a.mission_id = m.id
                GROUP BY m.id
                ORDER BY m.created_at DESC
                """
            ).fetchall()
            return [self._row_to_mission(r) for r in rows]

    @staticmethod
    def _row_to_mission(row: sqlite3.Row) -> MissionInfo:
        return MissionInfo(**dict(row), is_demo=row["id"].startswith("demo_"))

    def get_mission_detail(self, mission_id: str) -> MissionDetail | None:
        with self._connect() as conn:
            m = conn.execute("SELECT *, (SELECT COUNT(*) FROM alert_incidents WHERE mission_id = missions.id) AS alert_count FROM missions WHERE id = ?", (mission_id,)).fetchone()
            if m is None:
                return None
            frame_rows = conn.execute(
                "SELECT * FROM frame_events WHERE mission_id = ? ORDER BY frame_index ASC, id ASC",
                (mission_id,),
            ).fetchall()
            alert_rows = conn.execute(
                "SELECT * FROM alert_incidents WHERE mission_id = ? ORDER BY id DESC",
                (mission_id,),
            ).fetchall()
            entity_rows = conn.execute(
                "SELECT * FROM entity_tracks WHERE mission_id = ? ORDER BY seen_count DESC, first_seen ASC",
                (mission_id,),
            ).fetchall()

            frames = [self._row_to_frame(r) for r in frame_rows]
            alerts = [
                AlertIncident(
                    id=r["id"],
                    mission_id=r["mission_id"],
                    frame_id=r["frame_id"],
                    clock_time=r["clock_time"],
                    zone=r["zone"],
                    severity=r["severity"],
                    rule_id=r["rule_id"],
                    title=r["title"],
                    recommendation=r["recommendation"],
                )
                for r in alert_rows
            ]
            entities = [
                EntityTrack(
                    id=r["id"],
                    mission_id=r["mission_id"],
                    canonical_key=r["canonical_key"],
                    display_label=r["display_label"],
                    category=r["category"],
                    seen_count=r["seen_count"],
                    first_seen=r["first_seen"],
                    last_seen=r["last_seen"],
                    zones_visited=json.loads(r["zones_json"]),
                    ref=r["ref"],
                    max_count=r["max_count"],
                )
                for r in entity_rows
            ]
            return MissionDetail(mission=self._row_to_mission(m), frames=frames, alerts=alerts, entities=entities)

    def has_mission(self, mission_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute("SELECT 1 FROM missions WHERE id = ?", (mission_id,)).fetchone() is not None

    def get_tracker_snapshot(self, mission_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT state_json FROM tracker_snapshots WHERE mission_id = ?", (mission_id,)).fetchone()
            return json.loads(row[0]) if row else None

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
    ) -> list[IndexedFrame]:
        """Filter by time, zone and object, then rank text matches. No textual evidence means no results."""
        clauses = ["fe.mission_id = ?"]
        params: list[object] = [mission_id]
        if zone_filter.strip():
            clauses.append("LOWER(fe.zone) = LOWER(?)")
            params.append(zone_filter.strip())
        if start_sec is not None:
            clauses.append("fe.timestamp_sec >= ?")
            params.append(start_sec)
        if end_sec is not None:
            clauses.append("fe.timestamp_sec <= ?")
            params.append(end_sec)
        if clock_window:
            clauses.append("clock_in_window(fe.clock_time, ?, ?)")
            params += clock_window
        if object_terms := content_terms(obj_filter):
            clauses.append("fe.id IN (SELECT frame_id FROM frames_fts WHERE mission_id = ? AND frames_fts MATCH ?)")
            params += [mission_id, f"objects_text : ({' AND '.join(_fts_any([t]) for t in object_terms)})"]
        where_sql = " AND ".join(clauses)
        terms = content_terms(query)

        with self._connect() as conn:
            conn.create_function("clock_in_window", 3, clock_in_window)
            if not terms:
                rows = conn.execute(
                    f"SELECT fe.* FROM frame_events fe WHERE {where_sql} ORDER BY fe.frame_index, fe.id LIMIT ?",
                    [*params, limit],
                ).fetchall()
                return [self._row_to_frame(row) for row in rows]

            if mode == "semantic":
                rows = conn.execute(f"SELECT fe.* FROM frame_events fe WHERE {where_sql}", params).fetchall()
            else:
                # Objects must be in the frame itself: "car" must not match the zone "car park" or "no cars".
                required = " AND ".join(f"objects_text : ({_fts_any(group)})" for group in required_groups(terms)) or _fts_any(terms)
                rows = conn.execute(
                    f"""SELECT fe.* FROM frame_events fe JOIN frames_fts ON frames_fts.frame_id = fe.id
                        WHERE {where_sql} AND frames_fts MATCH ?
                        ORDER BY bm25(frames_fts), fe.id""",
                    [*params, f"({required}) AND {_fts_any(terms)}" if len(terms) > 1 else required],
                ).fetchall()
            if mode == "fts":
                return [self._row_to_frame(row, score=round(1 / (rank + 1), 4)) for rank, row in enumerate(rows[:limit])]

            # Text similarity re-orders matches (hybrid) or finds close wording (semantic).
            by_id = {int(row["id"]): row for row in rows}
            q_vec = compute_text_embedding(" ".join(terms))
            similarity = {
                int(row["frame_id"]): float(np.dot(q_vec, np.frombuffer(row["vector"], dtype=np.float32)))
                for row in conn.execute("SELECT frame_id, vector FROM frame_embeddings WHERE mission_id = ?", (mission_id,))
                if int(row["frame_id"]) in by_id
            }
        ordered = sorted(similarity, key=lambda fid: (-similarity[fid], fid))
        if mode == "semantic":
            return [self._row_to_frame(by_id[fid], score=round(similarity[fid], 4)) for fid in ordered[:limit] if similarity[fid] >= 0.15]
        text_rank = {fid: rank for rank, fid in enumerate(by_id, 1)}
        vector_rank = {fid: rank for rank, fid in enumerate(ordered, 1)}
        fused = {fid: round(1.5 / (20 + text_rank[fid]) + 1 / (20 + vector_rank[fid]), 5) for fid in by_id}
        best = sorted(fused, key=lambda fid: (-fused[fid], fid))
        return [self._row_to_frame(by_id[fid], score=fused[fid]) for fid in best[:limit]]

    def delete_mission(self, mission_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM missions WHERE id = ?", (mission_id,))
            conn.execute("DELETE FROM frames_fts WHERE mission_id = ?", (mission_id,))
            return cur.rowcount > 0

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()
