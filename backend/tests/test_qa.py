from types import SimpleNamespace

import pytest
from google.genai import errors

import app.llm as llm
from app.agent.qa import answer_mission_question
from app.demo import DEMO_ID
from app.schemas import QATurn


def ask(store, question, **kwargs):
    return answer_mission_question(store, DEMO_ID, question, **kwargs)


def test_no_evidence_is_said_plainly(demo_store):
    for question in ("Was there a fire?", "Did you see a helicopter?"):
        result = ask(demo_store, question)
        assert result.answer == "No evidence of that in the indexed frames."
        assert result.citations == []


def test_battery_question_uses_telemetry(demo_store):
    result = ask(demo_store, "Is the drone battery ok?")
    assert "10%" in result.answer and "00:01:00" in result.answer
    assert result.citations[0].clock_time == "00:01:00"


def test_repeat_vehicle_question_gives_count_and_only_truck_frames(demo_store):
    result = ask(demo_store, "Did a blue Ford F150 enter twice?")
    assert "Blue Ford F150: 2 visits" in result.answer
    assert result.citations and all("Ford F150" in c.log_line for c in result.citations)


def test_truck_events_question(demo_store):
    result = ask(demo_store, "show all truck events")
    assert len(result.citations) == 4


def test_what_next_returns_recommendations(demo_store):
    assert "Recommended action" in ask(demo_store, "What should the guard do next?").answer


class FakeChat:
    """Stands in for the Gemini client; optionally calls one tool like automatic function calling does."""
    def __init__(self, monkeypatch, error=None):
        self.history = None
        self.error = error
        client = SimpleNamespace(chats=SimpleNamespace(create=self.create))
        monkeypatch.setattr(llm, "get_client", lambda: client)
        monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: True)

    def create(self, model, config, history):
        self.history, self.tools = history, config.tools
        return self

    def send_message(self, message):
        if self.error:
            raise self.error
        self.tools[0]("truck")
        return SimpleNamespace(text="The truck was first seen at the main gate.")


def test_earlier_turns_are_sent_to_the_model(demo_store, monkeypatch):
    chat = FakeChat(monkeypatch)
    turns = [QATurn(question=f"q{i}", answer=f"a{i}") for i in range(8)]
    result = ask(demo_store, "Where was it first seen?", history=turns)
    assert result.mode == "agent_tools" and result.fallback_reason is None
    sent = [content.parts[0].text for content in chat.history]
    assert sent[0] == "q2" and sent[-1] == "a7" and len(sent) == 12


def test_rate_limit_falls_back_with_a_reason(demo_store, monkeypatch):
    FakeChat(monkeypatch, error=errors.ClientError(429, {"error": {}}))
    result = ask(demo_store, "show all truck events")
    assert result.mode == "grounded_fallback" and result.fallback_reason == "rate limit"
    assert len(result.citations) == 4
    assert len(result.tool_trace) == 1


def test_busy_quota_does_not_block_the_question(demo_store, monkeypatch):
    FakeChat(monkeypatch)
    monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: False)
    assert ask(demo_store, "show all truck events").fallback_reason == "rate limit"


def test_invented_citations_are_removed(demo_store, monkeypatch):
    chat = FakeChat(monkeypatch)
    real = demo_store.search_frames(DEMO_ID, query="truck", mode="fts")[0]
    def send(message):
        chat.tools[0]("truck")
        return SimpleNamespace(text=f"Seen at the gate [Frame #{real.id} @ {real.clock_time}] and later [Frame #999 @ 00:00:00].")
    chat.send_message = send
    assert ask(demo_store, "Where was the truck?").answer == f"Seen at the gate [Frame #{real.id} @ {real.clock_time}] and later."


def test_entity_summary_names_the_frames(demo_store):
    from app.agent.qa import EvidenceTools
    tools = EvidenceTools(demo_store, demo_store.get_mission_detail(DEMO_ID))
    assert "first [Frame #1 @ 23:58:00]" in tools.get_entity_summary("truck")


def test_all_severities_can_be_asked_for_by_name(demo_store):
    from app.agent.qa import EvidenceTools
    tools = EvidenceTools(demo_store, demo_store.get_mission_detail(DEMO_ID))
    assert "battery low" in tools.get_mission_alerts("ALL")
