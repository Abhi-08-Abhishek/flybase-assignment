"""PostgreSQL and Pinecone wiring, and what happens when Pinecone or the stored media is gone. No network calls to Pinecone."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import jobs
from app.config import Settings
from tests.text_patrol import PATROL_ID, patrol_packets, save_patrol
from app.index import PineconeVectorStore, PostgresIndexStore, VectorsUnavailable, create_store
from app.index.common import rrf_fuse
from app.schemas import MissionInfo

EVENT = {"frame_description": "Smoke and fire at garage", "clock_time": "12:00", "zone": "garage"}


def pinecone_store(**changes) -> PineconeVectorStore:
    return PineconeVectorStore(**{"api_key": "pc-test", "index_name": "i", "cloud": "aws", "region": "us-east-1", "embed_model": "m", "dimension": 3, **changes})


@pytest.fixture
def api(demo_store, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "store", demo_store)
    monkeypatch.setattr(main.settings, "missions_dir", str(tmp_path))
    return TestClient(main.app)


def test_database_url_normalizes_scheme_and_render_ssl():
    cfg = Settings(database_url="postgres://u:p@dpg-abc.oregon-postgres.render.com/mydb")
    assert cfg.resolved_database_url == "postgresql://u:p@dpg-abc.oregon-postgres.render.com/mydb?sslmode=require"
    assert Settings(database_url="postgresql://u:p@localhost:5432/mydb").resolved_database_url == "postgresql://u:p@localhost:5432/mydb"


def test_a_separate_schema_also_gets_separate_vectors():
    url = "postgresql://u:p@localhost:5432/db"
    default, other = create_store(Settings(database_url=url, database_schema="public")), create_store(Settings(database_url=url, database_schema="drone"))
    assert (default.vectors._namespace("m1"), other.vectors._namespace("m1")) == ("m1", "drone.m1")
    assert other.schema == "drone"


def test_database_is_required():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        PostgresIndexStore("", vectors=pinecone_store()).list_missions()


def test_embeddings_are_made_by_pinecone_in_batches():
    calls = []

    def embed(model, inputs, parameters):
        calls.append((model, len(inputs), parameters["input_type"], parameters["dimension"]))
        return [SimpleNamespace(values=[1.0, 0.0, 0.0]) for _ in inputs]

    vectors = pinecone_store()
    vectors._client, vectors._index = SimpleNamespace(inference=SimpleNamespace(embed=embed)), object()
    assert len(vectors.embed(["text"] * 100, "passage")) == 100
    assert calls == [("m", 96, "passage", 3), ("m", 4, "passage", 3)]


def test_a_failed_pinecone_is_not_called_again_for_a_minute():
    calls = []

    def query(**_):
        calls.append(1)
        raise TimeoutError("no answer")

    vectors = pinecone_store()
    vectors._index = SimpleNamespace(query=query)
    for _ in range(3):
        with pytest.raises(VectorsUnavailable):
            vectors.query_frames("m1", [0.1] * 3, top_k=5)
    assert len(calls) == 1


def test_without_a_pinecone_key_calls_are_refused_not_crashing():
    with pytest.raises(VectorsUnavailable):
        pinecone_store(api_key="").embed(["text"], "query")


def test_everything_except_similar_wording_works_while_pinecone_is_down(api, demo_store):
    demo_store.vectors.down = True
    found = {mode: api.get(f"/api/missions/{PATROL_ID}/search", params={"q": "truck", "mode": mode}) for mode in ("fts", "hybrid", "semantic")}
    assert [found[m].status_code for m in ("fts", "hybrid", "semantic")] == [200, 200, 503]
    assert found["hybrid"].json()["total"] == 4
    mission_id = api.post("/api/missions/simulator").json()["mission"]["id"]
    added = api.post(f"/api/missions/{mission_id}/inject", json=EVENT)
    assert added.status_code == 200 and added.json()["alerts"][0]["rule_id"] == "FIRE_SMOKE"
    assert len(demo_store.get_mission_detail(mission_id).frames) == 1
    assert api.delete(f"/api/missions/{mission_id}").status_code == 200
    assert not demo_store.has_mission(mission_id)


def test_first_start_works_while_pinecone_is_down_and_vectors_follow_later(pg_store):
    pg_store.vectors.down = True
    save_patrol(pg_store)
    assert len(pg_store.get_mission_detail(PATROL_ID).frames) == 9
    assert pg_store.sync_pending_vectors() == 0 and pg_store.count_pending_vectors() == 9
    pg_store.vectors.down = False
    assert pg_store.sync_pending_vectors() == 9 and pg_store.count_pending_vectors() == 0
    assert pg_store.search_frames(PATROL_ID, query="blue ford", mode="semantic")


def test_frames_of_another_embedding_model_are_embedded_again(demo_store, monkeypatch):
    monkeypatch.setattr(demo_store.vectors, "embed_model", "new-model", raising=False)
    assert demo_store.search_frames(PATROL_ID, query="blue ford", mode="semantic") == []  # Old vectors are not compared.
    assert demo_store.sync_pending_vectors() == 9
    assert demo_store.search_frames(PATROL_ID, query="blue ford", mode="semantic")


def test_video_results_are_kept_while_pinecone_is_down(pg_store, tmp_path):
    pg_store.save_mission(MissionInfo(
        id="upload_x", title="t", source_type="video", one_line_summary="", created_at="2026", status="processing", expected_frames=9,
    ), [], [], [])
    pg_store.vectors.down = True
    assert jobs.reserve()
    jobs._run(pg_store, "upload_x", "t", patrol_packets("upload_x"), tmp_path)
    detail = pg_store.get_mission_detail("upload_x")
    assert detail.mission.status == "ready" and len(detail.frames) == 9 and detail.alerts


def test_the_whole_sentence_is_embedded(demo_store, monkeypatch):
    seen, embed = [], demo_store.vectors.embed
    monkeypatch.setattr(demo_store.vectors, "embed", lambda texts, kind: seen.extend(texts) or embed(texts, kind))
    demo_store.search_frames(PATROL_ID, query="a truck on the road", mode="semantic")
    assert seen == ["a truck on the road"]


def test_similar_wording_drops_weak_matches(demo_store, monkeypatch):
    monkeypatch.setattr(demo_store.vectors, "query_frames", lambda *a, **k: {f.id: 0.1 for f in demo_store.get_mission_detail(PATROL_ID).frames})
    assert demo_store.search_frames(PATROL_ID, query="zebra", mode="semantic") == []


def test_lost_video_files_are_not_linked(api, demo_store, tmp_path):
    frame = demo_store.get_mission_detail(PATROL_ID).frames[0].model_copy(update={"id": 1, "image_url": "/media/missions/upload_y/frames/0.jpg"})
    demo_store.save_mission(MissionInfo(id="upload_y", title="t", source_type="video", one_line_summary="", created_at="2026", video_url="/media/missions/upload_y/patrol.mp4"), [frame], [], [])

    def links():
        mission = api.get("/api/missions/upload_y").json()
        found = api.get("/api/missions/upload_y/search", params={"q": "truck"}).json()["results"]
        return mission["mission"]["video_url"], mission["frames"][0]["image_url"], found[0]["image_url"]

    assert links() == (None, None, None)
    (tmp_path / "upload_y").mkdir()
    assert all(links())


def test_rrf_fuse_orders_by_combined_text_and_vector_rank():
    fused = rrf_fuse([10, 20, 30], {30: 0.95, 10: 0.40, 20: 0.85}, limit=3)
    assert fused[0][0] == 10
    assert {fid for fid, _ in fused} == {10, 20, 30}
