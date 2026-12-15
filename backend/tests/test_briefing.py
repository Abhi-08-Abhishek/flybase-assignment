import json
from types import SimpleNamespace

import pytest

import app.llm as llm
from app.pipeline.briefing import build_briefing
from tests.text_patrol import patrol_packets
from app.pipeline.runner import run_packets_through_pipeline


@pytest.fixture
def mission():
    return run_packets_through_pipeline("t", patrol_packets("t"), use_vlm=False)


def fake(monkeypatch, result):
    prompts = []
    def generate(contents, config):
        prompts.append(contents)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(text=json.dumps(result))
    monkeypatch.setattr(llm, "get_client", lambda: object())
    monkeypatch.setattr(llm, "generate", generate)
    return prompts


def test_without_ai_the_facts_are_still_summarised(mission):
    frames, alerts, entities = mission
    briefing = build_briefing("Patrol", frames, entities, alerts)
    assert "Blue Ford F150 (2 visits)" in briefing.summary
    assert "up to 1 person" in briefing.summary
    assert briefing.recommendations == {}


def test_ai_recommendations_are_used_only_for_known_alerts(mission, monkeypatch):
    frames, alerts, entities = mission
    prompts = fake(monkeypatch, {"summary": "A blue Ford F150 visited twice before a person loitered at midnight.",
        "recommendations": [{"alert_number": 1, "action": "Check the F150 plate against today's deliveries."}, {"alert_number": 2, "action": " "}, {"alert_number": 99, "action": "Do something else entirely."}]})
    briefing = build_briefing("Patrol", frames, entities, alerts)
    assert briefing.summary.startswith("A blue Ford F150 visited twice")
    assert briefing.recommendations == {0: "Check the F150 plate against today's deliveries."}
    assert len(prompts) == 1 and "loitering" in prompts[0]


@pytest.mark.parametrize("result", [RuntimeError("down"), {"summary": ""}, {"unexpected": 1}])
def test_bad_ai_replies_keep_the_factual_summary(mission, monkeypatch, result):
    frames, alerts, entities = mission
    fake(monkeypatch, result)
    briefing = build_briefing("Patrol", frames, entities, alerts)
    assert "Blue Ford F150 (2 visits)" in briefing.summary and briefing.recommendations == {}


def test_skipped_frames_are_not_described_to_the_ai_as_missing(mission, monkeypatch):
    frames, alerts, entities = mission
    skipped = frames[0].model_copy(update={"id": 99, "analyzer_mode": "cached", "activity": "static_continuation"})
    prompts = fake(monkeypatch, {"summary": "A truck visited the property twice tonight."})
    build_briefing("Patrol", [*frames, skipped], entities, alerts)
    assert "static_continuation" not in prompts[0] and "without visual analysis" not in prompts[0]
    lost = frames[0].model_copy(update={"id": 98, "analyzer_mode": "unavailable", "activity": "unknown"})
    build_briefing("Patrol", [*frames, lost], entities, alerts)
    assert "without visual analysis" in prompts[1]
