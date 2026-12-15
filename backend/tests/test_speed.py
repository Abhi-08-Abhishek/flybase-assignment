"""The database can be far away, so every extra trip is felt by the user."""
from pathlib import Path

import psycopg
from tests.test_jobs import client  # noqa: F401  (fixture)
from tests.text_patrol import PATROL_ID


def test_reads_do_not_open_a_transaction(pg_store):
    with pg_store._connect() as conn:
        conn.execute("SELECT 1")
        assert conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE


def test_json_is_compressed_but_media_is_not(client, demo_store):  # noqa: F811
    reply = client.get(f"/api/missions/{PATROL_ID}", headers={"Accept-Encoding": "gzip"})
    assert reply.headers["content-encoding"] == "gzip" and reply.json()["mission"]["id"] == PATROL_ID
    import app.main as main
    folder = next(m.app for m in main.app.routes if getattr(m, "name", "") == "media").directory
    file = Path(folder) / "speed_test.txt"
    file.write_text("x" * 5000)
    try:
        assert "content-encoding" not in client.get("/media/missions/speed_test.txt", headers={"Accept-Encoding": "gzip"}).headers
    finally:
        file.unlink()
