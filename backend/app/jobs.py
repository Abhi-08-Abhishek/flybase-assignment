"""Background video analysis. Results are stored after every burst, so viewers see them immediately."""
from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from .config import settings
from .index.store import MissionDeleted, SecurityIndexStore
from .pipeline.briefing import build_briefing
from .pipeline.runner import iter_pipeline
from .pipeline.tracker import TemporalEntityTracker
from .schemas import AlertIncident, FramePacket, IndexedFrame

logger = logging.getLogger(__name__)
MAX_ACTIVE = 2
_active = 0
_lock = threading.Lock()


def active_count() -> int:
    return _active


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


def start(store: SecurityIndexStore, mission_id: str, title: str, packets: list[FramePacket], media_dir: Path) -> None:
    """Process in a reserved slot. Daemon thread: a shutdown is recorded at the next startup."""
    threading.Thread(target=_run, args=(store, mission_id, title, packets, media_dir), daemon=True).start()


def _run(store: SecurityIndexStore, mission_id: str, title: str, packets: list[FramePacket], media_dir: Path) -> None:
    try:
        frames: list[IndexedFrame] = []
        alerts: list[AlertIncident] = []
        tracker = TemporalEntityTracker(mission_id=mission_id)
        for block in iter_pipeline(mission_id, packets, bool(settings.gemini_api_key.strip()), tracker):
            saved_frames, saved_alerts = store.append_frames(mission_id, block.frames, block.alerts, block.entities, tracker.snapshot())
            frames += saved_frames
            alerts += saved_alerts
        briefing = build_briefing(title, frames, tracker.get_tracks(), alerts)
        store.finish_mission(mission_id, briefing.summary, {alerts[i].id: text for i, text in briefing.recommendations.items()})
    except MissionDeleted:
        shutil.rmtree(media_dir, ignore_errors=True)
    except Exception:
        logger.exception("Processing failed for %s", mission_id)
        store.fail_mission(mission_id, "Processing stopped because of an internal error.")
    finally:
        release()
