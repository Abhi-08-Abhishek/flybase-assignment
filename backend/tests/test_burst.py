import json
from types import SimpleNamespace

import pytest

import app.llm as llm
from app.pipeline.analyzer import analyze_burst
from app.pipeline.runner import iter_pipeline, run_packets_through_pipeline
from app.schemas import FramePacket, TelemetryPacket


@pytest.fixture
def packets(tmp_path):
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"jpeg")
    return [FramePacket(
        frame_index=i, mission_id="t", image_path=str(image),
        telemetry=TelemetryPacket(timestamp_sec=i * 2, clock_time=f"14:00:{i * 2:02d}", zone="main_gate"),
    ) for i in range(12)]


def reply(number, **extra):
    return {"frame_number": number, "caption": "A white van is parked.", "activity": "parked", "person_behavior": "none", "hazards": [],
            "objects": [{"category": "vehicle", "color": "white", "label": "White van parked", "count": 1, "confidence": 0.9, "track_ref": None}], **extra}


class FakeGemini:
    def __init__(self, monkeypatch, answer):
        self.prompts = []
        self.answer = answer
        monkeypatch.setattr(llm, "generate", self.generate)

    def generate(self, contents, config):
        self.prompts.append(" ".join(part for part in contents if isinstance(part, str)))
        result = self.answer(len(self.prompts))
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(text=json.dumps({"frames": result}))


def test_twelve_frames_need_two_calls_and_the_second_knows_the_van(monkeypatch, packets):
    gemini = FakeGemini(monkeypatch, lambda call: [reply(i) for i in (range(6) if call == 1 else range(6, 12))])
    frames, _, entities = run_packets_through_pipeline("t", packets)
    assert len(gemini.prompts) == 2
    assert "None yet." in gemini.prompts[0]
    assert "V1: White Van" in gemini.prompts[1]
    assert [(e.display_label, e.seen_count) for e in entities] == [("White Van", 1)]
    assert frames[0].log_line == "White Van spotted at main gate, 14:00:00."
    assert frames[0].analyzer_mode == "vlm"


def test_missing_duplicate_and_unknown_frames(monkeypatch, packets):
    answer = [reply(0, caption="first"), reply(0, caption="second"), reply(2), reply(99)]
    FakeGemini(monkeypatch, lambda call: answer)
    result = analyze_burst(packets[:3], "None yet.")
    assert sorted(result) == [0, 1, 2]
    assert result[0].caption == "first"
    assert result[1].analyzer_mode == "unavailable" and result[2].analyzer_mode == "vlm"


def test_failed_call_only_loses_its_own_burst_and_says_why(monkeypatch, packets):
    from google.genai import errors
    FakeGemini(monkeypatch, lambda call: errors.ClientError(429, {"error": {}}) if call == 1 else [reply(i) for i in range(6, 12)])
    frames, alerts, _ = run_packets_through_pipeline("t", packets)
    assert [f.analyzer_mode for f in frames] == ["unavailable"] * 6 + ["vlm"] * 6
    assert "rate limit" in frames[0].caption
    assert alerts == []


def test_hazards_from_the_model_reach_the_rules_but_loitering_needs_time(monkeypatch, packets):
    person = [{"category": "person", "color": None, "label": "Person in red jacket", "count": 2, "confidence": 0.9, "track_ref": None},
              {"category": "person", "color": None, "label": "Person in black", "count": 1, "confidence": 0.9, "track_ref": None}]
    FakeGemini(monkeypatch, lambda call: [reply(0, objects=person, hazards=["smoke"]), reply(1, objects=person, person_behavior="loitering")])
    frames, alerts, _ = run_packets_through_pipeline("t", packets[:2])
    assert {a.rule_id for a in alerts} == {"FIRE_SMOKE"}
    assert frames[1].log_line == "3 people spotted at main gate, 14:00:02."


def test_invalid_reply_is_unavailable(monkeypatch, packets):
    FakeGemini(monkeypatch, lambda call: [{"frame_number": 0}])
    assert analyze_burst(packets[:1], "None yet.")[0].analyzer_mode == "unavailable"


def test_blocks_arrive_one_burst_at_a_time(monkeypatch, packets):
    gemini = FakeGemini(monkeypatch, lambda call: [reply(i) for i in range(12)])
    packets[1] = packets[1].model_copy(update={"is_keyframe": False})
    blocks = iter_pipeline("t", packets)
    first = next(blocks)
    assert len(gemini.prompts) == 1
    assert [f.frame_index for f in first.frames] == [0, 1, 2, 3, 4, 5, 6]
    assert first.frames[1].analyzer_mode == "cached"
