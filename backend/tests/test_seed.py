import pytest
from fastapi.testclient import TestClient

import app.llm as llm
import app.main as main
from app.demo import CAR_PARK_ID, DEMO_ID, ensure_demo_missions
from app.index.store import SecurityIndexStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Sample missions must not call Gemini")
    monkeypatch.setattr(llm, "generate", forbidden)
    monkeypatch.setattr(main, "store", SecurityIndexStore(tmp_path / "seed.db"))
    with TestClient(main.app) as session:
        yield session


def test_new_database_has_the_simulated_and_the_real_video_sample(client):
    missions = {m["id"]: m for m in client.get("/api/missions").json()}
    assert set(missions) == {DEMO_ID, CAR_PARK_ID}
    assert all(m["is_demo"] and m["status"] == "ready" for m in missions.values())
    assert missions[CAR_PARK_ID]["source_type"] == "video"
    detail = client.get(f"/api/missions/{CAR_PARK_ID}").json()
    assert len(detail["frames"]) == 54
    assert {f["analyzer_mode"] for f in detail["frames"]} == {"vlm", "cached"}
    assert "gemini" in detail["mission"]["status_detail"]
    assert client.get(detail["frames"][15]["image_url"]).status_code == 200
    assert client.get(detail["mission"]["video_url"]).status_code == 200


def test_samples_are_read_only_and_searchable(client):
    assert client.delete(f"/api/missions/{CAR_PARK_ID}").status_code == 403
    hits = client.get(f"/api/missions/{CAR_PARK_ID}/search", params={"q": "bicycle"}).json()["results"]
    assert hits and all(any("Bicycle" in o["label"] for o in h["objects"]) for h in hits)


def test_second_start_keeps_samples_and_restores_lost_media(client):
    import shutil
    media = main.settings.resolved_missions_dir / CAR_PARK_ID
    shutil.rmtree(media)
    ensure_demo_missions(main.store)
    assert (media / "patrol.mp4").exists() and len(main.store.list_missions()) == 2
