from types import SimpleNamespace

import pytest
from google.genai import errors

import app.llm as llm
from app.agent.qa import AnswerUnavailable, EvidenceTools, answer_mission_question
from tests.text_patrol import PATROL_ID
from app.schemas import QATurn


def ask(store, question, **kwargs):
    return answer_mission_question(store, PATROL_ID, question, **kwargs)


@pytest.fixture
def tools(demo_store):
    return EvidenceTools(demo_store, demo_store.get_mission_detail(PATROL_ID))


def test_no_evidence_is_said_plainly(tools):
    for lookup in (tools.query_frames_by_object, tools.get_entity_summary):
        for missing in ("fire", "helicopter"):
            assert lookup(missing) == "No evidence of that in the indexed frames."
    assert tools.citations == {}


def test_battery_question_uses_telemetry(tools):
    answer = tools.get_drone_status()
    assert "10%" in answer and "00:01:00" in answer
    assert next(iter(tools.citations.values())).clock_time == "00:01:00"


def test_repeat_vehicle_question_gives_count_and_only_truck_frames(tools):
    assert "Blue Ford F150: 2 visits" in tools.get_entity_summary("blue Ford F150")
    assert tools.citations and all("Ford F150" in c.log_line for c in tools.citations.values())


def test_truck_events_question(tools):
    tools.query_frames_by_object("show all truck events")
    assert len(tools.citations) == 4


def test_alerts_come_with_their_recommended_action(tools):
    assert "Recommended action" in tools.get_mission_alerts("ALL")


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
    assert result.answer == "The truck was first seen at the main gate."
    sent = [content.parts[0].text for content in chat.history]
    assert sent[0] == "q2" and sent[-1] == "a7" and len(sent) == 12


def test_rate_limit_is_an_error_with_the_reason(demo_store, monkeypatch):
    FakeChat(monkeypatch, error=errors.ClientError(429, {"error": {}}))
    with pytest.raises(AnswerUnavailable, match=r"\(rate limit\)"):
        ask(demo_store, "show all truck events")


def test_busy_quota_does_not_block_the_question(demo_store, monkeypatch):
    FakeChat(monkeypatch)
    monkeypatch.setattr(llm.limiter, "acquire", lambda *a, **k: False)
    with pytest.raises(AnswerUnavailable, match=r"\(rate limit\)"):
        ask(demo_store, "show all truck events")


def test_invented_citations_are_removed(demo_store, monkeypatch):
    chat = FakeChat(monkeypatch)
    real = demo_store.search_frames(PATROL_ID, query="truck", mode="fts")[0]
    def send(message):
        chat.tools[0]("truck")
        return SimpleNamespace(text=f"Seen at the gate [Frame #{real.id} @ {real.clock_time}] and later [Frame #999 @ 00:00:00].")
    chat.send_message = send
    assert ask(demo_store, "Where was the truck?").answer == f"Seen at the gate [Frame #{real.id} @ {real.clock_time}] and later."


def test_entity_summary_names_the_frames(tools):
    assert "first [Frame #1 @ 23:58:00]" in tools.get_entity_summary("truck")


def test_all_severities_can_be_asked_for_by_name(tools):
    assert "battery low" in tools.get_mission_alerts("ALL")
