from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, TelemetryPacket


def test_truck_logged_correctly():
    packets = [
        FramePacket(
            frame_index=0,
            mission_id="test_truck",
            telemetry=TelemetryPacket(timestamp_sec=0, clock_time="12:00", zone="garage"),
            raw_text="Frame 1: Blue Ford F150 spotted at garage",
            is_keyframe=True,
        )
    ]
    frames, alerts, entities = run_packets_through_pipeline("test_truck", packets, use_vlm=False)
    assert len(frames) == 1
    assert "Blue Ford F150" in frames[0].log_line
    assert "garage" in frames[0].log_line
    assert "12:00" in frames[0].log_line
    assert len(entities) == 1
    assert entities[0].seen_count == 1
    assert alerts == []


def test_repeat_vehicle_tracking_and_warn_alert():
    packets = [
        FramePacket(
            frame_index=0,
            mission_id="test_repeat",
            telemetry=TelemetryPacket(timestamp_sec=0, clock_time="08:14", zone="main_gate"),
            raw_text="Frame 1: Blue Ford F150 entering main gate",
            is_keyframe=True,
        ),
        FramePacket(
            frame_index=1,
            mission_id="test_repeat",
            telemetry=TelemetryPacket(timestamp_sec=30, clock_time="08:15", zone="main_gate"),
            raw_text="Empty perimeter",
        ),
        FramePacket(
            frame_index=3,
            mission_id="test_repeat",
            telemetry=TelemetryPacket(timestamp_sec=180, clock_time="12:00", zone="garage"),
            raw_text="Frame 4: Blue Ford F150 spotted at garage",
            is_keyframe=True,
        ),
    ]
    _, alerts, entities = run_packets_through_pipeline("test_repeat", packets, use_vlm=False)
    assert len(entities) == 1
    assert entities[0].seen_count == 2
    assert any(a.rule_id == "REPEAT_VEHICLE_REENTRY" and a.severity == "WARN" for a in alerts)


def test_alert_raised_at_midnight_for_loitering():
    packets = [
        FramePacket(
            frame_index=i,
            mission_id="test_midnight",
            telemetry=TelemetryPacket(timestamp_sec=i * 10, clock_time=f"00:0{i+1}", zone="main_gate"),
            raw_text="Person loitering near main gate",
            is_keyframe=True,
        )
        for i in range(3)
    ]
    _, alerts, _ = run_packets_through_pipeline("test_midnight", packets, use_vlm=False)
    assert any(a.severity == "CRITICAL" and a.rule_id in ("ZONE_LOITERING", "NIGHT_PERIMETER_PERSON") for a in alerts)
    assert any("main gate" in a.title.lower() and "00:01" in a.title for a in alerts)
