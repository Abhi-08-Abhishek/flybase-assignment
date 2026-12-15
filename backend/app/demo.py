"""Two read-only sample missions: a simulated patrol and a real clip analysed earlier. Neither calls the AI."""
import shutil

from .config import BACKEND_ROOT, settings
from .index.store import SecurityIndexStore
from .pipeline.briefing import factual_summary
from .pipeline.runner import run_packets_through_pipeline
from .pipeline.sampler import sample_video_keyframes
from .schemas import FramePacket, MissionDetail, MissionInfo, TelemetryPacket

DEMO_ID = "demo_property_patrol_v4"
CAR_PARK_ID = "demo_car_park_v1"
SEED_DIR = BACKEND_ROOT / "seed" / "car_park"


def demo_packets(mission_id: str = DEMO_ID) -> list[FramePacket]:
    observations = [
        (0, "23:58:00", "main_gate", "Blue Ford F150 entering main gate", 88),
        (15, "23:58:15", "garage", "Blue Ford F150 parked at garage", 87),
        (30, "23:58:30", "main_gate", "No person or vehicle visible", 86),
        (45, "23:58:45", "main_gate", "Empty perimeter", 85),
        (60, "23:59:00", "main_gate", "Blue Ford F150 entering main gate", 84),
        (75, "23:59:15", "garage", "Blue Ford F150 parked at garage", 83),
        (120, "00:00:00", "main_gate", "Person walking near main gate", 80),
        (150, "00:00:30", "main_gate", "Person loitering near main gate", 78),
        (180, "00:01:00", "main_gate", "Empty perimeter", 10),
    ]
    return [FramePacket(
        frame_index=i, mission_id=mission_id,
        telemetry=TelemetryPacket(timestamp_sec=sec, clock_time=clock, zone=zone, battery_pct=battery, drone_mode="SIMULATOR"),
        raw_text=text,
    ) for i, (sec, clock, zone, text, battery) in enumerate(observations)]


def ensure_demo_mission(store: SecurityIndexStore) -> None:
    for mission in store.list_missions():
        if mission.is_demo and mission.id not in (DEMO_ID, CAR_PARK_ID):
            store.delete_mission(mission.id)
    if store.has_mission(DEMO_ID):
        return
    frames, alerts, entities = run_packets_through_pipeline(DEMO_ID, demo_packets(), use_vlm=False)
    title = "Property patrol demo (simulated, read-only)"
    store.save_mission(MissionInfo(
        id=DEMO_ID, title=title, source_type="simulator", is_demo=True,
        one_line_summary=factual_summary(title, frames, entities, alerts),
        total_frames=len(frames), keyframes_analyzed=len(frames), alert_count=len(alerts),
        created_at="2026-01-01T00:00:00+00:00",
    ), frames, alerts, entities)


def ensure_demo_missions(store: SecurityIndexStore) -> None:
    ensure_demo_mission(store)
    seed = MissionDetail.model_validate_json((SEED_DIR / "mission.json").read_text(encoding="utf-8"))
    media = settings.resolved_missions_dir / CAR_PARK_ID
    if not (media / "patrol.mp4").exists():
        # Same sampler and settings as the saved analysis, so image numbers match its frames.
        sample_video_keyframes(SEED_DIR / "patrol.mp4", CAR_PARK_ID, [], media / "frames")
        shutil.copyfile(SEED_DIR / "patrol.mp4", media / "patrol.mp4")
    stored = store.get_mission_detail(CAR_PARK_ID)
    # Replace the stored copy when the saved analysis was updated.
    if stored is None or stored.mission.status_detail != seed.mission.status_detail:
        store.save_mission(seed.mission, seed.frames, seed.alerts, seed.entities)
