from __future__ import annotations

import asyncio
import json
import logging
import shutil
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import jobs
from .agent.qa import AnswerUnavailable, answer_mission_question
from .config import BACKEND_ROOT, settings
from .index import IndexStore, VectorsUnavailable, create_store
from .pipeline.alerts import build_alerts_for_frame
from .pipeline.analyzer import parse_text_heuristically
from .pipeline.briefing import factual_summary
from .pipeline.runner import to_indexed_frame
from .pipeline.sampler import sample_video_keyframes
from .pipeline.tracker import TemporalEntityTracker
from .rules import describe_rules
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
from .site import ZONES, Zone
from .time_utils import clock_to_seconds


logger = logging.getLogger(__name__)
store: IndexStore = create_store()
injection_lock = threading.Lock()
retry_lock = threading.Lock()
decode_lock = threading.Lock()  # Large videos need a lot of memory: decode one at a time.


async def _send_missing_vectors() -> None:
    """Send frames that Pinecone missed, for example during an outage. Runs at startup and every five minutes."""
    while True:
        try:
            if sent := await asyncio.to_thread(store.sync_pending_vectors):
                logger.info("Sent %d missing frame vector(s) to Pinecone", sent)
        except Exception:
            logger.exception("Sending missing vectors failed; trying again later")
        await asyncio.sleep(300)


def _remove_old_samples() -> None:
    """Older versions stored sample patrols. The app now shows only what users add."""
    for mission in store.list_missions():
        if mission.id.startswith("demo_"):
            delete_mission(mission.id)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.resolved_missions_dir.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(store.fail_interrupted)
    await asyncio.to_thread(_remove_old_samples)
    sender = asyncio.create_task(_send_missing_vectors())
    try:
        yield
    finally:
        sender.cancel()
        store.close()


app = FastAPI(
    title="FlytBase Drone Security Analyst API",
    version="1.0.0",
    lifespan=lifespan,
)

class _CompressText(GZipMiddleware):
    """Compress pages and JSON. Videos and images are already compressed, and videos need byte ranges."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/media/"):
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


app.add_middleware(_CompressText, minimum_size=1000, compresslevel=6)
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
        "embed_model": settings.pinecone_embed_model,
        "missions_count": len(store.list_missions()),
        "storage_mode": "postgres+pinecone",
        "frames_waiting_for_vectors": store.count_pending_vectors(),
        "media_ephemeral": str(settings.resolved_missions_dir).startswith("/tmp/"),
        "max_upload_mb": settings.max_upload_mb,
        "max_video_seconds": settings.max_video_seconds,
    }


@app.get("/api/site", response_model=list[Zone])
def site() -> list[Zone]:
    return list(ZONES.values())


@app.get("/api/rules")
def alert_rules() -> list[dict[str, str]]:
    return describe_rules()


@app.get("/api/missions", response_model=list[MissionInfo])
def list_missions() -> list[MissionInfo]:
    return store.list_missions()


def _without_lost_media(mission_id: str, frames: list[IndexedFrame]) -> list[IndexedFrame]:
    """The database outlives files on a server with temporary storage: do not link to images that are gone."""
    if (settings.resolved_missions_dir / mission_id).is_dir():
        return frames
    return [f.model_copy(update={"image_url": None}) for f in frames]


def _load_mission(mission_id: str) -> MissionDetail | None:
    detail = store.get_mission_detail(mission_id)
    if detail and detail.mission.video_url and not (settings.resolved_missions_dir / mission_id).is_dir():
        detail.mission.video_url = None
        detail.frames = _without_lost_media(mission_id, detail.frames)
    return detail


@app.get("/api/missions/{mission_id}", response_model=MissionDetail)
def get_mission(mission_id: str) -> MissionDetail:
    detail = _load_mission(mission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return detail


@app.post("/api/missions/simulator", response_model=MissionDetail)
def create_simulator_mission(title: str = Query("My typed events", min_length=1, max_length=200)) -> MissionDetail:
    mission_id = f"sim_{uuid.uuid4().hex[:8]}"
    return store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title=title,
            source_type="simulator",
            one_line_summary="No events yet. Use Simulate event to describe what the camera sees.",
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
    if not store.delete_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    shutil.rmtree(settings.resolved_missions_dir / mission_id, ignore_errors=True)
    return {"status": "deleted", "mission_id": mission_id}


def _finished_mission(mission_id: str) -> tuple[MissionDetail, TemporalEntityTracker]:
    detail = get_mission(mission_id)
    if detail.mission.status == "processing":
        raise HTTPException(status_code=409, detail="Wait until the video analysis has finished.")
    return detail, TemporalEntityTracker.from_snapshot(mission_id, store.get_tracker_snapshot(mission_id) or {})


@app.delete("/api/missions/{mission_id}/alerts/{alert_id}", response_model=MissionDetail)
def remove_alert(mission_id: str, alert_id: int) -> MissionDetail:
    """Remove an alert the operator does not need. The log stays."""
    with injection_lock:
        detail, tracker = _finished_mission(mission_id)
        alert = next((a for a in detail.alerts if a.id == alert_id), None)
        if alert is None:
            raise HTTPException(status_code=404, detail="This alert was already removed.")
        tracker.forget_alert(alert)
        left = [a for a in detail.alerts if a.id != alert_id]
        store.remove_alert(mission_id, alert_id, tracker.snapshot(), factual_summary(detail.mission.title, detail.frames, detail.entities, left))
        return get_mission(mission_id)


@app.delete("/api/missions/{mission_id}/objects/{ref}", response_model=MissionDetail)
def remove_object(mission_id: str, ref: str) -> MissionDetail:
    """Remove a wrong object from the list, the frames and the memory. The log and its alerts stay."""
    with injection_lock:
        detail, tracker = _finished_mission(mission_id)
        left = [e for e in detail.entities if e.ref != ref]
        if len(left) == len(detail.entities):
            raise HTTPException(status_code=404, detail="This object was already removed.")
        tracker.forget_object(ref)
        changed = [
            f.model_copy(update={"objects": [o for o in f.objects if o.track_ref != ref]})
            for f in detail.frames if any(o.track_ref == ref for o in f.objects)
        ]
        store.remove_object(mission_id, ref, changed, tracker.snapshot(), factual_summary(detail.mission.title, detail.frames, left, detail.alerts))
        return get_mission(mission_id)


DEFAULT_VIDEO = BACKEND_ROOT / "seed" / "car_park" / "patrol.mp4"
VIDEO_FILE, TELEMETRY_FILE = "patrol.mp4", "telemetry.json"


def _begin_analysis(mission_id: str, title: str, telemetry: list[TelemetryPacket], created_at: str) -> MissionDetail:
    """Choose the frames of the stored video and start the analysis in the reserved slot."""
    mdir = settings.resolved_missions_dir / mission_id
    with decode_lock:
        packets, stats = sample_video_keyframes(
            video_path=mdir / VIDEO_FILE,
            mission_id=mission_id,
            telemetry_series=telemetry,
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
            video_url=f"/media/missions/{mission_id}/{VIDEO_FILE}", created_at=created_at,
            status="processing", expected_frames=stats.total_frames,
        ), [], [], [],
    )
    jobs.start(store, mission_id, title, packets, mdir)
    return detail


def _require_ai_and_slot() -> None:
    if not settings.gemini_api_key.strip():
        raise HTTPException(status_code=503, detail="AI vision is not set up on this server, so videos cannot be analysed.")
    if not jobs.reserve():
        raise HTTPException(status_code=429, detail="Two videos are already being analysed. Please try again in a minute.")


@app.post("/api/missions/{mission_id}/retry", response_model=MissionDetail, status_code=202)
def retry_mission(mission_id: str) -> MissionDetail:
    """Analyse the stored video of a failed patrol again. The new results replace the old ones."""
    with retry_lock:
        mission = get_mission(mission_id).mission
        if mission.status != "failed":
            raise HTTPException(status_code=409, detail="Only a failed patrol can be analysed again.")
        mdir = settings.resolved_missions_dir / mission_id
        if not (mdir / VIDEO_FILE).is_file() or not (mdir / TELEMETRY_FILE).is_file():
            raise HTTPException(status_code=409, detail="This patrol cannot start again because its files are missing. Please upload the video again.")
        telemetry = [TelemetryPacket.model_validate(t) for t in json.loads((mdir / TELEMETRY_FILE).read_text(encoding="utf-8"))]
        _require_ai_and_slot()
        try:
            return _begin_analysis(mission_id, mission.title, telemetry, mission.created_at)
        except Exception:
            jobs.release()
            raise


@app.post("/api/missions/upload", response_model=MissionDetail, status_code=202)
def upload_mission(
    video: UploadFile | None = File(None),
    title: str = Form(..., min_length=1, max_length=200),
    telemetry_json: str = Form("", max_length=1000000),
    use_default_video: bool = Form(False),
) -> MissionDetail:
    """Analyse the user's video, or the default car park video when they ask for it."""
    if video is None and not use_default_video:
        raise HTTPException(status_code=400, detail="Please choose a video file.")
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
    if not telemetry_series:
        raise HTTPException(status_code=400, detail="Please choose the zone and the start time of the video.")
    _require_ai_and_slot()
    video_path = mdir / VIDEO_FILE
    try:
        _make_room_for_upload()
        mdir.mkdir(parents=True, exist_ok=True)
        # FastAPI runs this synchronous endpoint in its worker pool; never block the event loop.
        size = 0
        with (video.file if video else DEFAULT_VIDEO.open("rb")) as source, video_path.open("wb") as output:
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(status_code=413, detail=f"Video must be at most {settings.max_upload_mb} MB.")
                output.write(chunk)
        # Kept beside the video, so a failed analysis can start again without a new upload.
        (mdir / TELEMETRY_FILE).write_text(json.dumps([t.model_dump() for t in telemetry_series]), encoding="utf-8")
        return _begin_analysis(mission_id, title, telemetry_series, store.now_iso())
    except Exception as exc:
        jobs.release()
        # The target is a generated child of the configured mission directory.
        assert mdir.resolve().parent == settings.resolved_missions_dir.resolve()
        shutil.rmtree(mdir, ignore_errors=True)
        if isinstance(exc, ValueError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise


@app.post("/api/missions/{mission_id}/inject", response_model=InjectEventResponse)
def inject_event(mission_id: str, req: InjectEventRequest) -> InjectEventResponse:
    # Serialize read/update/write in the single-process prototype.
    with injection_lock:
        return _inject_event(mission_id, req)


def _inject_event(mission_id: str, req: InjectEventRequest) -> InjectEventResponse:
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
    )
    packet = FramePacket(
        frame_index=next_index,
        mission_id=mission_id,
        telemetry=telemetry,
        raw_text=req.frame_description,
        is_keyframe=True,
    )
    analysis = parse_text_heuristically(packet)

    snapshot = store.get_tracker_snapshot(mission_id)
    tracker = TemporalEntityTracker.from_snapshot(mission_id, snapshot) if snapshot else TemporalEntityTracker(mission_id=mission_id)
    repeat_counts, dwell_sec = tracker.update(
        next_index, telemetry, analysis.objects, behavior=analysis.person_behavior, movement=analysis.activity,
    )
    updated_entities = tracker.get_tracks()

    new_frame_draft = to_indexed_frame(packet, analysis, frame_id=0)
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
    detail = _load_mission(mission_id)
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
    try:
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
    except VectorsUnavailable as exc:
        raise HTTPException(status_code=503, detail="Similar wording search is not available right now. Please use Best match.") from exc
    results = _without_lost_media(mission_id, results)
    return SearchResponse(query=q or object_tag, mode=mode, total=len(results), results=results)


@app.post("/api/missions/{mission_id}/qa", response_model=QAResponse)
def ask_qa(mission_id: str, req: QARequest) -> QAResponse:
    if not store.has_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    try:
        return answer_mission_question(store, mission_id, req.question, req.history)
    except AnswerUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/experiments", response_model=ExperimentsPayload)
def get_experiments() -> ExperimentsPayload:
    from experiments.run_benchmarks import load_or_run_benchmarks

    return load_or_run_benchmarks()


class _Pages(StaticFiles):
    """Browsers must re-check pages after a deploy; hashed scripts and styles can stay cached."""

    def file_response(self, full_path, *args, **kwargs):
        response = super().file_response(full_path, *args, **kwargs)
        if str(full_path).endswith(".html"):
            response.headers["Cache-Control"] = "no-cache"
        elif "static" in Path(full_path).parts and "_next" in Path(full_path).parts:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


# Optional single-container Next.js static export mount (if built to frontend/out)
frontend_dir = settings.resolved_frontend_dir
if frontend_dir.exists() and (frontend_dir / "index.html").exists():
    app.mount("/", _Pages(directory=str(frontend_dir), html=True), name="frontend")
