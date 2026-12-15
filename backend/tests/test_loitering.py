import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.index.store import SecurityIndexStore
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, TelemetryPacket


def alerts_for(events):
    """events: (elapsed second, clock, zone, text)"""
    packets = [FramePacket(frame_index=i, mission_id="t", raw_text=text, telemetry=TelemetryPacket(timestamp_sec=sec, clock_time=clock, zone=zone))
               for i, (sec, clock, zone, text) in enumerate(events)]
    return [(a.rule_id, a.clock_time) for a in run_packets_through_pipeline("t", packets, use_vlm=False)[1]]


def test_people_walking_past_by_day_are_not_loitering():
    assert alerts_for([(s, "14:00", "main_gate", "Person walking") for s in range(24)]) == []


def test_standing_still_becomes_loitering_after_the_dwell_time():
    events = [(0, "14:00:00", "main_gate", "Person standing near gate"), (20, "14:00:20", "main_gate", "Person standing near gate"), (40, "14:00:40", "main_gate", "Person standing near gate")]
    assert alerts_for(events) == [("ZONE_LOITERING", "14:00:40")]


def test_walking_resets_the_standing_time():
    events = [(0, "14:00", "main_gate", "Person standing"), (20, "14:00", "main_gate", "Person walking"), (40, "14:00", "main_gate", "Person standing")]
    assert alerts_for(events) == []


def test_walking_at_night_is_after_hours_only():
    events = [(i * 60, f"00:0{i}", "main_gate", "Person walking") for i in range(3)]
    assert alerts_for(events) == [("NIGHT_PERIMETER_PERSON", "00:00")]


@pytest.mark.parametrize("clock,expected", [("21:59", []), ("22:00", ["NIGHT_PERIMETER_PERSON"]), ("23:30", ["NIGHT_PERIMETER_PERSON"]), ("04:59", ["NIGHT_PERIMETER_PERSON"]), ("05:00", [])])
def test_night_window(clock, expected):
    assert [rule for rule, _ in alerts_for([(0, clock, "east_fence", "Person walking")])] == expected


def test_injected_events_use_the_typed_clock_as_elapsed_time(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "store", SecurityIndexStore(tmp_path / "t.db"))
    with TestClient(main.app) as client:
        mission = client.post("/api/missions/simulator").json()["mission"]["id"]
        def inject(clock):
            return client.post(f"/api/missions/{mission}/inject", json={"frame_description": "Person standing near gate", "clock_time": clock, "zone": "main_gate"}).json()
        assert inject("23:59")["frame"]["timestamp_sec"] == 0
        second = inject("00:00")
        assert second["frame"]["timestamp_sec"] == 60
        assert second["alerts"][0]["title"] == "Person loitering at main gate, 00:00."
        assert inject("00:00")["frame"]["timestamp_sec"] == 75
        assert inject("23:00")["frame"]["timestamp_sec"] == 90
