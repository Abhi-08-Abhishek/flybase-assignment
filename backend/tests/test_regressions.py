from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.agent.qa import EvidenceTools
from tests.text_patrol import PATROL_ID, save_patrol
from app.pipeline.analyzer import parse_text_heuristically
from app.pipeline.briefing import build_briefing, factual_summary
from app.pipeline.runner import run_packets_through_pipeline
from app.pipeline.sampler import sample_video_keyframes
from app.pipeline.tracker import TemporalEntityTracker
from app.schemas import DetectedObject, FramePacket, MissionInfo, TelemetryPacket
from experiments.run_benchmarks import load_or_run_benchmarks


PLACE = {"title": "Clip", "telemetry_json": '[{"timestamp_sec": 0, "clock_time": "12:00", "zone": "main_gate"}]'}


def packet(i=0, text="Empty perimeter", **telemetry):
    return FramePacket(frame_index=i, mission_id="test", raw_text=text, telemetry=TelemetryPacket(
        timestamp_sec=i * 15, clock_time="12:00", zone="main_gate", **telemetry,
    ))


@pytest.fixture
def client(tmp_path, monkeypatch, pg_store, fake_ai):
    database = pg_store
    media = tmp_path / "missions"
    media.mkdir()
    monkeypatch.setattr(main, "store", database)
    monkeypatch.setattr(main.settings, "missions_dir", str(media))
    mounted = next(route.app for route in main.app.routes if getattr(route, "name", "") == "media")
    monkeypatch.setattr(mounted, "directory", str(media))
    monkeypatch.setattr(mounted, "all_directories", [str(media)])
    with TestClient(main.app) as session:
        yield session


def test_media_does_not_expose_backend_files(client, tmp_path):
    (tmp_path / "missions" / "thumbnail.jpg").write_bytes(b"image fixture")
    assert client.get("/media/thumbnail.jpg").status_code == 404
    assert client.get("/media/missions/thumbnail.jpg").status_code == 200
    for path in ("/media/.env", "/media/missions/.env", "/media/missions/%2e%2e/.env"):
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("fields", [{"battery_pct": 101}, {"battery_pct": -1}, {"altitude_m": -1}, {"clock_time": "25:00"}, {"clock_time": "00:99"}, {"clock_time": "midnight"}, {"zone": " "}])
def test_invalid_telemetry_returns_validation_error(client, fields):
    mission_id = client.post("/api/missions/simulator").json()["mission"]["id"]
    response = client.post(f"/api/missions/{mission_id}/inject", json={
        "frame_description": "Empty perimeter", "clock_time": "12:00", "zone": "main_gate", **fields,
    })
    assert response.status_code == 422


def test_zero_battery_and_altitude_are_preserved(client):
    mission_id = client.post("/api/missions/simulator").json()["mission"]["id"]
    result = client.post(f"/api/missions/{mission_id}/inject", json={
        "frame_description": "Empty perimeter", "clock_time": "12:00", "zone": "main_gate", "battery_pct": 0, "altitude_m": 0,
    }).json()
    assert result["frame"]["battery_pct"] == result["frame"]["altitude_m"] == 0
    assert {alert["rule_id"] for alert in result["alerts"]} == {"LOW_BATTERY_RTH", "ALTITUDE_ANOMALY"}


def test_invalid_video_is_rejected_and_removed(client, tmp_path):
    response = client.post("/api/missions/upload", data=PLACE, files={"video": ("broken.mp4", b"not video", "video/mp4")})
    assert response.status_code == 400
    assert list((tmp_path / "missions").glob("upload_*")) == []


def test_upload_size_limit(client, monkeypatch):
    monkeypatch.setattr(main.settings, "max_upload_mb", 0)
    response = client.post("/api/missions/upload", data=PLACE, files={"video": ("big.mp4", b"x", "video/mp4")})
    assert response.status_code == 413


@pytest.mark.parametrize("text", ["No person or vehicle visible", "No person seen but a deer is crossing", "A scarlet wall", "The person is not visible"])
def test_negative_observations_do_not_raise_person_alerts(text):
    item = packet(text=text).model_copy(update={"telemetry": TelemetryPacket(timestamp_sec=0, clock_time="00:01", zone="main_gate")})
    frames, alerts, _ = run_packets_through_pipeline("test", [item], use_vlm=False)
    assert not any(obj.category == "person" for obj in frames[0].objects)
    assert not alerts


def test_image_without_provider_is_unknown(pg_store):
    item = packet().model_copy(update={"raw_text": None, "image_path": "image.jpg"})
    analysis = parse_text_heuristically(item)
    assert analysis.analyzer_mode == "unavailable"
    assert "clear" not in analysis.log_line.lower()
    frames, alerts, entities = run_packets_through_pipeline("test", [item], use_vlm=False)
    summary = factual_summary("test", frames, entities, alerts)
    assert "unavailable" in summary
    store = pg_store
    store.save_mission(MissionInfo(id="test", title="Unknown scene", source_type="video", one_line_summary=summary, created_at="2026-01-01"), frames, alerts, entities)
    tools = EvidenceTools(store, store.get_mission_detail("test"))
    assert "unavailable" in tools.get_entity_summary() and tools.citations


def test_safety_runs_on_skipped_frames_and_deduplicates():
    packets = [packet(0), packet(1, battery_pct=10, altitude_m=2).model_copy(update={"is_keyframe": False}), packet(2, battery_pct=9, altitude_m=2).model_copy(update={"is_keyframe": False}), packet(3), packet(4, battery_pct=10)]
    _, alerts, _ = run_packets_through_pipeline("test", packets, use_vlm=False)
    assert [a.rule_id for a in alerts].count("LOW_BATTERY_RTH") == 2
    assert [a.rule_id for a in alerts].count("ALTITUDE_ANOMALY") == 1


def test_movement_is_one_visit_and_observed_absence_starts_another():
    tracker = TemporalEntityTracker("test")
    truck = DetectedObject(category="vehicle", label="Blue Ford F150")
    for i, zone in enumerate(["main_gate", "garage", "main_gate", "main_gate"]):
        tracker.update(i, TelemetryPacket(timestamp_sec=i * 15, clock_time="12:00", zone=zone), [truck])
        assert tracker.get_tracks()[0].seen_count == 1
    tracker.update(4, packet(4).telemetry, [])
    restored = TemporalEntityTracker.from_snapshot("test", tracker.snapshot())
    restored.update(6, packet(6).telemetry, [truck])
    assert restored.get_tracks()[0].seen_count == 2


def test_unavailable_frames_do_not_prove_departure():
    tracker = TemporalEntityTracker("test")
    truck = DetectedObject(category="vehicle", label="Blue Ford F150")
    tracker.update(0, packet(0).telemetry, [truck])
    tracker.update(1, packet(1).telemetry, [], observed=False)
    tracker.update(4, packet(4).telemetry, [truck])
    assert tracker.get_tracks()[0].seen_count == 1


def test_repeat_visit_warns_once_even_across_zones_and_brief_occlusion():
    from tests.text_patrol import patrol_packets
    packets = patrol_packets()
    # Following the second visit, a short occlusion is not a third visit.
    packets = packets[:6] + [packet(6), packet(7, "Blue Ford F150 parked")]
    _, alerts, _ = run_packets_through_pipeline("test", packets, use_vlm=False)
    assert sum(a.rule_id == "REPEAT_VEHICLE_REENTRY" for a in alerts) == 1


def test_plural_people_and_negated_loitering():
    _, alerts, _ = run_packets_through_pipeline("test", [packet(text="Two people are walking, not loitering")], use_vlm=False)
    assert not alerts
    analysis = parse_text_heuristically(packet(text="Two people are walking"))
    assert any(obj.category == "person" for obj in analysis.objects)


def test_wall_clock_and_elapsed_queries_remain_separate(pg_store):
    store = pg_store
    save_patrol(store)
    tools = EvidenceTools(store, store.get_mission_detail(PATROL_ID))
    tools.query_frames_by_clock("23:59", "00:01")
    assert "00:01:00" in [c.clock_time for c in tools.citations.values()]
    tools = EvidenceTools(store, store.get_mission_detail(PATROL_ID))
    tools.query_frames_by_time(0, 15)
    assert [c.clock_time for c in tools.citations.values()] == ["23:58:00", "23:58:15"]
    noon_frames, alerts, entities = run_packets_through_pipeline("noon", [packet()], use_vlm=False)
    store.save_mission(MissionInfo(id="noon", title="Noon", source_type="simulator", one_line_summary="Noon", created_at="2026-01-01"), noon_frames, alerts, entities)
    tools = EvidenceTools(store, store.get_mission_detail("noon"))
    tools.query_frames_by_clock("11:59", "12:01")
    assert len(tools.citations) == 1


def test_summary_includes_late_events(monkeypatch):
    import app.llm as llm
    packets = [packet(i) for i in range(30)]
    packets[-1] = packet(29, "Person loitering near gate")
    frames, alerts, entities = run_packets_through_pipeline("test", packets, use_vlm=False)
    contents = []
    def generate(prompt, config):
        contents.append(prompt)
        return SimpleNamespace(text='{"summary": "Patrol detected a late loitering person at the gate."}')
    monkeypatch.setattr(llm, "get_client", lambda: object())
    monkeypatch.setattr(llm, "generate", generate)
    assert "late loitering" in build_briefing("test", frames, entities, alerts).summary
    assert "loitering" in contents[0] and "30 frames" in contents[0]


def make_clip(path: Path, seconds: int):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 2, (160, 90))
    try:
        for _ in range(seconds * 2):
            writer.write(np.zeros((90, 160, 3), dtype=np.uint8))
    finally:
        writer.release()


def test_full_clip_and_sparse_telemetry_alignment(tmp_path):
    video = tmp_path / "long.mp4"
    make_clip(video, 65)
    telemetry = [TelemetryPacket(timestamp_sec=2, clock_time="12:10:00", zone="garage", battery_pct=42)]
    packets, stats = sample_video_keyframes(video, "test", telemetry, tmp_path / "frames")
    assert stats.total_frames == 65 and packets[-1].telemetry.timestamp_sec == 64
    assert packets[0].telemetry.zone == "unassigned" and packets[0].telemetry.clock_time == "12:09:58"
    assert packets[0].telemetry.battery_pct is None
    assert packets[2].telemetry.zone == "garage" and packets[2].telemetry.battery_pct == 42
    assert packets[3].telemetry.clock_time == "12:10:01"
    with pytest.raises(ValueError, match="limit"):
        sample_video_keyframes(video, "test", telemetry, tmp_path / "limited", max_seconds=30)


def test_benchmarks_use_actual_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "missions_dir", str(tmp_path / "missions"))
    results = load_or_run_benchmarks(force=True)
    rows = results.sampling_ablation
    assert [(r.keyframes, r.vlm_calls) for r in rows[:2]] == [(54, 54), (54, 9)]
    assert rows[3].keyframes < rows[0].keyframes and rows[3].vlm_calls < rows[1].vlm_calls
    runs = results.vision_runs["runs"]
    assert {r["method"] for r in runs} == {"single", "burst", "burst_memory"}
    assert all("frames" not in r and (r["score"] is None or r["score"]["frames_scored"]) for r in runs)
    assert len(results.scenario_results) == 19
    assert all(row["passed"] for row in results.scenario_results)
    assert all(row.avg_latency_ms >= 0 for row in results.sampling_ablation)
    assert all(case["status"] in ("passed", "failed", "skipped") for case in results.pytest_cases)
