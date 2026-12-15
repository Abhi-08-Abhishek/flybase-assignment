"""PostgreSQL + GIN full-text + Pinecone vector implementation of the IndexStore contract."""
from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .. import llm
from ..schemas import (
    AlertIncident,
    EntityTrack,
    IndexedFrame,
    MissionDetail,
    MissionInfo,
    SearchMode,
)
from ..vocab import content_terms, required_groups
from .common import (
    MissionDeleted,
    embed_document_text,
    now_iso,
    objects_text_for,
    row_to_frame,
    row_to_mission,
    rrf_fuse,
)
from .pinecone_store import PineconeVectorStore


def _ts_any(terms: list[str]) -> str:
    """Build a PostgreSQL 'simple' tsquery OR-expression matching vocab prefix rules."""
    tokens = [f"{t}:*" if len(t) >= 4 else t for t in terms]
    return "(" + " | ".join(tokens) + ")"


def _norm_clock(value: str) -> str:
    return f"{value}:00" if len(value) == 5 else value


class PostgresIndexStore:
    """PostgreSQL relational + GIN FTS store paired with Pinecone Serverless vector search."""

    def __init__(
        self,
        database_url: str,
        vectors: PineconeVectorStore | None = None,
        schema: str = "public",
        embed_fn: Callable[[list[str], str], list[list[float]]] | None = None,
    ):
        self.database_url = database_url.strip()
        self.vectors = vectors
        self.schema = schema.strip() or "public"
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", self.schema):
            raise ValueError(f"Invalid PostgreSQL schema name: {self.schema!r}")
        self._embed = embed_fn or llm.embed_texts
        self._pool: ConnectionPool | None = (
            ConnectionPool(
                self.database_url,
                min_size=1,
                max_size=10,
                open=False,
                kwargs={"row_factory": dict_row, "options": f"-c search_path={self.schema}"},
            )
            if self.database_url
            else None
        )
        self._init_lock = threading.Lock()
        self._initialized = False

    def _ensure_ready(self) -> None:
        if not self.database_url or self._pool is None:
            raise ValueError("DATABASE_URL is required for PostgresIndexStore")
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            self._pool.open(wait=True)
            with self._pool.connection() as conn:
                with conn.transaction():
                    conn.execute(f"CREATE SCHEMA IF NOT EXISTS {self.schema}")
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS missions (
                            id TEXT PRIMARY KEY,
                            title TEXT NOT NULL,
                            source_type TEXT NOT NULL,
                            one_line_summary TEXT NOT NULL,
                            video_url TEXT,
                            total_frames INTEGER NOT NULL DEFAULT 0,
                            keyframes_analyzed INTEGER NOT NULL DEFAULT 0,
                            vlm_savings_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                            created_at TEXT NOT NULL,
                            status TEXT NOT NULL DEFAULT 'ready',
                            status_detail TEXT NOT NULL DEFAULT '',
                            expected_frames INTEGER NOT NULL DEFAULT 0
                        );

                        CREATE TABLE IF NOT EXISTS frame_events (
                            id BIGSERIAL PRIMARY KEY,
                            mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                            frame_index INTEGER NOT NULL,
                            timestamp_sec INTEGER NOT NULL,
                            clock_time TEXT NOT NULL,
                            zone TEXT NOT NULL,
                            lat DOUBLE PRECISION NOT NULL,
                            lon DOUBLE PRECISION NOT NULL,
                            altitude_m DOUBLE PRECISION NOT NULL,
                            battery_pct INTEGER NOT NULL,
                            drone_mode TEXT NOT NULL,
                            caption TEXT NOT NULL,
                            log_line TEXT NOT NULL,
                            activity TEXT NOT NULL,
                            objects_json JSONB NOT NULL,
                            hazards_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                            image_url TEXT,
                            motion_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                            is_keyframe BOOLEAN NOT NULL DEFAULT TRUE,
                            analyzer_mode TEXT NOT NULL DEFAULT 'cached',
                            objects_text TEXT NOT NULL DEFAULT '',
                            objects_tsv TSVECTOR NOT NULL,
                            search_tsv TSVECTOR NOT NULL
                        );

                        CREATE INDEX IF NOT EXISTS idx_pg_frames_mission_time
                            ON frame_events(mission_id, timestamp_sec);
                        CREATE INDEX IF NOT EXISTS idx_pg_frames_mission_zone
                            ON frame_events(mission_id, zone);
                        CREATE INDEX IF NOT EXISTS idx_pg_frames_objects_tsv
                            ON frame_events USING GIN (objects_tsv);
                        CREATE INDEX IF NOT EXISTS idx_pg_frames_search_tsv
                            ON frame_events USING GIN (search_tsv);

                        CREATE TABLE IF NOT EXISTS tracker_snapshots (
                            mission_id TEXT PRIMARY KEY REFERENCES missions(id) ON DELETE CASCADE,
                            state_json JSONB NOT NULL
                        );

                        CREATE TABLE IF NOT EXISTS entity_tracks (
                            id BIGSERIAL PRIMARY KEY,
                            mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                            canonical_key TEXT NOT NULL,
                            display_label TEXT NOT NULL,
                            category TEXT NOT NULL,
                            seen_count INTEGER NOT NULL,
                            first_seen TEXT NOT NULL,
                            last_seen TEXT NOT NULL,
                            zones_json JSONB NOT NULL,
                            ref TEXT NOT NULL DEFAULT '',
                            max_count INTEGER NOT NULL DEFAULT 1
                        );

                        CREATE TABLE IF NOT EXISTS alert_incidents (
                            id BIGSERIAL PRIMARY KEY,
                            mission_id TEXT NOT NULL REFERENCES missions(id) ON DELETE CASCADE,
                            frame_id BIGINT NOT NULL REFERENCES frame_events(id) ON DELETE CASCADE,
                            clock_time TEXT NOT NULL,
                            zone TEXT NOT NULL,
                            severity TEXT NOT NULL,
                            rule_id TEXT NOT NULL,
                            title TEXT NOT NULL,
                            recommendation TEXT NOT NULL
                        );

                        CREATE INDEX IF NOT EXISTS idx_pg_alerts_mission ON alert_incidents(mission_id);
                        CREATE INDEX IF NOT EXISTS idx_pg_entities_mission ON entity_tracks(mission_id);
                        """
                    )
            self._initialized = True

    @contextmanager
    def _connect(self) -> Iterator[psycopg.Connection]:
        self._ensure_ready()
        assert self._pool is not None
        with self._pool.connection() as conn:
            yield conn

    def _embed_for_frames(self, frames: list[IndexedFrame]) -> list[list[float]]:
        if not frames or self.vectors is None:
            return []
        return self._embed([embed_document_text(f) for f in frames], "RETRIEVAL_DOCUMENT")

    def _sync_vectors(self, mission_id: str, frames: list[IndexedFrame], ids: dict[int, int], embeddings: list[list[float]]) -> None:
        if not frames or self.vectors is None:
            return
        payload = [
            {
                "id": str(ids[f.id]),
                "values": vec,
                "metadata": {
                    "zone": f.zone,
                    "timestamp_sec": int(f.timestamp_sec),
                    "objects_text": objects_text_for(f),
                },
            }
            for f, vec in zip(frames, embeddings)
        ]
        self.vectors.upsert_frames(mission_id, payload)

    def _write_block(
        self,
        conn: psycopg.Connection,
        mission_id: str,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict | None,
    ) -> tuple[dict[int, int], list[AlertIncident]]:
        ids: dict[int, int] = {}
        if frames:
            row_sql = (
                "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, "
                "%s, %s, %s, %s, %s, to_tsvector('simple', %s), to_tsvector('simple', %s))"
            )
            frame_params: list[Any] = []
            for f in frames:
                zone_words = f.zone.replace("_", " ")
                obj_text = objects_text_for(f)
                search_text = f"{f.caption} {f.log_line} {obj_text} {zone_words}".strip()
                frame_params.extend((
                    mission_id, f.frame_index, f.timestamp_sec, f.clock_time, f.zone,
                    f.lat, f.lon, f.altitude_m, f.battery_pct, f.drone_mode, f.caption, f.log_line,
                    f.activity, json.dumps([o.model_dump() for o in f.objects]), json.dumps(f.hazards),
                    f.image_url, f.motion_score, bool(f.is_keyframe), f.analyzer_mode,
                    obj_text, obj_text, search_text,
                ))
            inserted = conn.execute(
                f"""
                INSERT INTO frame_events (
                    mission_id, frame_index, timestamp_sec, clock_time, zone,
                    lat, lon, altitude_m, battery_pct, drone_mode, caption, log_line,
                    activity, objects_json, hazards_json, image_url, motion_score,
                    is_keyframe, analyzer_mode, objects_text, objects_tsv, search_tsv
                ) VALUES {", ".join([row_sql] * len(frames))} RETURNING id
                """,
                frame_params,
            ).fetchall()
            for f, row in zip(frames, inserted):
                ids[f.id] = int(row["id"])

        conn.execute("DELETE FROM entity_tracks WHERE mission_id = %s", (mission_id,))
        if entities:
            ent_sql = "(%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s)"
            ent_params: list[Any] = []
            for e in entities:
                ent_params.extend((
                    mission_id, e.canonical_key, e.display_label, e.category,
                    e.seen_count, e.first_seen, e.last_seen, json.dumps(e.zones_visited),
                    e.ref, e.max_count,
                ))
            conn.execute(
                f"""
                INSERT INTO entity_tracks (
                    mission_id, canonical_key, display_label, category,
                    seen_count, first_seen, last_seen, zones_json, ref, max_count
                ) VALUES {", ".join([ent_sql] * len(entities))}
                """,
                ent_params,
            )

        saved_alerts: list[AlertIncident] = []
        if alerts:
            al_sql = "(%s, %s, %s, %s, %s, %s, %s, %s)"
            al_params: list[Any] = []
            mapped_fids: list[int] = []
            for a in alerts:
                frame_id = ids[a.frame_id]
                mapped_fids.append(frame_id)
                al_params.extend((mission_id, frame_id, a.clock_time, a.zone, a.severity, a.rule_id, a.title, a.recommendation))
            inserted_alerts = conn.execute(
                f"""
                INSERT INTO alert_incidents (
                    mission_id, frame_id, clock_time, zone, severity, rule_id, title, recommendation
                ) VALUES {", ".join([al_sql] * len(alerts))} RETURNING id
                """,
                al_params,
            ).fetchall()
            for a, fid, arow in zip(alerts, mapped_fids, inserted_alerts):
                saved_alerts.append(a.model_copy(update={"id": int(arow["id"]), "frame_id": fid}))

        if tracker_snapshot is not None:
            conn.execute(
                """
                INSERT INTO tracker_snapshots (mission_id, state_json)
                VALUES (%s, %s::jsonb)
                ON CONFLICT (mission_id) DO UPDATE SET state_json = EXCLUDED.state_json
                """,
                (mission_id, json.dumps(tracker_snapshot)),
            )
        return ids, saved_alerts

    def save_mission(
        self,
        mission: MissionInfo,
        frames: list[IndexedFrame],
        alerts: list[AlertIncident],
        entities: list[EntityTrack],
        tracker_snapshot: dict | None = None,
    ) -> MissionDetail:
        embeddings = self._embed_for_frames(frames)
        with self._connect() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM missions WHERE id = %s", (mission.id,))
                conn.execute(
                    """
                    INSERT INTO missions (
                        id, title, source_type, one_line_summary, video_url,
                        total_frames, keyframes_analyzed, vlm_savings_pct,
                        created_at, status, status_detail, expected_frames
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        mission.id, mission.title, mission.source_type, mission.one_line_summary,
                        mission.video_url, mission.total_frames, mission.keyframes_analyzed,
                        mission.vlm_savings_pct, mission.created_at, mission.status,
                        mission.status_detail, mission.expected_frames,
                    ),
                )
                ids, _ = self._write_block(conn, mission.id, frames, alerts, entities, tracker_snapshot)
        if self.vectors is not None:
            self.vectors.delete_mission(mission.id)
            self._sync_vectors(mission.id, frames, ids, embeddings)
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
        embeddings = self._embed_for_frames(frames)
        with self._connect() as conn:
            with conn.transaction():
                cur = conn.execute("UPDATE missions SET id = id WHERE id = %s", (mission_id,))
                if cur.rowcount == 0:
                    raise MissionDeleted(mission_id)
                ids, saved_alerts = self._write_block(conn, mission_id, frames, alerts, entities, tracker_snapshot)
                conn.execute(
                    """
                    UPDATE missions SET
                        total_frames = (SELECT COUNT(*) FROM frame_events WHERE mission_id = %(id)s),
                        keyframes_analyzed = (SELECT COALESCE(SUM(CASE WHEN is_keyframe THEN 1 ELSE 0 END), 0) FROM frame_events WHERE mission_id = %(id)s),
                        vlm_savings_pct = (
                            SELECT ROUND((100.0 * COUNT(*) FILTER (WHERE NOT is_keyframe) / NULLIF(COUNT(*), 0))::numeric, 1)::double precision
                            FROM frame_events WHERE mission_id = %(id)s
                        ),
                        one_line_summary = COALESCE(%(summary)s, one_line_summary)
                    WHERE id = %(id)s
                    """,
                    {"id": mission_id, "summary": summary},
                )
        self._sync_vectors(mission_id, frames, ids, embeddings)
        return [f.model_copy(update={"id": ids[f.id]}) for f in frames], saved_alerts

    def finish_mission(self, mission_id: str, summary: str, recommendations: dict[int, str]) -> None:
        with self._connect() as conn:
            with conn.transaction():
                updated = conn.execute(
                    "UPDATE missions SET status = 'ready', one_line_summary = %s WHERE id = %s",
                    (summary, mission_id),
                )
                if updated.rowcount == 0:
                    raise MissionDeleted(mission_id)
                for alert_id, text in recommendations.items():
                    conn.execute(
                        "UPDATE alert_incidents SET recommendation = %s WHERE id = %s",
                        (text, alert_id),
                    )

    def fail_mission(self, mission_id: str, reason: str) -> None:
        with self._connect() as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE missions SET status = 'failed', status_detail = %s WHERE id = %s",
                    (reason, mission_id),
                )

    def fail_interrupted(self) -> None:
        with self._connect() as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE missions SET status = 'failed', status_detail = 'Interrupted by a restart. Please upload the video again.' WHERE status = 'processing'"
                )

    def list_missions(self) -> list[MissionInfo]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.*, COUNT(a.id)::integer AS alert_count
                FROM missions m
                LEFT JOIN alert_incidents a ON a.mission_id = m.id
                GROUP BY m.id
                ORDER BY m.created_at DESC
                """
            ).fetchall()
            return [row_to_mission(r) for r in rows]

    def get_mission_detail(self, mission_id: str) -> MissionDetail | None:
        with self._connect() as conn:
            m = conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*)::integer FROM alert_incidents WHERE mission_id = m.id) AS alert_count
                FROM missions m WHERE m.id = %s
                """,
                (mission_id,),
            ).fetchone()
            if m is None:
                return None
            frame_rows = conn.execute(
                "SELECT * FROM frame_events WHERE mission_id = %s ORDER BY frame_index ASC, id ASC",
                (mission_id,),
            ).fetchall()
            alert_rows = conn.execute(
                "SELECT * FROM alert_incidents WHERE mission_id = %s ORDER BY id DESC",
                (mission_id,),
            ).fetchall()
            entity_rows = conn.execute(
                "SELECT * FROM entity_tracks WHERE mission_id = %s ORDER BY seen_count DESC, first_seen ASC",
                (mission_id,),
            ).fetchall()

        frames = [row_to_frame(r) for r in frame_rows]
        alerts = [AlertIncident(**dict(r)) for r in alert_rows]
        entities = [
            EntityTrack(
                **{k: v for k, v in dict(r).items() if k != "zones_json"},
                zones_visited=json.loads(r["zones_json"]) if isinstance(r["zones_json"], str) else list(r["zones_json"]),
            )
            for r in entity_rows
        ]
        return MissionDetail(mission=row_to_mission(m), frames=frames, alerts=alerts, entities=entities)

    def has_mission(self, mission_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute("SELECT 1 FROM missions WHERE id = %s", (mission_id,)).fetchone() is not None

    def get_tracker_snapshot(self, mission_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT state_json FROM tracker_snapshots WHERE mission_id = %s",
                (mission_id,),
            ).fetchone()
            if not row:
                return None
            raw = row["state_json"]
            return json.loads(raw) if isinstance(raw, str) else raw

    def _build_where(
        self,
        mission_id: str,
        zone_filter: str,
        start_sec: int | None,
        end_sec: int | None,
        clock_window: tuple[str, str] | None,
        obj_filter: str,
    ) -> tuple[str, list[Any], dict[str, Any]]:
        clauses = ["mission_id = %s"]
        params: list[Any] = [mission_id]
        pc_filter: dict[str, Any] = {}
        if zone_filter.strip():
            zone_norm = zone_filter.strip()
            clauses.append("LOWER(zone) = LOWER(%s)")
            params.append(zone_norm)
            pc_filter["zone"] = {"$eq": zone_norm.lower()}
        if start_sec is not None:
            clauses.append("timestamp_sec >= %s")
            params.append(start_sec)
            pc_filter.setdefault("timestamp_sec", {})["$gte"] = start_sec
        if end_sec is not None:
            clauses.append("timestamp_sec <= %s")
            params.append(end_sec)
            pc_filter.setdefault("timestamp_sec", {})["$lte"] = end_sec
        if clock_window:
            start_c, end_c = _norm_clock(clock_window[0]), _norm_clock(clock_window[1])
            norm_expr = "CASE WHEN length(clock_time) = 5 THEN clock_time || ':00' ELSE clock_time END"
            if start_c <= end_c:
                clauses.append(f"({norm_expr} >= %s AND {norm_expr} <= %s)")
            else:
                clauses.append(f"({norm_expr} >= %s OR {norm_expr} <= %s)")
            params.extend([start_c, end_c])
        if object_terms := content_terms(obj_filter):
            obj_tsq = " & ".join(_ts_any([t]) for t in object_terms)
            clauses.append("objects_tsv @@ to_tsquery('simple', %s)")
            params.append(obj_tsq)
        return " AND ".join(clauses), params, pc_filter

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
        where_sql, params, pc_filter = self._build_where(
            mission_id, zone_filter, start_sec, end_sec, clock_window, obj_filter,
        )
        terms = content_terms(query)
        if not terms:
            with self._connect() as conn:
                rows = conn.execute(
                    f"SELECT * FROM frame_events WHERE {where_sql} ORDER BY frame_index ASC, id ASC LIMIT %s",
                    [*params, limit],
                ).fetchall()
            return [row_to_frame(r) for r in rows]

        if mode == "semantic":
            if self.vectors is None:
                raise RuntimeError("Pinecone vector store is required for semantic search")
            q_vec = self._embed([" ".join(terms)], "RETRIEVAL_QUERY")[0]
            scores = self.vectors.query_frames(mission_id, q_vec, top_k=max(limit * 4, 100), metadata_filter=pc_filter or None)
            kept_ids = [fid for fid, sc in scores.items() if sc >= 0.15]
            if not kept_ids:
                return []
            with self._connect() as conn:
                rows = conn.execute(
                    f"SELECT * FROM frame_events WHERE {where_sql} AND id = ANY(%s)",
                    [*params, kept_ids],
                ).fetchall()
            ordered = sorted(rows, key=lambda r: (-scores[int(r["id"])], int(r["id"])))
            return [row_to_frame(r, score=round(scores[int(r["id"])], 4)) for r in ordered[:limit]]

        fts_clauses = [where_sql]
        fts_params = list(params)
        if groups := required_groups(terms):
            fts_clauses.append("objects_tsv @@ to_tsquery('simple', %s)")
            fts_params.append(" & ".join(_ts_any(g) for g in groups))
        search_tsq = _ts_any(terms)
        fts_clauses.append("search_tsv @@ to_tsquery('simple', %s)")
        fts_params.append(search_tsq)

        with self._connect() as conn:
            fts_rows = conn.execute(
                f"""
                SELECT *, ts_rank_cd(search_tsv, to_tsquery('simple', %s)) AS _rank
                FROM frame_events
                WHERE {' AND '.join(fts_clauses)}
                ORDER BY _rank DESC, id ASC
                """,
                [search_tsq, *fts_params],
            ).fetchall()

        cleaned_rows = [{k: v for k, v in r.items() if k != "_rank"} for r in fts_rows]
        if mode == "fts" or not cleaned_rows:
            return [row_to_frame(r, score=round(1 / (rank + 1), 4)) for rank, r in enumerate(cleaned_rows[:limit])]

        if self.vectors is None:
            raise RuntimeError("Pinecone vector store is required for hybrid search")
        q_vec = self._embed([" ".join(terms)], "RETRIEVAL_QUERY")[0]
        scores = self.vectors.query_frames(
            mission_id,
            q_vec,
            top_k=max(len(cleaned_rows) * 2, 100),
            metadata_filter=pc_filter or None,
        )
        by_id = {int(r["id"]): r for r in cleaned_rows}
        fused = rrf_fuse([int(r["id"]) for r in cleaned_rows], scores, limit)
        return [row_to_frame(by_id[fid], score=sc) for fid, sc in fused]

    def delete_mission(self, mission_id: str) -> bool:
        with self._connect() as conn:
            with conn.transaction():
                cur = conn.execute("DELETE FROM missions WHERE id = %s", (mission_id,))
                deleted = cur.rowcount > 0
        if deleted and self.vectors is not None:
            self.vectors.delete_mission(mission_id)
        return deleted

    def close(self) -> None:
        with self._init_lock:
            if self._initialized and self._pool is not None:
                self._pool.close()
                self._initialized = False

    @staticmethod
    def now_iso() -> str:
        return now_iso()
