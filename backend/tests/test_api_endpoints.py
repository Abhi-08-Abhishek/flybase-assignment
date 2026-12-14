from pathlib import Path
from fastapi.testclient import TestClient
import app.main as main_mod
from app.index.store import SecurityIndexStore


def test_api_missions_search_inject_qa_and_experiments(tmp_path: Path, monkeypatch):
    isolated_store = SecurityIndexStore(tmp_path / "api_test.db")
    isolated_missions = tmp_path / "missions"
    monkeypatch.setattr(main_mod, "store", isolated_store)
    monkeypatch.setattr(main_mod.settings, "missions_dir", str(isolated_missions))

    with TestClient(main_mod.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        missions = client.get("/api/missions").json()
        assert len(missions) >= 3
        ids = {m["id"] for m in missions}
        assert "daytime_vehicle_patrol" in ids
        assert "midnight_gate_loiter" in ids
        assert "simulator_sandbox" in ids

        # Search for truck events in daytime patrol
        search_res = client.get("/api/missions/daytime_vehicle_patrol/search?q=Ford%20F150")
        assert search_res.status_code == 200
        assert search_res.json()["total"] >= 1

        # Grounded Q&A agent
        qa_res = client.post(
            "/api/missions/daytime_vehicle_patrol/qa",
            json={"question": "What objects were in the video?"},
        )
        assert qa_res.status_code == 200
        qa_data = qa_res.json()
        assert "Ford F150" in qa_data["answer"]
        assert len(qa_data["tool_trace"]) >= 1
        assert len(qa_data["citations"]) >= 1

        # Inject a midnight loitering event into simulator_sandbox
        inj_res = client.post(
            "/api/missions/simulator_sandbox/inject",
            json={
                "frame_description": "Person loitering near main gate",
                "clock_time": "00:04",
                "zone": "main_gate",
            },
        )
        assert inj_res.status_code == 200
        inj_data = inj_res.json()
        assert any(a["severity"] == "CRITICAL" for a in inj_data["alerts"])

        # Experiments endpoint
        exp_res = client.get("/api/experiments")
        assert exp_res.status_code == 200
        assert len(exp_res.json()["sampling_ablation"]) == 3
