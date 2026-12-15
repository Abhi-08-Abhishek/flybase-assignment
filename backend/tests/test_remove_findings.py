"""An operator can remove a wrong object or alert; the log keeps the original text."""
from tests.test_jobs import client  # noqa: F401  (fixture)


def typed(client, *events):  # noqa: F811
    mission = client.post("/api/missions/simulator").json()["mission"]["id"]
    for text, clock in events:
        assert client.post(f"/api/missions/{mission}/inject", json={"frame_description": text, "clock_time": clock, "zone": "garage"}).status_code == 200
    return f"/api/missions/{mission}"


def labels(detail):
    return {e["display_label"]: e["ref"] for e in detail["entities"]}


def test_a_removed_alert_is_gone_and_can_be_raised_again(client):  # noqa: F811
    url = typed(client, ("Fire at garage", "15:10"))
    alert = client.get(url).json()["alerts"][0]
    detail = client.delete(f"{url}/alerts/{alert['id']}").json()
    assert detail["alerts"] == [] and "no alerts" in detail["mission"]["one_line_summary"]
    assert client.get(url).json()["mission"]["alert_count"] == 0
    assert client.delete(f"{url}/alerts/{alert['id']}").status_code == 404
    again = client.post(f"{url}/inject", json={"frame_description": "Fire at garage", "clock_time": "15:11", "zone": "garage"}).json()
    assert [a["rule_id"] for a in again["alerts"]] == ["FIRE_SMOKE"]


def test_a_removed_object_leaves_the_list_the_frames_and_the_memory(client):  # noqa: F811
    url = typed(client, ("Red car and white van parked", "10:00"), ("Red car parked", "10:01"))
    detail = client.delete(f"{url}/objects/{labels(client.get(url).json())['Red Car']}").json()
    assert set(labels(detail)) == {"White Van"}
    assert {o["label"] for f in detail["frames"] for o in f["objects"]} == {"White Van"}
    assert "Red Car" not in detail["mission"]["one_line_summary"]
    assert "Red Car" in detail["frames"][1]["log_line"]  # The log stays as it was written.
    assert client.get(f"{url}/search", params={"object_tag": "red car"}).json()["total"] == 0
    after = client.post(f"{url}/inject", json={"frame_description": "Blue truck parked", "clock_time": "10:02", "zone": "garage"}).json()
    assert {e["display_label"] for e in after["entities"]} == {"White Van", "Blue Truck"}
    assert len({e["ref"] for e in after["entities"]}) == 2
    assert client.delete(f"{url}/objects/V99").status_code == 404


def test_findings_of_another_patrol_are_not_removed(client):  # noqa: F811
    first, second = typed(client, ("Fire at garage", "15:10")), typed(client, ("Red car parked", "10:00"))
    alert = client.get(first).json()["alerts"][0]["id"]
    assert client.delete(f"{second}/alerts/{alert}").status_code == 404
    assert len(client.get(first).json()["alerts"]) == 1
