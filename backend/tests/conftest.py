import pytest

import app.config as config
from app.demo import ensure_demo_mission
from app.index.store import SecurityIndexStore


@pytest.fixture(autouse=True)
def no_live_ai(monkeypatch):
    """Tests must never spend quota or depend on the network."""
    monkeypatch.setattr(config.settings, "gemini_api_key", "")


@pytest.fixture
def demo_store(tmp_path):
    store = SecurityIndexStore(tmp_path / "demo.db")
    ensure_demo_mission(store)
    return store
