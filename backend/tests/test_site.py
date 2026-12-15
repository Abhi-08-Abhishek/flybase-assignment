from fastapi.testclient import TestClient

import app.main as main
from tests.text_patrol import PATROL_ID


def test_site_lists_every_zone_with_a_position():
    zones = TestClient(main.app).get("/api/site").json()
    assert {"main_gate", "garage", "car_park", "loading_bay", "east_fence"} <= {z["id"] for z in zones}
    assert len({(z["lat"], z["lon"]) for z in zones}) == len(zones)


def test_search_by_clock_window_crosses_midnight(demo_store, monkeypatch):
    monkeypatch.setattr(main, "store", demo_store)
    client = TestClient(main.app)
    def find(**params):
        return client.get(f"/api/missions/{PATROL_ID}/search", params=params)
    clocks = [f["clock_time"] for f in find(from_clock="23:59", to_clock="00:00").json()["results"]]
    assert clocks == ["23:59:00", "23:59:15", "00:00:00", "00:00:30"]
    assert sorted(f["clock_time"] for f in find(q="truck", from_clock="23:59", to_clock="00:00").json()["results"]) == ["23:59:00", "23:59:15"]
    assert find(from_clock="25:00", to_clock="00:00").status_code == 422
