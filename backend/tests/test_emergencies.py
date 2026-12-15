import pytest

from app.index.store import SecurityIndexStore
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, MissionInfo, TelemetryPacket


def run(text, clock="14:00", zone="main_gate", repeat=1):
    packets = [FramePacket(frame_index=i, mission_id="t", raw_text=text, telemetry=TelemetryPacket(timestamp_sec=i, clock_time=clock, zone=zone)) for i in range(repeat)]
    return run_packets_through_pipeline("t", packets, use_vlm=False)


@pytest.mark.parametrize("text,clock,zone,rule,title", [
    ("Smoke and fire at garage", "14:00", "garage", "FIRE_SMOKE", "Fire and smoke at garage, 14:00."),
    ("Man with a gun at gate", "14:00", "main_gate", "WEAPON_VISIBLE", "Weapon visible at main gate, 14:00."),
    ("Three people climbing the fence", "23:30", "east_fence", "PERIMETER_BREACH", "Perimeter breach by 3 people at east fence, 23:30."),
    ("Person breaking into garage", "14:00", "garage", "PERIMETER_BREACH", "Perimeter breach by 1 person at garage, 14:00."),
    ("Person lying on the ground", "14:00", "loading_bay", "PERSON_DOWN", "Person down at loading bay, 14:00."),
])
def test_emergency_raises_one_critical_alert(text, clock, zone, rule, title):
    frames, alerts, _ = run(text, clock, zone, repeat=3)
    assert [(a.rule_id, a.severity, a.title) for a in alerts] == [(rule, "CRITICAL", title)]
    assert alerts[0].recommendation
    assert "clear" not in frames[0].log_line.lower()


@pytest.mark.parametrize("text", [
    "Fire truck at gate", "No fire visible", "Fire hydrant near garage", "A cat climbing the fence",
    "Package on the ground", "Truck without smoke", "White van parked near the fire exit",
])
def test_harmless_wording_raises_nothing(text):
    frames, alerts, _ = run(text)
    assert alerts == [] and frames[0].hazards == []


def test_hazards_are_stored_and_searchable(tmp_path):
    store = SecurityIndexStore(tmp_path / "h.db")
    frames, alerts, entities = run("Man with a gun at gate")
    store.save_mission(MissionInfo(id="h", title="h", source_type="simulator", one_line_summary="h", created_at="2026-01-01"), frames, alerts, entities)
    assert store.search_frames("h", query="any weapon?")[0].hazards == ["weapon"]
