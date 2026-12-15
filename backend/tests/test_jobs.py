import threading
import time

import pytest
from fastapi.testclient import TestClient

import app.jobs as jobs
import app.main as main
from app.index.store import SecurityIndexStore
from app.pipeline import runner
from app.schemas import MissionInfo
from tests.test_regressions import make_clip


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "store", SecurityIndexStore(tmp_path / "jobs.db"))
    monkeypatch.setattr(main.settings, "missions_dir", str(tmp_path / "missions"))
    with TestClient(main.app) as session:
        yield session


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "clip.mp4"
    make_clip(path, 20)
    return path.read_bytes()


def upload(client, clip):
    return client.post("/api/missions/upload", data={"title": "Clip"}, files={"video": ("clip.mp4", clip, "video/mp4")})


def wait_for(check, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := check():
            return result
        time.sleep(0.03)
    raise AssertionError("timed out")


@pytest.fixture
def gate(monkeypatch):
    """Hold the pipeline after its first block until the test opens the gate."""
    opened = threading.Event()
    original = runner.iter_pipeline
    def slow(*args, **kwargs):
        for number, block in enumerate(original(*args, **kwargs)):
            if number == 1:
                opened.wait(10)
            yield block
    monkeypatch.setattr(jobs, "iter_pipeline", slow)
    monkeypatch.setattr(main.settings, "burst_size", 1)
    yield opened
    opened.set()


def test_results_appear_while_the_video_is_still_processing(client, clip, gate):
    response = upload(client, clip)
    assert response.status_code == 202
    mission = response.json()["mission"]
    assert mission["status"] == "processing"
    url = f"/api/missions/{mission['id']}"
    partial = wait_for(lambda: (d := client.get(url).json())["frames"] and d)
    assert partial["mission"]["status"] == "processing"
    assert 0 < len(partial["frames"]) < 20
    assert partial["mission"]["expected_frames"] == 20
    gate.set()
    done = wait_for(lambda: (d := client.get(url).json())["mission"]["status"] == "ready" and d)
    assert len(done["frames"]) == 20


def test_deleting_during_processing_leaves_nothing_behind(client, clip, gate, tmp_path):
    mission_id = upload(client, clip).json()["mission"]["id"]
    wait_for(lambda: client.get(f"/api/missions/{mission_id}").json()["frames"])
    assert client.delete(f"/api/missions/{mission_id}").status_code == 200
    gate.set()
    wait_for(lambda: jobs.active_count() == 0)
    assert client.get(f"/api/missions/{mission_id}").status_code == 404
    assert not (tmp_path / "missions" / mission_id).exists()


def test_third_parallel_upload_is_refused(client, clip, gate):
    assert [upload(client, clip).status_code for _ in range(3)] == [202, 202, 429]
    gate.set()
    wait_for(lambda: jobs.active_count() == 0)


def test_a_crash_is_reported_on_the_mission(client, clip, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("secret detail")
        yield
    monkeypatch.setattr(jobs, "iter_pipeline", broken)
    mission_id = upload(client, clip).json()["mission"]["id"]
    failed = wait_for(lambda: (m := client.get(f"/api/missions/{mission_id}").json()["mission"])["status"] == "failed" and m)
    assert failed["status_detail"] == "Processing stopped because of an internal error."


def test_interrupted_missions_are_marked_at_startup(tmp_path, monkeypatch):
    store = SecurityIndexStore(tmp_path / "restart.db")
    store.save_mission(MissionInfo(id="upload_x", title="x", source_type="video", one_line_summary="", created_at="2026-01-01", status="processing"), [], [], [])
    monkeypatch.setattr(main, "store", store)
    with TestClient(main.app) as session:
        mission = session.get("/api/missions/upload_x").json()["mission"]
    assert (mission["status"], mission["status_detail"]) == ("failed", "Interrupted by a restart. Please upload the video again.")


def test_chat_can_add_events_to_a_processed_video(client, clip):
    mission_id = upload(client, clip).json()["mission"]["id"]
    wait_for(lambda: client.get(f"/api/missions/{mission_id}").json()["mission"]["status"] == "ready")
    result = client.post(f"/api/missions/{mission_id}/inject", json={"frame_description": "Man with a gun", "clock_time": "12:05", "zone": "main_gate"})
    assert result.json()["alerts"][0]["rule_id"] == "WEAPON_VISIBLE"
