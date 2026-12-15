import json
import sqlite3

from app.index.store import SecurityIndexStore
from app.pipeline.tracker import TemporalEntityTracker
from app.schemas import DetectedObject, TelemetryPacket


def vehicle(label, count=1, **extra):
    return DetectedObject(category="vehicle", label=label, count=count, **extra)


def run(frames):
    tracker = TemporalEntityTracker("t")
    for i, objects in enumerate(frames):
        tracker.update(i, TelemetryPacket(timestamp_sec=i, clock_time="12:00", zone="main_gate"), objects)
    return tracker


def test_label_wording_does_not_create_new_vehicles():
    labels = ["White Van", "White van parked", "Blue Car", "Light blue car", "Blue car parked", "Parked blue sedan"]
    tracks = run([[vehicle(label)] for label in labels]).get_tracks()
    assert sorted(t.display_label for t in tracks) == ["Blue Car", "White Van"]


def test_different_vehicles_stay_different():
    labels = ["Blue Ford F150", "Blue Truck", "Red Truck", "White Van", "Vehicle"]
    assert len(run([[vehicle(label) for label in labels]]).get_tracks()) == 5


def test_two_similar_vans_are_a_count_not_a_visit():
    for frame in ([vehicle("White Van", count=2)], [vehicle("White Van"), vehicle("White van parked")]):
        track = run([frame, [vehicle("White Van")]]).get_tracks()[0]
        assert (track.max_count, track.seen_count) == (2, 1)


def test_known_ref_wins_over_label_and_unknown_ref_is_ignored():
    tracker = run([[vehicle("White Van")], [vehicle("Silver van", track_ref="V1")], [vehicle("Red Truck", track_ref="V9")]])
    assert [(t.ref, t.display_label) for t in tracker.get_tracks()] == [("V1", "White Van"), ("V2", "Red Truck")]


def test_ref_of_another_category_is_ignored():
    tracker = run([[vehicle("White Van")], [DetectedObject(category="person", label="Person", track_ref="V1")]])
    assert {t.ref for t in tracker.get_tracks()} == {"V1", "P1"}


def test_people_count_is_the_most_seen_together():
    people = [DetectedObject(category="person", label="Person in red", count=2), DetectedObject(category="person", label="Person")]
    track = run([people, [DetectedObject(category="person", label="Person")]]).get_tracks()[0]
    assert track.max_count == 3


def test_memory_lists_known_objects_and_survives_snapshot():
    tracker = run([[vehicle("White Van")]])
    restored = TemporalEntityTracker.from_snapshot("t", json.loads(json.dumps(tracker.snapshot())))
    assert "V1" in restored.memory() and "White Van" in restored.memory()
    assert TemporalEntityTracker("t").memory() == "None yet."


def test_database_from_before_the_upgrade_still_opens(tmp_path):
    path = tmp_path / "old.db"
    SecurityIndexStore(path)
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE entity_tracks DROP COLUMN ref")
        conn.execute("ALTER TABLE entity_tracks DROP COLUMN max_count")
    conn.close()
    SecurityIndexStore(path)
    conn = sqlite3.connect(path)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(entity_tracks)")}
    conn.close()
    assert {"ref", "max_count"} <= columns


def test_repeat_visit_alert_follows_the_object_not_its_wording():
    from app.pipeline.alerts import build_alerts_for_frame
    from app.schemas import FrameAnalysis
    tracker = TemporalEntityTracker("t")
    fired = []
    steps = [(0, [vehicle("White Van")]), (10, []), (50, []), (60, [vehicle("Silver van", track_ref="V1")]), (61, [vehicle("White van parked")])]
    for second, objects in steps:
        telemetry = TelemetryPacket(timestamp_sec=second, clock_time="12:00", zone="main_gate")
        counts, dwell = tracker.update(second, telemetry, objects)
        fired += tracker.new_incidents(build_alerts_for_frame("t", 1, telemetry, FrameAnalysis(caption="", objects=objects), counts, dwell))
    assert [a.title for a in fired] == ["White Van seen on 2 separated visits this mission at main gate, 12:00."]


def test_wrong_reference_from_the_model_cannot_merge_two_vehicles():
    tracker = run([[vehicle("White SUV")], [vehicle("Light-blue SUV", track_ref="V1")], [vehicle("Silver SUV", track_ref="V1")]])
    assert [(t.ref, t.display_label) for t in tracker.get_tracks()] == [("V1", "White SUV"), ("V2", "Light-blue SUV")]
