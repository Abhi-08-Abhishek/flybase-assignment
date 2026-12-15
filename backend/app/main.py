from __future__ import annotations

import asyncio
import json
import shutil
import uuid
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import jobs
from .agent.qa import answer_mission_question
from .config import settings
from .index.store import SecurityIndexStore
from .pipeline.alerts import build_alerts_for_frame
from .pipeline.analyzer import parse_text_heuristically
from .pipeline.briefing import factual_summary
from .pipeline.sampler import sample_video_keyframes
from .pipeline.tracker import TemporalEntityTracker
from .site import ZONES, Zone
from .time_utils import clock_to_seconds
from .schemas import (
    ClockTime,
    ExperimentsPayload,
    FramePacket,
    IndexedFrame,
    InjectEventRequest,
    InjectEventResponse,
    MissionDetail,
    MissionInfo,
    QARequest,
    QAResponse,
    SearchMode,
    SearchResponse,
    TelemetryPacket,
)


store = SecurityIndexStore(settings.resolved_db_path)
injection_lock = threading.Lock()
decode_lock = threading.Lock()  # Large videos need a lot of memory: decode one at a time.


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.resolved_missions_dir.mkdir(parents=True, exist_ok=True)
    from .demo import ensure_demo_missions
    await asyncio.to_thread(store.fail_interrupted)
    await asyncio.to_thread(ensure_demo_missions, store)
    yield


app = FastAPI(
    title="FlytBase Drone Security Analyst API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def refuse_large_upload(request: Request, call_next):
    """Check the announced size first, so a huge file is not received just to be refused."""
    size = request.headers.get("content-length", "")
    if request.url.path == "/api/missions/upload" and size.isdigit() and int(size) > (settings.max_upload_mb + 2) * 1024 * 1024:
        return JSONResponse({"detail": f"Video must be at most {settings.max_upload_mb} MB."}, status_code=413)
    return await call_next(request)


# Ensure media directory exists before StaticFiles mount
settings.resolved_missions_dir.mkdir(parents=True, exist_ok=True)
if settings.resolved_db_path.resolve().is_relative_to(settings.resolved_missions_dir.resolve()):
    raise RuntimeError("DB_PATH must be outside the publicly served MISSIONS_DIR.")
app.mount(
    "/media/missions",
    StaticFiles(directory=str(settings.resolved_missions_dir)),
    name="media",
)


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "vlm_configured": bool(settings.gemini_api_key.strip()),
        "vlm_model": settings.gemini_vlm_model,
        "missions_count": len(store.list_missions()),
        "storage_mode": "ephemeral" if str(settings.resolved_db_path).startswith("/tmp/") else "local_disk",
        "max_upload_mb": settings.max_upload_mb,
        "max_video_seconds": settings.max_video_seconds,
    }


@app.get("/api/site", response_model=list[Zone])
def site() -> list[Zone]:
    return list(ZONES.values())


@app.get("/api/missions", response_model=list[MissionInfo])
def list_missions() -> list[MissionInfo]:
    return store.list_missions()


@app.get("/api/missions/{mission_id}", response_model=MissionDetail)
def get_mission(mission_id: str) -> MissionDetail:
    detail = store.get_mission_detail(mission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return detail


@app.post("/api/missions/simulator", response_model=MissionDetail)
def create_simulator_mission(title: str = Query("My simulated patrol", min_length=1, max_length=200)) -> MissionDetail:
    mission_id = f"sim_{uuid.uuid4().hex[:8]}"
    return store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title=title,
            source_type="simulator",
            one_line_summary="No events yet. Use Simulate event to describe what the camera sees.",
            video_url=None,
            total_frames=0,
            keyframes_analyzed=0,
            vlm_savings_pct=0.0,
            alert_count=0,
            created_at=store.now_iso(),
        ),
        frames=[],
        alerts=[],
        entities=[],
    )


def _make_room_for_upload() -> None:
    """Delete the oldest finished uploads when the server keeps a limited number."""
    if settings.max_stored_uploads <= 0:
        return
    finished = [m for m in store.list_missions() if m.id.startswith("upload_") and m.status != "processing"]
    finished.sort(key=lambda m: m.created_at, reverse=True)
    for mission in finished[settings.max_stored_uploads - 1:]:
        delete_mission(mission.id)


@app.delete("/api/missions/{mission_id}")
def delete_mission(mission_id: str) -> dict[str, str]:
    if mission_id.startswith("demo_"):
        raise HTTPException(status_code=403, detail="The sample mission is read-only.")
    if not store.delete_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    shutil.rmtree(settings.resolved_missions_dir / mission_id, ignore_errors=True)
    return {"status": "deleted", "mission_id": mission_id}


@app.post("/api/missions/upload", response_model=MissionDetail, status_code=202)
def upload_mission(
    video: UploadFile = File(...),
    title: str = Form("Uploaded Drone Patrol", min_length=1, max_length=200),
    telemetry_json: str = Form("", max_length=1000000),
) -> MissionDetail:
    mission_id = f"upload_{uuid.uuid4().hex[:8]}"
    mdir = settings.resolved_missions_dir / mission_id
    telemetry_series: list[TelemetryPacket] = []
    if telemetry_json.strip():
        try:
            raw_list = json.loads(telemetry_json)
            if not isinstance(raw_list, list):
                raise ValueError("Expected a JSON array of telemetry packets")
            telemetry_series = [TelemetryPacket.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid telemetry JSON: {exc}") from exc
    if not jobs.reserve():
        raise HTTPException(status_code=429, detail="Two videos are already being analysed. Please try again in a minute.")
    video_path = mdir / "patrol.mp4"
    try:
        _make_room_for_upload()
        mdir.mkdir(parents=True, exist_ok=True)
        # FastAPI runs this synchronous endpoint in its worker pool; never block the event loop.
        size = 0
        with video_path.open("wb") as output:
            while chunk := video.file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(status_code=413, detail=f"Video must be at most {settings.max_upload_mb} MB.")
                output.write(chunk)
        with decode_lock:
            packets, stats = sample_video_keyframes(
                video_path=video_path,
                mission_id=mission_id,
                telemetry_series=telemetry_series,
                frames_out_dir=mdir / "frames",
                motion_threshold=settings.motion_threshold,
                heartbeat_sec=settings.heartbeat_sec,
                max_seconds=settings.max_video_seconds,
                min_gap_sec=settings.min_keyframe_gap_sec,
            )
        if not packets:
            raise ValueError("Uploaded video yielded 0 readable frames")
        detail = store.save_mission(
            MissionInfo(
                id=mission_id, title=title, source_type="video", one_line_summary="Analysis in progress.",
                video_url=f"/media/missions/{mission_id}/patrol.mp4", created_at=store.now_iso(),
                status="processing", expected_frames=stats.total_frames,
            ), [], [], [],
        )
        jobs.start(store, mission_id, title, packets, mdir)
        return detail
    except Exception as exc:
        jobs.release()
        # The target is a generated child of the configured mission directory.
        assert mdir.resolve().parent == settings.resolved_missions_dir.resolve()
        shutil.rmtree(mdir, ignore_errors=True)
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise
    finally:
        video.file.close()


@app.post("/api/missions/{mission_id}/inject", response_model=InjectEventResponse)
def inject_event(mission_id: str, req: InjectEventRequest) -> InjectEventResponse:
    # Serialize read/update/write in the single-process prototype.
    with injection_lock:
        return _inject_event(mission_id, req)


def _inject_event(mission_id: str, req: InjectEventRequest) -> InjectEventResponse:
    if mission_id.startswith("demo_"):
        raise HTTPException(status_code=403, detail="The sample mission is read-only; start a simulator session to inject events.")
    detail = store.get_mission_detail(mission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    if detail.mission.status == "processing":
        raise HTTPException(status_code=409, detail="Wait until the video analysis has finished before adding events.")

    next_index = (detail.frames[-1].frame_index + 1) if detail.frames else 0
    next_sec = 0
    if detail.frames:
        # Follow the typed clock when it moves forward (also past midnight); otherwise assume 15 seconds.
        last = detail.frames[-1]
        forward = (clock_to_seconds(req.clock_time) - clock_to_seconds(last.clock_time)) % 86400
        next_sec = last.timestamp_sec + (forward if 0 < forward <= 18 * 3600 else 15)
    telemetry = TelemetryPacket(
        timestamp_sec=next_sec,
        clock_time=req.clock_time,
        zone=req.zone,
        altitude_m=req.altitude_m,
        battery_pct=req.battery_pct,
        drone_mode=req.drone_mode,
    )
    packet = FramePacket(
        frame_index=next_index,
        mission_id=mission_id,
        telemetry=telemetry,
        raw_text=req.frame_description,
        motion_score=0.32,
        is_keyframe=True,
    )
    analysis = parse_text_heuristically(packet)

    snapshot = store.get_tracker_snapshot(mission_id)
    tracker = TemporalEntityTracker.from_snapshot(mission_id, snapshot) if snapshot else TemporalEntityTracker(mission_id=mission_id)
    repeat_counts, dwell_sec = tracker.update(
        next_index, telemetry, analysis.objects, behavior=analysis.person_behavior, movement=analysis.activity,
    )
    updated_entities = tracker.get_tracks()

    new_frame_draft = IndexedFrame(
        id=0,
        mission_id=mission_id,
        frame_index=next_index,
        timestamp_sec=next_sec,
        clock_time=telemetry.clock_time,
        zone=telemetry.zone,
        lat=telemetry.lat,
        lon=telemetry.lon,
        altitude_m=telemetry.altitude_m,
        battery_pct=telemetry.battery_pct,
        drone_mode=telemetry.drone_mode,
        caption=analysis.caption,
        log_line=analysis.log_line,
        activity=analysis.activity,
        objects=analysis.objects,
        hazards=analysis.hazards,
        image_url=None,
        motion_score=0.32,
        is_keyframe=True,
        analyzer_mode=analysis.analyzer_mode,
    )
    new_alerts = build_alerts_for_frame(
        mission_id=mission_id,
        frame_id=0,
        telemetry=telemetry,
        analysis=analysis,
        repeat_counts=repeat_counts,
        dwell_sec=dwell_sec,
    )
    new_alerts = tracker.new_incidents(new_alerts)
    updated_summary = factual_summary(
        detail.mission.title,
        [*detail.frames, new_frame_draft],
        updated_entities,
        [*detail.alerts, *new_alerts],
    )

    (saved_frame,), saved_alerts = store.append_frames(
        mission_id, [new_frame_draft], new_alerts, updated_entities, tracker.snapshot(), summary=updated_summary,
    )
    return InjectEventResponse(
        frame=saved_frame,
        alerts=saved_alerts,
        entities=updated_entities,
        one_line_summary=updated_summary,
    )


@app.get("/api/missions/{mission_id}/stream")
async def stream_mission(mission_id: str, delay_ms: int = Query(220, ge=0, le=2000)) -> StreamingResponse:
    detail = store.get_mission_detail(mission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Mission not found")

    alerts_by_frame: dict[int, list[dict]] = {}
    for a in detail.alerts:
        alerts_by_frame.setdefault(a.frame_id, []).append(a.model_dump())

    async def event_generator() -> AsyncGenerator[str, None]:
        yield f"event: mission_start\ndata: {json.dumps(detail.mission.model_dump())}\n\n"
        for frame in detail.frames:
            payload = {
                "frame": frame.model_dump(),
                "alerts": alerts_by_frame.get(frame.id, []),
            }
            yield f"event: frame_event\ndata: {json.dumps(payload)}\n\n"
            if delay_ms > 0:
                await asyncio.sleep(delay_ms / 1000.0)
        yield f"event: mission_complete\ndata: {json.dumps({'summary': detail.mission.one_line_summary})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/missions/{mission_id}/search", response_model=SearchResponse)
def search_mission(
    mission_id: str,
    q: str = "",
    object_tag: str = "",
    zone: str = "",
    start_sec: int | None = Query(None, ge=0),
    end_sec: int | None = Query(None, ge=0),
    from_clock: ClockTime | None = None,
    to_clock: ClockTime | None = None,
    mode: SearchMode = "hybrid",
    limit: int = Query(50, ge=1, le=200),
) -> SearchResponse:
    if not store.has_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    if start_sec is not None and end_sec is not None and start_sec > end_sec:
        raise HTTPException(status_code=400, detail="Start second must not exceed end second.")
    window = None
    if from_clock or to_clock:
        last = to_clock or "23:59:59"
        window = (from_clock or "00:00", f"{last}:59" if len(last) == 5 else last)
    results = store.search_frames(
        mission_id=mission_id,
        query=q,
        obj_filter=object_tag,
        zone_filter=zone,
        start_sec=start_sec,
        end_sec=end_sec,
        mode=mode,
        limit=limit,
        clock_window=window,
    )
    return SearchResponse(query=q or object_tag, mode=mode, total=len(results), results=results)


@app.post("/api/missions/{mission_id}/qa", response_model=QAResponse)
def ask_qa(mission_id: str, req: QARequest) -> QAResponse:
    if not store.has_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    return answer_mission_question(
        store=store,
        mission_id=mission_id,
        question=req.question,
        history=req.history,
    )


@app.get("/api/experiments", response_model=ExperimentsPayload)
def get_experiments() -> ExperimentsPayload:
    from experiments.run_benchmarks import load_or_run_benchmarks

    return load_or_run_benchmarks(store)


class _Pages(StaticFiles):
    """Browsers must re-check pages after a deploy; hashed scripts and styles can stay cached."""

    def file_response(self, full_path, *args, **kwargs):
        response = super().file_response(full_path, *args, **kwargs)
        if str(full_path).endswith(".html"):
            response.headers["Cache-Control"] = "no-cache"
        return response


# Optional single-container Next.js static export mount (if built to frontend/out)
frontend_dir = settings.resolved_frontend_dir
if frontend_dir.exists() and (frontend_dir / "index.html").exists():
    app.mount("/", _Pages(directory=str(frontend_dir), html=True), name="frontend")
