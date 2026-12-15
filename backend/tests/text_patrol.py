"""A short patrol written as text. Tests use it to check visits, night and loitering alerts, search and questions."""
from app.index import IndexStore
from app.pipeline.briefing import factual_summary
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, MissionInfo, TelemetryPacket

PATROL_ID = "sim_text_patrol"


def patrol_packets(mission_id: str = PATROL_ID) -> list[FramePacket]:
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


def save_patrol(store: IndexStore) -> None:
    frames, alerts, entities = run_packets_through_pipeline(PATROL_ID, patrol_packets(), use_vlm=False)
    title = "Text patrol"
    store.save_mission(MissionInfo(
        id=PATROL_ID, title=title, source_type="simulator",
        one_line_summary=factual_summary(title, frames, entities, alerts),
        total_frames=len(frames), keyframes_analyzed=len(frames), alert_count=len(alerts),
        created_at="2026-01-01T00:00:00+00:00",
    ), frames, alerts, entities)
