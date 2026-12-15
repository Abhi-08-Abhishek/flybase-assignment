"""Problems found by the final review, each as a visitor would meet it."""
import json
import threading
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from google.genai import errors

import app.llm as llm
import app.main as main
import app.pipeline.sampler as sampler
from app.agent.qa import answer_mission_question
from app.demo import CAR_PARK_ID, DEMO_ID, ensure_demo_missions
from app.index.store import SecurityIndexStore
from app.pipeline.analyzer import analyze_burst
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, TelemetryPacket
from tests.test_jobs import client, clip, upload, wait_for  # noqa: F401  (fixtures)


@pytest.fixture
def sim(client):  # noqa: F811
    mission = client.post("/api/missions/simulator").json()["mission"]["id"]

    def inject(text, clock="12:00", zone="main_gate"):
        response = client.post(f"/api/missions/{mission}/inject", json={"frame_description": text, "clock_time": clock, "zone": zone})
        assert response.status_code == 200, response.text
        return response.json()
    return inject


def rules(reply):
    return [a["rule_id"] for a in reply["alerts"]]


def visits(reply):
    return {e["display_label"]: e["seen_count"] for e in reply["entities"]}


# C1: visits and repeated incidents

@pytest.mark.parametrize("events", [
    [("Blue Ford F150 entering main gate", "08:00"), ("Blue Ford F150 entering main gate", "17:00")],
    [("Blue Ford F150 entering main gate", "08:00"), ("Blue Ford F150 entering main gate", "21:00")],
    [("Blue Ford F150 entering", "08:00"), ("Blue Ford F150 leaving", "08:30"), ("Blue Ford F150 entering", "17:00")],
    [("Blue Ford F150 entering", "08:00"), ("Blue Ford F150 leaving", "08:30"), ("Blue Ford F150 parked", "08:40")],
])
def test_a_truck_that_comes_back_is_a_second_visit(sim, events):
    for text, clock in events:
        reply = sim(text, clock)
    assert visits(reply) == {"Blue Ford F150": 2}
    assert rules(reply) == ["REPEAT_VEHICLE_REENTRY"]


@pytest.mark.parametrize("events", [
    [("Blue Ford F150 parked", "08:00", "garage"), ("Blue Ford F150 parked", "11:00", "garage")],
    [("Blue Ford F150 entering main gate", "08:00", "main_gate"), ("Blue Ford F150 entering garage", "08:10", "garage")],
    [("Blue Ford F150 leaving garage", "08:00", "garage"), ("Blue Ford F150 leaving main gate", "08:02", "main_gate")],
    [("White van parked", "08:00", "main_gate"), ("White van parked, blue truck entering", "08:10", "main_gate")],
])
def test_staying_or_moving_around_is_still_one_visit(sim, events):
    for event in events:
        reply = sim(*event)
    assert set(visits(reply).values()) == {1}


def test_the_same_danger_hours_later_is_a_new_alert(sim):
    assert rules(sim("Fire at garage", "15:10", "garage")) == ["FIRE_SMOKE"]
    assert rules(sim("Fire at garage", "15:11", "garage")) == []
    assert rules(sim("Fire at garage", "18:10", "garage")) == ["FIRE_SMOKE"]


# C2: typed emergencies

@pytest.mark.parametrize("text, rule", [
    ("No person visible, fire at garage", "FIRE_SMOKE"),
    ("No vehicles, smoke and fire at garage", "FIRE_SMOKE"),
    ("No people, a man climbing the fence", "PERIMETER_BREACH"),
    ("Man without helmet climbing the fence", "PERIMETER_BREACH"),
    ("Intruder at gate", "PERIMETER_BREACH"),
    ("Robber at gate", "PERIMETER_BREACH"),
    ("Two thieves near the loading bay", "PERIMETER_BREACH"),
    ("Explosion at garage", "EXPLOSION"),
    ("Gas leak near the garage", "GAS_LEAK"),
])
def test_typed_emergency_raises_its_alert(sim, text, rule):
    reply = sim(text)
    assert rules(reply) == [rule]
    assert "clear" not in reply["frame"]["log_line"].lower()


@pytest.mark.parametrize("text", [
    "No person or vehicle visible", "No people, vehicles, or animals visible", "No smoke, fire or people visible",
    "No intruder visible", "Empty perimeter", "All clear at the gate", "Nobody at the garage", "Garage with no vehicles",
    "Gate without security guard", "No explosion, no gas leak", "Nothing to report", "Quiet night at the fence",
])
def test_negative_or_empty_scene_is_clear_without_alert(sim, text):
    reply = sim(text)
    assert reply["alerts"] == [] and reply["entities"] == []
    assert reply["frame"]["log_line"] == "Perimeter clear at main gate, 12:00."


def test_unknown_wording_is_never_called_clear(sim):
    reply = sim("Strange humming near the transformer")
    assert reply["frame"]["log_line"] == 'Unrecognised observation at main gate, 12:00: "Strange humming near the transformer".'
    assert reply["frame"]["activity"] == "unknown"


# I1: search on the real-video sample

@pytest.fixture
def samples(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "missions_dir", str(tmp_path / "missions"))
    store = SecurityIndexStore(tmp_path / "s.db")
    ensure_demo_missions(store)
    return store


@pytest.mark.parametrize("query, category, word", [
    ("car", "vehicle", "car"), ("show all car events", "vehicle", "car"), ("person", "person", ""),
    ("people in the car park", "person", ""), ("vehicle", "vehicle", ""),
])
def test_object_search_only_returns_frames_with_that_object(samples, query, category, word):
    hits = samples.search_frames(CAR_PARK_ID, query=query)
    assert hits
    assert all(any(o.category == category and word in o.label.lower() for o in h.objects) for h in hits)


def test_the_car_park_can_still_be_searched_as_a_place(samples):
    assert len(samples.search_frames(CAR_PARK_ID, query="car park")) == 50


def test_offline_vehicle_question_names_only_that_vehicle(samples):
    answer = answer_mission_question(samples, CAR_PARK_ID, "How many times did the White Car enter?").answer
    assert "White Car" in answer and "Bicycle" not in answer and "Blue Car" not in answer
    answer = answer_mission_question(samples, CAR_PARK_ID, "How many people were in the car park?").answer
    assert "Person" in answer and "Car:" not in answer


# I2 and I8: the AI refuses, or the daily budget is used up

class Refusing:
    def __init__(self, error):
        self.calls = 0
        self.models = self
        self.error = error

    def generate_content(self, **_):
        self.calls += 1
        raise self.error


@pytest.fixture
def fresh_llm(monkeypatch):
    monkeypatch.setattr(llm, "_paused_until", 0.0)
    monkeypatch.setattr(llm, "_spent", ["", 0])
    monkeypatch.setattr(llm, "limiter", llm.RateLimiter(0))


@pytest.mark.parametrize("error", [errors.ClientError(429, {}), errors.ServerError(503, {})])
def test_after_a_refusal_the_next_calls_fail_at_once(fresh_llm, monkeypatch, error):
    refusing = Refusing(error)
    monkeypatch.setattr(llm, "get_client", lambda: refusing)
    for _ in range(5):
        with pytest.raises(Exception) as caught:
            llm.generate("x", None)
    assert refusing.calls == 1
    assert llm.describe_error(caught.value) in ("rate limit", "AI service busy")


def test_one_bad_request_does_not_pause_the_ai(fresh_llm, monkeypatch):
    refusing = Refusing(errors.ClientError(400, {}))
    monkeypatch.setattr(llm, "get_client", lambda: refusing)
    for _ in range(2):
        with pytest.raises(errors.ClientError):
            llm.generate("x", None)
    assert refusing.calls == 2


def test_questions_retry_once_and_wait_briefly(demo_store, fresh_llm, monkeypatch):
    seen = {}

    def create(model, config, history):
        seen["config"] = config
        raise errors.ServerError(503, {})
    monkeypatch.setattr(llm, "get_client", lambda: SimpleNamespace(chats=SimpleNamespace(create=create)))
    result = answer_mission_question(demo_store, DEMO_ID, "show all truck events")
    assert result.mode == "grounded_fallback" and result.citations
    options = seen["config"].http_options
    assert options.retry_options.attempts == 2 and options.timeout <= 20000


def test_daily_limit_stops_further_calls(fresh_llm, monkeypatch):
    monkeypatch.setattr(llm.settings, "gemini_daily_calls", 2)
    working = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: "ok"))
    monkeypatch.setattr(llm, "get_client", lambda: working)
    assert [llm.generate("x", None) for _ in range(2)] == ["ok", "ok"]
    with pytest.raises(llm.RateLimited):
        llm.generate("x", None)


# I3: large videos

def test_decoder_threads_are_limited_and_frames_are_reduced_before_analysis(tmp_path, monkeypatch):
    path = tmp_path / "big.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 5, (1920, 1080))
    for i in range(10):
        writer.write(np.full((1080, 1920, 3), i * 20, np.uint8))
    writer.release()
    widths, threads = [], []
    original, capture = sampler._compute_frame_delta_and_boxes, cv2.VideoCapture
    monkeypatch.setattr(sampler, "_compute_frame_delta_and_boxes", lambda prev, frame: widths.append(frame.shape[1]) or original(prev, frame))
    monkeypatch.setattr(sampler.cv2, "VideoCapture", lambda *args: threads.append(args[-1]) or capture(*args))
    packets, _ = sampler.sample_video_keyframes(path, "m", [], tmp_path / "frames")
    assert len(packets) == 2 and set(widths) == {960}
    assert threads == [[cv2.CAP_PROP_N_THREADS, 2]]


def test_videos_are_decoded_one_at_a_time(client, clip, monkeypatch):  # noqa: F811
    running, most = 0, 0
    original = main.sample_video_keyframes

    def slow(**kwargs):
        nonlocal running, most
        running += 1
        most = max(most, running)
        time.sleep(0.2)
        try:
            return original(**kwargs)
        finally:
            running -= 1
    monkeypatch.setattr(main, "sample_video_keyframes", slow)
    replies = []
    threads = [threading.Thread(target=lambda: replies.append(upload(client, clip).status_code)) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert replies == [202, 202] and most == 1


def test_unreadable_and_oversized_videos_get_a_plain_message(client, tmp_path):  # noqa: F811
    reply = upload(client, b"not a video")
    assert reply.status_code == 400 and reply.json()["detail"] == "This file is not a readable video. Please choose an MP4 file."
    path = tmp_path / "wide.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 5, (4800, 64))
    for _ in range(6):
        writer.write(np.zeros((64, 4800, 3), np.uint8))
    writer.release()
    reply = upload(client, path.read_bytes())
    assert reply.status_code == 400 and reply.json()["detail"] == "Video is larger than 4K. Please choose a smaller version."


# I4: disk space

def test_oldest_uploads_make_room_but_samples_stay(client, clip, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.settings, "max_stored_uploads", 2)
    ids = []
    for _ in range(3):
        ids.append(upload(client, clip).json()["mission"]["id"])
        wait_for(lambda: client.get(f"/api/missions/{ids[-1]}").json()["mission"]["status"] == "ready")
    stored = {m["id"] for m in client.get("/api/missions").json()}
    assert ids[0] not in stored and {*ids[1:], DEMO_ID, CAR_PARK_ID} <= stored
    assert not (main.settings.resolved_missions_dir / ids[0]).exists()


def test_too_large_upload_is_refused_before_it_is_received(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.settings, "max_upload_mb", 1)
    response = client.post("/api/missions/upload", content=b"", headers={"content-length": str(5 * 1024 * 1024)})
    assert response.status_code == 413 and response.json()["detail"] == "Video must be at most 1 MB."


# I5: the buttons show the frames the answer names

def test_frames_named_in_the_answer_come_first(samples, monkeypatch):
    monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: True)
    named = []

    class Chat:
        def send_message(self, _):
            self.tools[0]("person")
            named.append(list(self.tools[0].__self__.citations)[-1])
            return SimpleNamespace(text=f"A person is seen [Frame #{named[0]} @ 17:40:49].")
    chat = Chat()

    def create(model, config, history):
        chat.tools = config.tools
        return chat
    monkeypatch.setattr(llm, "get_client", lambda: SimpleNamespace(chats=SimpleNamespace(create=create)))
    result = answer_mission_question(samples, CAR_PARK_ID, "Who was there?")
    assert result.mode == "agent_tools" and len(result.citations) == 6
    assert result.citations[0].frame_id == named[0]


# M3, raised to important: it loses six frames at once

def test_one_invalid_frame_does_not_lose_the_others(tmp_path, monkeypatch):
    image = tmp_path / "f.jpg"
    image.write_bytes(b"jpeg")
    packets = [FramePacket(frame_index=i, mission_id="t", image_path=str(image), telemetry=TelemetryPacket(timestamp_sec=i, clock_time="14:00", zone="main_gate")) for i in range(2)]
    frames = [{"frame_number": i, "caption": "A van.", "activity": "parked", "person_behavior": "none", "hazards": [],
               "objects": [{"category": "vehicle", "color": "white", "label": "White Van", "count": i, "confidence": 0.9}]} for i in range(2)]
    monkeypatch.setattr(llm, "generate", lambda *_: SimpleNamespace(text=json.dumps({"frames": frames})))
    result = analyze_burst(packets, "None yet.")
    assert [result[i].analyzer_mode for i in range(2)] == ["unavailable", "vlm"]


# Seen in a live run: the AI called a group "loitering" after eight seconds

def _video_alerts(tmp_path, monkeypatch, seconds):
    image = tmp_path / "f.jpg"
    image.write_bytes(b"jpeg")
    packets = [FramePacket(frame_index=s, mission_id="t", image_path=str(image),
                           telemetry=TelemetryPacket(timestamp_sec=s, clock_time=f"12:00:{s:02d}", zone="main_gate")) for s in seconds]

    def answer(contents, _):
        numbers = [int(part.split()[1].rstrip(":")) for part in contents[1:] if isinstance(part, str)]
        return SimpleNamespace(text=json.dumps({"frames": [{
            "frame_number": n, "caption": "People stand near a sign.", "activity": "people_gathering", "person_behavior": "loitering", "hazards": [],
            "objects": [{"category": "person", "label": "Person", "count": 7, "confidence": 0.9}]} for n in numbers]}))
    monkeypatch.setattr(llm, "generate", answer)
    frames, alerts, _ = run_packets_through_pipeline("t", packets)
    return frames, alerts


def test_ai_wording_alone_does_not_raise_a_loitering_alert(tmp_path, monkeypatch):
    frames, alerts = _video_alerts(tmp_path, monkeypatch, range(0, 11, 2))
    assert alerts == []
    assert frames[-1].log_line == "7 people spotted at main gate, 12:00:10."


def test_people_who_really_stay_30_seconds_raise_it(tmp_path, monkeypatch):
    _, alerts = _video_alerts(tmp_path, monkeypatch, range(0, 41, 8))
    assert [(a.rule_id, a.clock_time) for a in alerts] == [("ZONE_LOITERING", "12:00:32")]


def test_summary_of_one_event_is_singular(sim):
    assert sim("Blue Ford F150 spotted at garage")["one_line_summary"].startswith("Over 1 frame at main gate")
