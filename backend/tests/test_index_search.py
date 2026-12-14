from pathlib import Path
from app.index.store import SecurityIndexStore
from app.pipeline.runner import generate_mission_summary, run_packets_through_pipeline
from app.schemas import FramePacket, MissionInfo, TelemetryPacket


def test_index_query_by_object_and_time(tmp_path: Path):
    store = SecurityIndexStore(tmp_path / "test.db")
    packets = [
        FramePacket(
            frame_index=0,
            mission_id="m1",
            telemetry=TelemetryPacket(timestamp_sec=10, clock_time="00:01", zone="main_gate"),
            raw_text="Person loitering at main gate",
            is_keyframe=True,
        ),
        FramePacket(
            frame_index=1,
            mission_id="m1",
            telemetry=TelemetryPacket(timestamp_sec=120, clock_time="12:00", zone="garage"),
            raw_text="Blue Ford F150 spotted at garage",
            is_keyframe=True,
        ),
    ]
    frames, alerts, entities = run_packets_through_pipeline("m1", packets, use_vlm=False)
    store.save_mission(
        MissionInfo(
            id="m1",
            title="Test Mission",
            source_type="simulator",
            one_line_summary=generate_mission_summary("Test Mission", frames, entities, alerts, use_llm=False),
            total_frames=2,
            keyframes_analyzed=2,
            created_at="2026-12-14T00:00:00Z",
        ),
        frames=frames,
        alerts=alerts,
        entities=entities,
    )

    truck_hits = store.search_frames("m1", query="truck Ford F150", mode="hybrid")
    assert len(truck_hits) >= 1
    assert truck_hits[0].zone == "garage"

    early_hits = store.search_frames("m1", start_sec=0, end_sec=30)
    assert len(early_hits) == 1
    assert early_hits[0].clock_time == "00:01"
