from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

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


def _sanitize_fts_query(raw: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9_]+", raw.strip())
    if not tokens:
        return ""
    return " OR ".join(f'"{t}"*' for t in tokens)


class SecurityIndexStore:
    """SQLite + FTS5 + NumPy vector store for frame-by-frame drone telemetry & vision events."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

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
                    created_at TEXT NOT NULL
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
                    image_url TEXT,
                    motion_score REAL NOT NULL DEFAULT 0.0,
                    is_keyframe INTEGER NOT NULL DEFAULT 1,
                    analyzer_mode TEXT NOT NULL DEFAULT 'cached'
                );

                CREATE INDEX IF NOT EXISTS idx_frames_mission_time
                    ON frame_events(mission_id, timestamp_sec);
                CREATE INDEX IF NOT EXISTS idx_frames_mission_zone
                    ON frame_events(mission_id, zone);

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
                    consecutive_zone_frames INTEGER NOT NULL DEFAULT 1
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
                """
            )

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
    ) -> MissionDetail:
        """Atomically persist or replace a complete mission and all indexed frames/alerts."""
        with self._connect() as conn:
            conn.execute("DELETE FROM frames_fts WHERE mission_id = ?", (mission.id,))
            conn.execute("DELETE FROM missions WHERE id = ?", (mission.id,))

            conn.execute(
                """
                INSERT INTO missions (
                    id, title, source_type, one_line_summary, video_url,
                    total_frames, keyframes_analyzed, vlm_savings_pct, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mission.id,
                    mission.title,
                    mission.source_type,
                    mission.one_line_summary,
                    mission.video_url,
                    mission.total_frames,
                    mission.keyframes_analyzed,
                    mission.vlm_savings_pct,
                    mission.created_at,
                ),
            )

            local_to_db_id: dict[int, int] = {}
            for f in frames:
                cur = conn.execute(
                    """
                    INSERT INTO frame_events (
                        mission_id, frame_index, timestamp_sec, clock_time, zone,
                        lat, lon, altitude_m, battery_pct, drone_mode,
                        caption, log_line, activity, objects_json, image_url,
                        motion_score, is_keyframe, analyzer_mode
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mission.id,
                        f.frame_index,
                        f.timestamp_sec,
                        f.clock_time,
                        f.zone,
                        f.lat,
                        f.lon,
                        f.altitude_m,
                        f.battery_pct,
                        f.drone_mode,
                        f.caption,
                        f.log_line,
                        f.activity,
                        json.dumps([o.model_dump() for o in f.objects]),
                        f.image_url,
                        f.motion_score,
                        1 if f.is_keyframe else 0,
                        f.analyzer_mode,
                    ),
                )
                db_id = int(cur.lastrowid)
                local_to_db_id[f.id] = db_id

                objects_text = " ".join(
                    f"{o.category} {o.color or ''} {o.label}" for o in f.objects
                )
                conn.execute(
                    "INSERT INTO frames_fts (frame_id, mission_id, caption, log_line, objects_text, zone) VALUES (?, ?, ?, ?, ?, ?)",
                    (db_id, mission.id, f.caption, f.log_line, objects_text, f.zone.replace("_", " ")),
                )
                embed_text = f"{f.clock_time} {f.zone.replace('_', ' ')} {f.caption} {f.log_line} {objects_text}"
                vec = compute_text_embedding(embed_text)
                conn.execute(
                    "INSERT INTO frame_embeddings (frame_id, mission_id, vector) VALUES (?, ?, ?)",
                    (db_id, mission.id, vec.tobytes()),
                )

            for e in entities:
                conn.execute(
                    """
                    INSERT INTO entity_tracks (
                        mission_id, canonical_key, display_label, category,
                        seen_count, first_seen, last_seen, zones_json, consecutive_zone_frames
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mission.id,
                        e.canonical_key,
                        e.display_label,
                        e.category,
                        e.seen_count,
                        e.first_seen,
                        e.last_seen,
                        json.dumps(e.zones_visited),
                        e.consecutive_zone_frames,
                    ),
                )

            for a in alerts:
                mapped_frame_id = local_to_db_id.get(a.frame_id, next(iter(local_to_db_id.values()), 1))
                conn.execute(
                    """
                    INSERT INTO alert_incidents (
                        mission_id, frame_id, clock_time, zone, severity, rule_id, title, recommendation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mission.id,
                        mapped_frame_id,
                        a.clock_time,
                        a.zone,
                        a.severity,
                        a.rule_id,
                        a.title,
                        a.recommendation,
                    ),
                )

        detail = self.get_mission_detail(mission.id)
        assert detail is not None
        return detail

    def append_frame_event(
        self,
        mission_id: str,
        frame: IndexedFrame,
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        one_line_summary: str,
    ) -> tuple[IndexedFrame, list[AlertIncident]]:
        """Append a live injected frame + updated entities/alerts into an existing mission."""
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO frame_events (
                    mission_id, frame_index, timestamp_sec, clock_time, zone,
                    lat, lon, altitude_m, battery_pct, drone_mode,
                    caption, log_line, activity, objects_json, image_url,
                    motion_score, is_keyframe, analyzer_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mission_id,
                    frame.frame_index,
                    frame.timestamp_sec,
                    frame.clock_time,
                    frame.zone,
                    frame.lat,
                    frame.lon,
                    frame.altitude_m,
                    frame.battery_pct,
                    frame.drone_mode,
                    frame.caption,
                    frame.log_line,
                    frame.activity,
                    json.dumps([o.model_dump() for o in frame.objects]),
                    frame.image_url,
                    frame.motion_score,
                    1,
                    frame.analyzer_mode,
                ),
            )
            db_id = int(cur.lastrowid)
            objects_text = " ".join(f"{o.category} {o.color or ''} {o.label}" for o in frame.objects)
            conn.execute(
                "INSERT INTO frames_fts (frame_id, mission_id, caption, log_line, objects_text, zone) VALUES (?, ?, ?, ?, ?, ?)",
                (db_id, mission_id, frame.caption, frame.log_line, objects_text, frame.zone.replace("_", " ")),
            )
            vec = compute_text_embedding(
                f"{frame.clock_time} {frame.zone.replace('_', ' ')} {frame.caption} {frame.log_line} {objects_text}"
            )
            conn.execute(
                "INSERT INTO frame_embeddings (frame_id, mission_id, vector) VALUES (?, ?, ?)",
                (db_id, mission_id, vec.tobytes()),
            )

            conn.execute("DELETE FROM entity_tracks WHERE mission_id = ?", (mission_id,))
            for e in entities:
                conn.execute(
                    """
                    INSERT INTO entity_tracks (
                        mission_id, canonical_key, display_label, category,
                        seen_count, first_seen, last_seen, zones_json, consecutive_zone_frames
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mission_id,
                        e.canonical_key,
                        e.display_label,
                        e.category,
                        e.seen_count,
                        e.first_seen,
                        e.last_seen,
                        json.dumps(e.zones_visited),
                        e.consecutive_zone_frames,
                    ),
                )

            saved_alerts: list[AlertIncident] = []
            for a in alerts:
                acur = conn.execute(
                    """
                    INSERT INTO alert_incidents (
                        mission_id, frame_id, clock_time, zone, severity, rule_id, title, recommendation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        mission_id,
                        db_id,
                        a.clock_time,
                        a.zone,
                        a.severity,
                        a.rule_id,
                        a.title,
                        a.recommendation,
                    ),
                )
                saved_alerts.append(
                    a.model_copy(update={"id": int(acur.lastrowid), "frame_id": db_id})
                )

            conn.execute(
                """
                UPDATE missions
                SET total_frames = total_frames + 1,
                    keyframes_analyzed = keyframes_analyzed + 1,
                    one_line_summary = ?
                WHERE id = ?
                """,
                (one_line_summary, mission_id),
            )
            row = conn.execute("SELECT * FROM frame_events WHERE id = ?", (db_id,)).fetchone()
            return self._row_to_frame(row), saved_alerts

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
            return [
                MissionInfo(
                    id=r["id"],
                    title=r["title"],
                    source_type=r["source_type"],
                    one_line_summary=r["one_line_summary"],
                    video_url=r["video_url"],
                    total_frames=r["total_frames"],
                    keyframes_analyzed=r["keyframes_analyzed"],
                    vlm_savings_pct=r["vlm_savings_pct"],
                    alert_count=r["alert_count"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    def get_mission_detail(self, mission_id: str) -> MissionDetail | None:
        with self._connect() as conn:
            m = conn.execute("SELECT * FROM missions WHERE id = ?", (mission_id,)).fetchone()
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
                    consecutive_zone_frames=r["consecutive_zone_frames"],
                )
                for r in entity_rows
            ]
            info = MissionInfo(
                id=m["id"],
                title=m["title"],
                source_type=m["source_type"],
                one_line_summary=m["one_line_summary"],
                video_url=m["video_url"],
                total_frames=m["total_frames"],
                keyframes_analyzed=m["keyframes_analyzed"],
                vlm_savings_pct=m["vlm_savings_pct"],
                alert_count=len(alerts),
                created_at=m["created_at"],
            )
            return MissionDetail(mission=info, frames=frames, alerts=alerts, entities=entities)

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
    ) -> list[IndexedFrame]:
        """Search frames via time/zone SQL, FTS5 keyword BM25, semantic cosine, or Reciprocal Rank Fusion."""
        with self._connect() as conn:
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
            if obj_filter.strip():
                clauses.append("LOWER(fe.objects_json) LIKE ?")
                params.append(f"%{obj_filter.strip().lower()}%")

            where_sql = " AND ".join(clauses)
            base_rows = conn.execute(
                f"SELECT fe.* FROM frame_events fe WHERE {where_sql} ORDER BY fe.frame_index ASC, fe.id ASC",
                params,
            ).fetchall()

            if not base_rows:
                return []

            combined_q = " ".join(p for p in [query.strip(), obj_filter.strip()] if p).strip()
            if not combined_q:
                return [self._row_to_frame(r) for r in base_rows[:limit]]

            allowed_ids = {int(r["id"]): r for r in base_rows}

            # 1. FTS5 BM25 ranking
            fts_ranks: dict[int, int] = {}
            fts_expr = _sanitize_fts_query(combined_q)
            if fts_expr:
                fts_rows = conn.execute(
                    """
                    SELECT frame_id, bm25(frames_fts) AS rank_score
                    FROM frames_fts
                    WHERE mission_id = ? AND frames_fts MATCH ?
                    ORDER BY rank_score ASC
                    """,
                    (mission_id, fts_expr),
                ).fetchall()
                rank_idx = 0
                for fr in fts_rows:
                    fid = int(fr["frame_id"])
                    if fid in allowed_ids:
                        rank_idx += 1
                        fts_ranks[fid] = rank_idx

            if mode == "fts":
                ordered_ids = sorted(fts_ranks.keys(), key=lambda fid: fts_ranks[fid])
                return [
                    self._row_to_frame(allowed_ids[fid], score=round(1.0 / fts_ranks[fid], 4))
                    for fid in ordered_ids[:limit]
                ]

            # 2. Vector cosine ranking
            q_vec = compute_text_embedding(combined_q)
            emb_rows = conn.execute(
                "SELECT frame_id, vector FROM frame_embeddings WHERE mission_id = ?",
                (mission_id,),
            ).fetchall()
            sim_scores: list[tuple[int, float]] = []
            for er in emb_rows:
                fid = int(er["frame_id"])
                if fid not in allowed_ids:
                    continue
                vec = np.frombuffer(er["vector"], dtype=np.float32)
                sim = float(np.dot(q_vec, vec))
                sim_scores.append((fid, sim))
            sim_scores.sort(key=lambda x: x[1], reverse=True)
            vec_ranks = {fid: i + 1 for i, (fid, _) in enumerate(sim_scores)}
            sim_map = dict(sim_scores)

            if mode == "semantic":
                return [
                    self._row_to_frame(allowed_ids[fid], score=round(sim_map[fid], 4))
                    for fid, sim in sim_scores[:limit]
                    if sim > 0.05
                ]

            # 3. Hybrid Reciprocal Rank Fusion (RRF)
            rrf_scores: dict[int, float] = {}
            for fid in allowed_ids:
                score = 0.0
                if fid in fts_ranks:
                    score += 1.5 / (20 + fts_ranks[fid])
                if fid in vec_ranks and sim_map.get(fid, 0.0) > 0.08:
                    score += 1.0 / (20 + vec_ranks[fid])
                if score > 0.0:
                    rrf_scores[fid] = round(score, 5)

            ordered = sorted(rrf_scores.keys(), key=lambda fid: rrf_scores[fid], reverse=True)
            return [
                self._row_to_frame(allowed_ids[fid], score=rrf_scores[fid])
                for fid in ordered[:limit]
            ]

    def delete_mission(self, mission_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM missions WHERE id = ?", (mission_id,))
            conn.execute("DELETE FROM frames_fts WHERE mission_id = ?", (mission_id,))
            return cur.rowcount > 0

    @staticmethod
    def now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()
