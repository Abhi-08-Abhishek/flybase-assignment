from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from .agent.qa import answer_mission_question
from .config import settings
from .index.store import SecurityIndexStore
from .pipeline.alerts import build_alerts_for_frame
from .pipeline.analyzer import analyze_frame_packet
from .pipeline.runner import generate_mission_summary, run_packets_through_pipeline
from .pipeline.sampler import sample_video_keyframes
from .pipeline.tracker import TemporalEntityTracker
from .schemas import (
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.resolved_missions_dir.mkdir(parents=True, exist_ok=True)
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

# Ensure media directory exists before StaticFiles mount
settings.resolved_missions_dir.mkdir(parents=True, exist_ok=True)
app.mount(
    "/media",
    StaticFiles(directory=str(settings.resolved_missions_dir.parent)),
    name="media",
)


@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "vlm_configured": bool(settings.gemini_api_key.strip()),
        "vlm_model": settings.gemini_vlm_model,
        "missions_count": len(store.list_missions()),
    }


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
def create_simulator_mission(title: str = "Live Telemetry & Text Simulator") -> MissionDetail:
    mission_id = f"sim_{uuid.uuid4().hex[:8]}"
    return store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title=title,
            source_type="simulator",
            one_line_summary="Simulator session initialized. Inject telemetry + frame events to begin analysis.",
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


@app.delete("/api/missions/{mission_id}")
def delete_mission(mission_id: str) -> dict[str, str]:
    if not store.delete_mission(mission_id):
        raise HTTPException(status_code=404, detail="Mission not found")
    shutil.rmtree(settings.resolved_missions_dir / mission_id, ignore_errors=True)
    return {"status": "deleted", "mission_id": mission_id}


@app.post("/api/missions/upload", response_model=MissionDetail)
async def upload_mission(
    video: UploadFile = File(...),
    title: str = Form("Uploaded Drone Patrol"),
    telemetry_json: str = Form(""),
) -> MissionDetail:
    mission_id = f"upload_{uuid.uuid4().hex[:8]}"
    mdir = settings.resolved_missions_dir / mission_id
    mdir.mkdir(parents=True, exist_ok=True)
    video_path = mdir / "patrol.mp4"

    content = await video.read()
    video_path.write_bytes(content)

    telemetry_series: list[TelemetryPacket] = []
    if telemetry_json.strip():
        try:
            raw_list = json.loads(telemetry_json)
            telemetry_series = [TelemetryPacket.model_validate(item) for item in raw_list]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid telemetry JSON: {exc}") from exc

    packets, stats = sample_video_keyframes(
        video_path=video_path,
        mission_id=mission_id,
        telemetry_series=telemetry_series,
        frames_out_dir=mdir / "frames",
        motion_threshold=settings.motion_threshold,
        heartbeat_sec=settings.heartbeat_sec,
    )
    if not packets:
        raise HTTPException(status_code=400, detail="Uploaded video yielded 0 readable frames")

    frames, alerts, entities = run_packets_through_pipeline(
        mission_id=mission_id,
        packets=packets,
        use_vlm=bool(settings.gemini_api_key.strip()),
    )
    summary = generate_mission_summary(
        title, frames, entities, alerts, use_llm=bool(settings.gemini_api_key.strip())
    )
    return store.save_mission(
        mission=MissionInfo(
            id=mission_id,
            title=title,
            source_type="video",
            one_line_summary=summary,
            video_url=f"/media/missions/{mission_id}/patrol.mp4",
            total_frames=stats.total_frames,
            keyframes_analyzed=stats.keyframes_kept,
            vlm_savings_pct=stats.savings_pct,
            alert_count=len(alerts),
            created_at=store.now_iso(),
        ),
        frames=frames,
        alerts=alerts,
        entities=entities,
    )


@app.post("/api/missions/{mission_id}/inject", response_model=InjectEventResponse)
def inject_event(mission_id: str, req: InjectEventRequest) -> InjectEventResponse:
    detail = store.get_mission_detail(mission_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Mission not found")

    next_index = (detail.frames[-1].frame_index + 1) if detail.frames else 0
    next_sec = (detail.frames[-1].timestamp_sec + 15) if detail.frames else 0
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
    analysis = analyze_frame_packet(packet, use_vlm=bool(settings.gemini_api_key.strip()))

    # Reconstruct TemporalEntityTracker across prior mission frames + this new event
    tracker = TemporalEntityTracker(mission_id=mission_id)
    for existing_f in detail.frames:
        prior_tel = TelemetryPacket(
            timestamp_sec=existing_f.timestamp_sec,
            clock_time=existing_f.clock_time,
            zone=existing_f.zone,
            lat=existing_f.lat,
            lon=existing_f.lon,
            altitude_m=existing_f.altitude_m,
            battery_pct=existing_f.battery_pct,
            drone_mode=existing_f.drone_mode,
        )
        tracker.update(existing_f.frame_index, prior_tel, existing_f.objects)

    repeat_counts, consec_person = tracker.update(next_index, telemetry, analysis.objects)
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
        image_url=None,
        motion_score=0.32,
        is_keyframe=True,
        analyzer_mode=analysis.analyzer_mode,
    )
    ctx = "; ".join(f"{e.display_label} ({e.seen_count}x)" for e in updated_entities[:4])
    new_alerts = build_alerts_for_frame(
        mission_id=mission_id,
        frame_id=0,
        telemetry=telemetry,
        analysis=analysis,
        repeat_counts=repeat_counts,
        consecutive_person_frames=consec_person,
        context_summary=ctx,
        use_llm_sop=bool(settings.gemini_api_key.strip()),
    )
    updated_summary = generate_mission_summary(
        detail.mission.title,
        [*detail.frames, new_frame_draft],
        updated_entities,
        [*detail.alerts, *new_alerts],
        use_llm=bool(settings.gemini_api_key.strip()),
    )

    saved_frame, saved_alerts = store.append_frame_event(
        mission_id=mission_id,
        frame=new_frame_draft,
        alerts=new_alerts,
        entities=updated_entities,
        one_line_summary=updated_summary,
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
    start_sec: int | None = None,
    end_sec: int | None = None,
    mode: SearchMode = "hybrid",
    limit: int = Query(50, ge=1, le=200),
) -> SearchResponse:
    if store.get_mission_detail(mission_id) is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    results = store.search_frames(
        mission_id=mission_id,
        query=q,
        obj_filter=object_tag,
        zone_filter=zone,
        start_sec=start_sec,
        end_sec=end_sec,
        mode=mode,
        limit=limit,
    )
    return SearchResponse(query=q or object_tag, mode=mode, total=len(results), results=results)


@app.post("/api/missions/{mission_id}/qa", response_model=QAResponse)
def ask_qa(mission_id: str, req: QARequest) -> QAResponse:
    if store.get_mission_detail(mission_id) is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return answer_mission_question(
        store=store,
        mission_id=mission_id,
        question=req.question,
        use_llm=bool(settings.gemini_api_key.strip()),
    )


@app.get("/api/experiments", response_model=ExperimentsPayload)
def get_experiments() -> ExperimentsPayload:
    from experiments.run_benchmarks import load_or_run_benchmarks

    return load_or_run_benchmarks(store)


# Optional single-container Next.js static export mount (if built to frontend/out)
frontend_dir = settings.resolved_frontend_dir
if frontend_dir.exists() and (frontend_dir / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
