"""The app shows only what a user added: no samples, no invented telemetry, no backup answers."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import errors

import app.llm as llm
import app.main as main
from app.agent.qa import AnswerUnavailable, EvidenceTools, answer_mission_question
from app.index import PostgresIndexStore
from app.pipeline.analyzer import analyze_burst
from app.pipeline.runner import run_packets_through_pipeline
from app.schemas import FramePacket, MissionInfo, TelemetryPacket
from tests.test_jobs import client, clip, upload, wait_for  # noqa: F401  (fixtures)
from tests.text_patrol import PATROL_ID

UNKNOWN = ("lat", "lon", "altitude_m", "battery_pct")


def telemetry(second=0, **known):
    return TelemetryPacket(timestamp_sec=second, clock_time="12:00", zone="garage", **known)


def text_frames(*packets):
    frames, alerts, entities = run_packets_through_pipeline("sim_t", [
        FramePacket(frame_index=i, mission_id="sim_t", telemetry=t, raw_text="Empty perimeter") for i, t in enumerate(packets)
    ], use_vlm=False)
    return frames, alerts, entities


def patrol(store, mission_id, frames=(), alerts=(), entities=()):
    store.save_mission(MissionInfo(id=mission_id, title="t", source_type="simulator", one_line_summary="", created_at="2025-01-01"), list(frames), list(alerts), list(entities))


# No samples

def test_a_new_database_is_empty(client):  # noqa: F811
    assert client.get("/api/missions").json() == []


def test_samples_of_older_versions_are_removed_at_startup(tmp_path, monkeypatch, pg_store):
    monkeypatch.setattr(main, "store", pg_store)
    monkeypatch.setattr(main.settings, "missions_dir", str(tmp_path))
    for mission_id in ("demo_property_patrol_v4", "demo_car_park_v1", "upload_a", "sim_b"):
        patrol(pg_store, mission_id)
        (tmp_path / mission_id).mkdir()
    with TestClient(main.app) as session:
        assert {m["id"] for m in session.get("/api/missions").json()} == {"upload_a", "sim_b"}
    assert {p.name for p in tmp_path.iterdir()} == {"upload_a", "sim_b"}


# No invented telemetry

def test_missing_telemetry_stays_empty():
    packet = telemetry()
    assert [getattr(packet, name) for name in UNKNOWN] == [None] * 4 and packet.drone_mode == ""


def test_unknown_battery_and_altitude_raise_no_alert_but_given_ones_do():
    assert text_frames(telemetry())[1] == []
    assert {a.rule_id for a in text_frames(telemetry(battery_pct=20, altitude_m=2))[1]} == {"LOW_BATTERY_RTH", "ALTITUDE_ANOMALY"}


@pytest.mark.parametrize("batteries, expected", [([None, 40, None, 18], "Lowest battery: 18%"), ([None, None], "No battery or altitude was given for this patrol.")])
def test_drone_status_uses_only_given_values(pg_store, batteries, expected):
    patrol(pg_store, "sim_t", *text_frames(*(telemetry(i * 15, battery_pct=b) for i, b in enumerate(batteries))))
    answer = EvidenceTools(pg_store, pg_store.get_mission_detail("sim_t")).get_drone_status()
    assert expected in answer and "Altitude:" not in answer


def test_the_ai_is_told_the_altitude_only_when_it_is_known(tmp_path, monkeypatch):
    image = tmp_path / "f.jpg"
    image.write_bytes(b"jpeg")
    prompts = []
    monkeypatch.setattr(llm, "generate", lambda contents, _: prompts.append(str(contents)) or SimpleNamespace(text='{"frames": []}'))
    for known in ({}, {"altitude_m": 25}):
        analyze_burst([FramePacket(frame_index=0, mission_id="t", image_path=str(image), telemetry=telemetry(**known))], "None yet.")
    assert "altitude" not in prompts[0].split("Frame 0:")[1].split("\n")[0] and "altitude 25 m" in prompts[1]


def test_a_table_of_an_older_version_accepts_empty_values(pg_store):
    with pg_store._connect() as conn:
        for column in UNKNOWN:
            conn.execute(f"ALTER TABLE frame_events ALTER COLUMN {column} SET NOT NULL")
    newer = PostgresIndexStore(pg_store.database_url, vectors=pg_store.vectors, schema=pg_store.schema)
    try:
        patrol(newer, "sim_t", *text_frames(telemetry()))
        saved = newer.get_mission_detail("sim_t").frames[0]
    finally:
        newer.close()
    assert [getattr(saved, name) for name in UNKNOWN] == [None] * 4


def test_a_typed_event_keeps_only_what_was_typed(client):  # noqa: F811
    mission = client.post("/api/missions/simulator").json()["mission"]["id"]
    frame = client.post(f"/api/missions/{mission}/inject", json={"frame_description": "Blue truck", "clock_time": "12:00", "zone": "garage"}).json()["frame"]
    assert [frame[name] for name in UNKNOWN] == [None] * 4 and frame["motion_score"] == 0


def test_an_upload_needs_a_zone_and_a_start_time(client, clip):  # noqa: F811
    reply = client.post("/api/missions/upload", data={"title": "Clip"}, files={"video": ("clip.mp4", clip, "video/mp4")})
    assert reply.status_code == 400 and reply.json()["detail"] == "Please choose the zone and the start time of the video."


# No backup answers

def test_upload_without_ai_is_refused(client, clip, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.settings, "gemini_api_key", "")
    reply = upload(client, clip)
    assert reply.status_code == 503
    assert reply.json()["detail"] == "AI vision is not set up on this server, so videos cannot be analysed."
    assert client.get("/api/missions").json() == []


def finished(client, clip):  # noqa: F811
    mission = upload(client, clip).json()["mission"]["id"]
    return wait_for(lambda: (d := client.get(f"/api/missions/{mission}").json())["mission"]["status"] != "processing" and d)


def test_a_patrol_fails_when_the_ai_analysed_nothing(client, clip, monkeypatch):  # noqa: F811
    def refuse(*_):
        raise errors.ClientError(429, {})
    monkeypatch.setattr(llm, "generate", refuse)
    mission = finished(client, clip)["mission"]
    assert mission["status"] == "failed"
    assert mission["status_detail"] == "The AI could not analyse any frame (rate limit)."
    assert mission["one_line_summary"] == "No summary, because the analysis did not finish."


def test_a_partly_analysed_patrol_is_ready_and_says_what_is_missing(client, clip, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main.settings, "burst_size", 1)
    working, calls = llm.generate, []

    def sometimes(contents, config):
        calls.append(1)
        if len(calls) == 1:
            raise errors.ClientError(400, {})
        return working(contents, config)
    monkeypatch.setattr(llm, "generate", sometimes)
    detail = finished(client, clip)
    assert detail["mission"]["status"] == "ready"
    assert detail["frames"][0]["analyzer_mode"] == "unavailable" and "vlm" in {f["analyzer_mode"] for f in detail["frames"]}


class Chat:
    """Gemini chat that gives the prepared answers, and calls a lookup only when told to."""

    def __init__(self, monkeypatch, *answers):
        self.answers, self.sent = list(answers), []
        monkeypatch.setattr(llm, "get_client", lambda: SimpleNamespace(chats=SimpleNamespace(create=self.create)))
        monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: True)

    def create(self, model, config, history):
        self.tools = config.tools
        return self

    def send_message(self, message):
        self.sent.append(message)
        looked_up, text = self.answers.pop(0)
        if looked_up:
            self.tools[0]("truck")
        return SimpleNamespace(text=text)


def test_question_without_an_ai_answer_is_an_error(demo_store, monkeypatch):
    monkeypatch.setattr(main, "store", demo_store)
    web = TestClient(main.app)
    ask = {"question": "What objects were in the video?"}
    no_key = web.post(f"/api/missions/{PATROL_ID}/qa", json=ask)
    assert (no_key.status_code, no_key.json()["detail"]) == (503, "AI is not set up on this server, so questions cannot be answered.")

    def busy(**_):
        raise errors.ServerError(503, {})
    monkeypatch.setattr(llm, "get_client", lambda: SimpleNamespace(chats=SimpleNamespace(create=busy)))
    reply = web.post(f"/api/missions/{PATROL_ID}/qa", json=ask)
    assert (reply.status_code, reply.json()["detail"]) == (503, "The AI could not answer now (AI service busy). Please try again in a minute.")


def test_an_answer_without_a_lookup_is_asked_again_once(demo_store, monkeypatch):
    chat = Chat(monkeypatch, (False, "A truck, I guess."), (True, "A blue truck."))
    assert answer_mission_question(demo_store, PATROL_ID, "What was seen?").answer == "A blue truck."
    assert len(chat.sent) == 2
    Chat(monkeypatch, (False, "Hello!"), (False, "Hello!"))
    with pytest.raises(AnswerUnavailable, match="Please ask about this patrol"):
        answer_mission_question(demo_store, PATROL_ID, "hi")


# The default video: chosen by the user with one click and really analysed

def test_the_default_video_is_analysed_like_an_upload(client):  # noqa: F811
    place = '[{"timestamp_sec": 0, "clock_time": "17:40", "zone": "car_park"}]'
    reply = client.post("/api/missions/upload", data={"title": "Car park", "telemetry_json": place, "use_default_video": "true"})
    assert reply.status_code == 202, reply.text
    mission = reply.json()["mission"]["id"]
    detail = wait_for(lambda: (d := client.get(f"/api/missions/{mission}").json())["mission"]["status"] != "processing" and d)
    assert detail["mission"]["status"] == "ready" and len(detail["frames"]) == 54
    assert detail["mission"]["video_url"]


def test_an_upload_without_any_video_is_refused(client):  # noqa: F811
    reply = client.post("/api/missions/upload", data={"title": "t", "telemetry_json": '[{"timestamp_sec": 0, "clock_time": "17:40", "zone": "car_park"}]'})
    assert reply.status_code == 400 and reply.json()["detail"] == "Please choose a video file."
