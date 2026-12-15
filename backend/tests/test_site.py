from fastapi.testclient import TestClient

import app.main as main
from app.demo import demo_packets
from app.schemas import TelemetryPacket


def test_site_lists_every_zone_with_a_position():
    zones = TestClient(main.app).get("/api/site").json()
    assert {"main_gate", "garage", "car_park", "loading_bay", "east_fence"} <= {z["id"] for z in zones}
    assert len({(z["lat"], z["lon"]) for z in zones}) == len(zones)


def test_drone_position_follows_the_zone_unless_gps_is_given():
    by_zone = {p.telemetry.zone: (p.telemetry.lat, p.telemetry.lon) for p in demo_packets("t")}
    assert by_zone["garage"] != by_zone["main_gate"]
    real = TelemetryPacket(timestamp_sec=0, clock_time="12:00", zone="garage", lat=1, lon=2)
    assert (real.lat, real.lon) == (1, 2)


def test_search_by_clock_window_crosses_midnight(demo_store, monkeypatch):
    from app.demo import DEMO_ID
    monkeypatch.setattr(main, "store", demo_store)
    client = TestClient(main.app)
    def find(**params):
        return client.get(f"/api/missions/{DEMO_ID}/search", params=params)
    clocks = [f["clock_time"] for f in find(from_clock="23:59", to_clock="00:00").json()["results"]]
    assert clocks == ["23:59:00", "23:59:15", "00:00:00", "00:00:30"]
    assert sorted(f["clock_time"] for f in find(q="truck", from_clock="23:59", to_clock="00:00").json()["results"]) == ["23:59:00", "23:59:15"]
    assert find(from_clock="25:00", to_clock="00:00").status_code == 422
