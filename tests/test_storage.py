"""Unit tests for storage.py — round-trip, merge dedup, seen/completed, bookmark."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import paths  # noqa: E402
import storage  # noqa: E402


@pytest.fixture(autouse=True)
def temp_data_dir(tmp_path, monkeypatch):
    """Redirect all storage I/O into a temp data dir for each test."""
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "DATA_DIR", tmp_path)
    monkeypatch.setattr(storage, "data_file", lambda name: tmp_path / name)
    yield


def test_posts_round_trip():
    posts = [{"id": "a", "title": "one"}, {"id": "b", "title": "two"}]
    storage.save_posts(posts)
    assert storage.load_posts() == posts


def test_merge_dedup_by_id():
    storage.save_posts([{"id": "a", "title": "old"}])
    merged = storage.merge_posts([{"id": "a", "title": "new"}, {"id": "b", "title": "two"}])
    by_id = {p["id"]: p for p in merged}
    assert len(merged) == 2
    assert by_id["a"]["title"] == "new"  # new data wins
    assert by_id["b"]["title"] == "two"


def test_merge_preserves_existing_fields():
    storage.save_posts([{"id": "a", "title": "t", "character": "Renne"}])
    merged = storage.merge_posts([{"id": "a", "checked": False}])
    a = merged[0]
    assert a["character"] == "Renne"  # untouched field preserved
    assert a["checked"] is False       # new field added


def test_completed_tracking():
    assert not storage.is_completed("x")
    storage.mark_completed("x")
    assert storage.is_completed("x")
    storage.mark_completed("x")  # idempotent
    assert storage.load_completed() == {"x"}


def test_seen_tracking():
    storage.mark_seen(["a", "b"])
    storage.mark_seen(["b", "c"])
    assert storage.load_seen() == {"a", "b", "c"}
    assert storage.is_seen("a")


def test_bookmark_round_trip():
    storage.save_bookmark("t3_abc123", 150)
    bm = storage.load_bookmark()
    assert bm["last_fullname"] == "t3_abc123"
    assert bm["posts_fetched_this_session"] == 150
    assert "last_fetch_timestamp" in bm


def test_failed_increments_retry():
    post = {"id": "f", "title": "x", "subreddit": "s", "url": "u"}
    storage.append_failed(post, "boom")
    storage.append_failed(post, "boom again")
    failed = storage.load_failed()
    assert len(failed) == 1
    assert failed[0]["retry_count"] == 2
    assert failed[0]["error"] == "boom again"


def test_download_log_append():
    storage.append_download_log({"filepath": "x.png", "post_id": "a"})
    log = storage.load_download_log()
    assert len(log) == 1
    assert log[0]["filepath"] == "x.png"
    assert "timestamp" in log[0]


def test_missing_file_returns_default():
    assert storage.load_posts() == []
    assert storage.load_queue() == []
    assert storage.load_bookmark() == {}
    assert storage.load_completed() == set()
