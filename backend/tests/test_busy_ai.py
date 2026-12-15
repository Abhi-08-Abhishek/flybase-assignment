"""When Gemini is busy, a patrol waits and tries again; a failed patrol can be started again without an upload."""
from types import SimpleNamespace

import pytest
from google.genai import errors

import app.jobs as jobs
import app.llm as llm
import app.main as main
from tests.test_jobs import client, clip, upload, wait_for  # noqa: F401  (fixtures)

BUSY = errors.ServerError(503, {})


@pytest.fixture
def waits(monkeypatch):
    seen = []
    monkeypatch.setattr(jobs, "sleep", seen.append)
    return seen


def ended(client, mission):  # noqa: F811
    return wait_for(lambda: (d := client.get(f"/api/missions/{mission}").json())["mission"]["status"] != "processing" and d)


def test_a_short_busy_moment_loses_no_frames(client, clip, monkeypatch, waits):  # noqa: F811
    working, failures, shown = llm.generate, [BUSY, BUSY], []

    def sometimes(contents, config):
        if failures:
            raise failures.pop()
        return working(contents, config)
    monkeypatch.setattr(llm, "generate", sometimes)
    monkeypatch.setattr(jobs, "sleep", lambda s: waits.append(s) or shown.append(main.store.list_missions()[0].status_detail))
    detail = ended(client, upload(client, clip).json()["mission"]["id"])
    assert detail["mission"]["status"] == "ready" and detail["mission"]["status_detail"] == ""
    assert "unavailable" not in {f["analyzer_mode"] for f in detail["frames"]}
    assert len(waits) == 2 and set(shown) == {"The AI is busy. Trying again..."}


def test_waiting_has_a_limit(client, clip, monkeypatch, waits):  # noqa: F811
    def refuse(*_):
        raise BUSY
    monkeypatch.setattr(llm, "generate", refuse)
    detail = ended(client, upload(client, clip).json()["mission"]["id"])
    assert detail["mission"]["status"] == "failed"
    assert detail["mission"]["status_detail"] == "The AI could not analyse any frame (AI service busy)."
    assert 0 < sum(waits) <= jobs.MAX_WAIT_SEC


@pytest.mark.parametrize("error", [errors.ClientError(403, {}), errors.ClientError(400, {}), llm.RateLimited()])
def test_errors_that_waiting_cannot_fix_fail_at_once(client, clip, monkeypatch, waits, error):  # noqa: F811
    def refuse(*_):
        raise error
    monkeypatch.setattr(llm, "generate", refuse)
    assert ended(client, upload(client, clip).json()["mission"]["id"])["mission"]["status"] == "failed"
    assert waits == []


def test_the_wait_lasts_until_the_pause_is_over(monkeypatch):
    monkeypatch.setattr(llm, "_paused_until", llm.time.monotonic() + 40)
    assert 39 < llm.pause_left() <= 40
    monkeypatch.setattr(llm, "_paused_until", 0.0)
    assert llm.pause_left() == 0


def test_a_failed_patrol_can_be_started_again(client, clip, monkeypatch, waits):  # noqa: F811
    working = llm.generate

    def refuse(*_):
        raise errors.ClientError(400, {})
    monkeypatch.setattr(llm, "generate", refuse)
    first = ended(client, upload(client, clip).json()["mission"]["id"])["mission"]
    monkeypatch.setattr(llm, "generate", working)
    reply = client.post(f"/api/missions/{first['id']}/retry")
    assert reply.status_code == 202 and reply.json()["mission"]["status"] == "processing"
    again = ended(client, first["id"])
    assert again["mission"]["status"] == "ready" and len(again["frames"]) == 20
    assert (again["mission"]["title"], again["mission"]["created_at"]) == (first["title"], first["created_at"])
    assert {f["zone"] for f in again["frames"]} == {"main_gate"} and again["frames"][0]["clock_time"].startswith("12:00")
    assert client.post(f"/api/missions/{first['id']}/retry").status_code == 409  # Only failed patrols.
    assert client.post("/api/missions/upload_none/retry").status_code == 404


def test_start_again_needs_the_stored_video(client, clip, monkeypatch, waits):  # noqa: F811
    monkeypatch.setattr(llm, "generate", lambda *_: SimpleNamespace(text="nonsense"))
    mission = ended(client, upload(client, clip).json()["mission"]["id"])["mission"]["id"]
    (main.settings.resolved_missions_dir / mission / "patrol.mp4").unlink()
    reply = client.post(f"/api/missions/{mission}/retry")
    assert reply.status_code == 409 and reply.json()["detail"] == "This patrol cannot start again because its files are missing. Please upload the video again."
    assert client.get(f"/api/missions/{mission}").json()["mission"]["status"] == "failed"


def test_the_rules_are_listed_with_their_real_limits(client, monkeypatch):  # noqa: F811
    rules = client.get("/api/rules").json()
    text = " ".join(r["text"] for r in rules)
    assert {r["severity"] for r in rules} == {"CRITICAL", "WARN"}
    for part in ("Fire", "30 seconds", "22:00", "05:00", "north perimeter", "20%", "5 m", "120 m"):
        assert part in text
    monkeypatch.setattr(main.settings, "night_start_hour", 21)
    assert "21:00" in str(client.get("/api/rules").json())
