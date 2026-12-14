from pathlib import Path
import cv2
import numpy as np
from fastapi.testclient import TestClient

import app.main as main_mod
from app.index.store import SecurityIndexStore


def _make_tiny_mp4(path: Path) -> None:
    w, h = 160, 120
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 4.0, (w, h))
    try:
        for sec in range(4):
            img = np.full((h, w, 3), 45, dtype=np.uint8)
            if sec in (1, 2):
                cv2.rectangle(img, (30 + sec * 20, 40), (75 + sec * 20, 75), (210, 100, 30), -1)
            for _ in range(4):
                writer.write(img)
    finally:
        writer.release()


def test_api_clean_start_simulator_upload_search_qa_and_delete(tmp_path: Path, monkeypatch):
    isolated_store = SecurityIndexStore(tmp_path / "api_test.db")
    isolated_missions = tmp_path / "missions"
    monkeypatch.setattr(main_mod, "store", isolated_store)
    monkeypatch.setattr(main_mod.settings, "missions_dir", str(isolated_missions))

    with TestClient(main_mod.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["missions_count"] == 0

        # Starts completely empty (no dummy default missions)
        assert client.get("/api/missions").json() == []

        # Create simulator mission and inject events
        sim_res = client.post("/api/missions/simulator")
        assert sim_res.status_code == 200
        sim_id = sim_res.json()["mission"]["id"]

        inj1 = client.post(
            f"/api/missions/{sim_id}/inject",
            json={
                "frame_description": "Blue Ford F150 entering main gate",
                "clock_time": "08:14",
                "zone": "main_gate",
            },
        )
        assert inj1.status_code == 200

        inj2 = client.post(
            f"/api/missions/{sim_id}/inject",
            json={
                "frame_description": "Blue Ford F150 spotted at garage",
                "clock_time": "12:00",
                "zone": "garage",
            },
        )
        assert inj2.status_code == 200
        assert any(a["rule_id"] == "REPEAT_VEHICLE_REENTRY" for a in inj2.json()["alerts"])

        inj3 = client.post(
            f"/api/missions/{sim_id}/inject",
            json={
                "frame_description": "Person loitering near main gate",
                "clock_time": "00:01",
                "zone": "main_gate",
            },
        )
        assert inj3.status_code == 200
        assert any(a["severity"] == "CRITICAL" for a in inj3.json()["alerts"])

        # Search for truck events
        search_res = client.get(f"/api/missions/{sim_id}/search?q=Ford%20F150")
        assert search_res.status_code == 200
        assert search_res.json()["total"] >= 1

        # Grounded Q&A agent
        qa_res = client.post(
            f"/api/missions/{sim_id}/qa",
            json={"question": "What objects were in the video?"},
        )
        assert qa_res.status_code == 200
        qa_data = qa_res.json()
        assert "Ford F150" in qa_data["answer"]
        assert len(qa_data["tool_trace"]) >= 1

        # Upload real MP4 clip
        mp4_path = tmp_path / "sample.mp4"
        _make_tiny_mp4(mp4_path)
        with mp4_path.open("rb") as f:
            up_res = client.post(
                "/api/missions/upload",
                data={"title": "Test Upload"},
                files={"video": ("sample.mp4", f, "video/mp4")},
            )
        assert up_res.status_code == 200
        up_id = up_res.json()["mission"]["id"]
        assert up_res.json()["mission"]["total_frames"] == 4

        # Delete mission cleanly
        del_res = client.delete(f"/api/missions/{up_id}")
        assert del_res.status_code == 200

        # Experiments endpoint
        exp_res = client.get("/api/experiments")
        assert exp_res.status_code == 200
        assert len(exp_res.json()["sampling_ablation"]) == 3
