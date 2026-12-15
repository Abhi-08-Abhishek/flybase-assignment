"""Background video analysis. Results are stored after every burst, so viewers see them immediately."""
from __future__ import annotations

import logging
import re
import shutil
import threading
from pathlib import Path
from time import sleep

from . import llm
from .index import IndexStore, MissionDeleted
from .pipeline.briefing import build_briefing
from .pipeline.runner import iter_pipeline
from .pipeline.tracker import TemporalEntityTracker
from .schemas import AlertIncident, FramePacket, IndexedFrame

logger = logging.getLogger(__name__)
MAX_ACTIVE = 2
MAX_WAIT_SEC = 120  # Waiting for a busy AI, for the whole video. The Gemini client's own retries come on top.
MIN_WAIT_SEC = 10
_active = 0
_lock = threading.Lock()


def reserve() -> bool:
    """Claim one of the processing slots; the caller must start() or release() it."""
    global _active
    with _lock:
        if _active >= MAX_ACTIVE:
            return False
        _active += 1
        return True


def release() -> None:
    global _active
    with _lock:
        _active -= 1


def start(store: IndexStore, mission_id: str, title: str, packets: list[FramePacket], media_dir: Path) -> None:
    """Process in a reserved slot. Daemon thread: a shutdown is recorded at the next startup."""
    threading.Thread(target=_run, args=(store, mission_id, title, packets, media_dir), daemon=True).start()


class _BusyWait:
    """Waits while Gemini is busy and tells the viewer about it."""

    def __init__(self, store: IndexStore, mission_id: str):
        self.store, self.mission_id = store, mission_id
        self.waited = 0.0
        self.shown = False

    def __call__(self) -> bool:
        seconds = max(llm.pause_left(), MIN_WAIT_SEC)
        if self.waited + seconds > MAX_WAIT_SEC:
            return False
        self._show("The AI is busy. Trying again...")
        self.shown = True
        self.waited += seconds
        sleep(seconds)
        return True

    def clear(self) -> None:
        if self.shown:
            self._show("")
            self.shown = False

    def _show(self, text: str) -> None:
        if not self.store.set_status_detail(self.mission_id, text):
            raise MissionDeleted(self.mission_id)


def _run(store: IndexStore, mission_id: str, title: str, packets: list[FramePacket], media_dir: Path) -> None:
    try:
        frames: list[IndexedFrame] = []
        alerts: list[AlertIncident] = []
        tracker = TemporalEntityTracker(mission_id=mission_id)
        busy = _BusyWait(store, mission_id)
        for block in iter_pipeline(mission_id, packets, tracker=tracker, on_busy=busy):
            busy.clear()
            saved_frames, saved_alerts = store.append_frames(mission_id, block.frames, block.alerts, block.entities, tracker.snapshot())
            frames += saved_frames
            alerts += saved_alerts
        looked_at = [f for f in frames if f.is_keyframe]
        if all(f.analyzer_mode == "unavailable" for f in looked_at):
            reason = re.search(r"\(.+?\)", looked_at[-1].caption)
            store.fail_mission(mission_id, f"The AI could not analyse any frame{f' {reason[0]}' if reason else ''}.")
            return
        briefing = build_briefing(title, frames, tracker.get_tracks(), alerts)
        store.finish_mission(mission_id, briefing.summary, {alerts[i].id: text for i, text in briefing.recommendations.items()})
    except MissionDeleted:
        shutil.rmtree(media_dir, ignore_errors=True)
    except Exception:
        logger.exception("Processing failed for %s", mission_id)
        store.fail_mission(mission_id, "Processing stopped because of an internal error.")
    finally:
        release()
