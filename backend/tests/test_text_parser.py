import pytest

from app.pipeline.analyzer import parse_text_heuristically
from app.schemas import FramePacket, TelemetryPacket


def parse(text, clock="12:00", zone="main_gate"):
    return parse_text_heuristically(FramePacket(
        frame_index=0, mission_id="t", raw_text=text,
        telemetry=TelemetryPacket(timestamp_sec=0, clock_time=clock, zone=zone),
    ))


@pytest.mark.parametrize("text,expected", [
    ("Blue truck and white van at gate", [("Blue Truck", 1), ("White Van", 1)]),
    ("Person in blue shirt next to white van", [("White Van", 1), ("Person", 1)]),
    ("Yellow truck at gate", [("Yellow Truck", 1)]),
    ("Orange motorcycle at gate", [("Orange Motorcycle", 1)]),
    ("White bus and bicycle", [("White Bus", 1), ("Bicycle", 1)]),
    ("Three people walking", [("Person", 3)]),
    ("Two white vans parked", [("White Van", 2)]),
    ("Blue Ford F150 spotted at garage", [("Blue Ford F150", 1)]),
    ("Blue Ford F-150 pickup truck", [("Blue Ford F150", 1)]),
    ("A man and a woman near the gate", [("Person", 2)]),
    ("Two dogs near a parcel", [("Dog", 2), ("Parcel", 1)]),
    ("Security guard beside a silver sedan", [("Silver Sedan", 1), ("Person", 1)]),
    ("A scarlet wall", []),
])
def test_all_objects_with_own_colour_and_count(text, expected):
    assert [(o.label, o.count) for o in parse(text).objects] == expected


def test_log_line_names_every_object():
    assert parse("Blue truck and white van at gate").log_line == "Blue Truck and White Van spotted at main gate, 12:00."
    assert parse("Three people walking").log_line == "3 people spotted at main gate, 12:00."
    assert parse("Blue Ford F150 spotted at garage", zone="garage").log_line == "Blue Ford F150 spotted at garage, 12:00."


def test_loitering_belongs_to_the_person_not_the_vehicle():
    assert parse("Person loitering near white van", "00:01").log_line == "Person loitering at main gate, 00:01. Also visible: White Van."
