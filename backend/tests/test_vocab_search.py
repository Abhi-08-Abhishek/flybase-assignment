import sqlite3

import pytest

from app.demo import DEMO_ID, ensure_demo_mission
from app.schemas import DetectedObject, MissionInfo
from app.vocab import content_terms, vehicle_type

TRUCK_TIMES = ["23:58:00", "23:58:15", "23:59:00", "23:59:15"]


@pytest.mark.parametrize("params", [
    {"query": "show all truck events"},
    {"query": "trucks"},
    {"query": "Ford F-150"},
    {"obj_filter": "truck"},
    {"query": "truck", "mode": "fts"},
])
def test_truck_queries_return_only_truck_frames(demo_store, params):
    hits = demo_store.search_frames(DEMO_ID, **params)
    assert sorted(h.clock_time for h in hits) == TRUCK_TIMES


@pytest.mark.parametrize("query", ["zebra", "was there a fire?", "show all events of car"])
def test_no_evidence_means_no_results(demo_store, query):
    assert demo_store.search_frames(DEMO_ID, query=query) == []


def test_filler_only_query_lists_frames_in_time_order(demo_store):
    hits = demo_store.search_frames(DEMO_ID, query="show all events")
    assert [h.timestamp_sec for h in hits] == sorted(h.timestamp_sec for h in hits)
    assert len(hits) == 9


def test_semantic_mode_returns_similar_text(demo_store):
    hits = demo_store.search_frames(DEMO_ID, query="blue ford", mode="semantic")
    assert "Ford" in hits[0].log_line


@pytest.mark.parametrize("label,expected", [
    ("Blue Ford F150", "truck"), ("F-150", "truck"), ("white pickup", "truck"), ("Silver Sedan", "car"),
    ("White van parked", "van"), ("SUV", "suv"), ("Motorbike", "motorcycle"), ("Vehicle", None),
])
def test_vehicle_type(label, expected):
    assert vehicle_type(label) == expected


def test_content_terms_drop_filler_and_plurals():
    assert content_terms("Show all the Trucks in the video") == ["truck"]
    assert content_terms("buses and people at the gate") == ["bus", "person", "gate"]


def test_outdated_demo_is_replaced_at_startup(demo_store):
    demo_store.save_mission(MissionInfo(
        id="demo_property_patrol_v2", title="old", source_type="simulator", one_line_summary="old", created_at="2025-01-01",
    ), [], [], [])
    ensure_demo_mission(demo_store)
    assert [m.id for m in demo_store.list_missions()] == [DEMO_ID]


def test_object_filter_needs_every_word_on_the_object(demo_store):
    assert demo_store.search_frames(DEMO_ID, obj_filter="blue gate") == []
    assert demo_store.search_frames(DEMO_ID, query="red truck") == []
