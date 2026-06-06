"""JSON file I/O for caching posts, queue, failures, and bookkeeping.

All writes are atomic (temp file + os.replace) so a crash mid-write can't corrupt
an existing file. Paths are resolved under data/ via paths.py.
"""
import json
import os
import tempfile
from datetime import datetime, timezone
from typing import Any

from paths import DATA_DIR, data_file

# --- low-level helpers -------------------------------------------------------


def _read(name: str, default: Any) -> Any:
    path = data_file(name)
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _write(name: str, data: Any) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = data_file(name)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=f".{name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- cached posts ------------------------------------------------------------


def load_posts() -> list[dict]:
    return _read("cached_posts.json", [])


def save_posts(posts: list[dict]) -> None:
    _write("cached_posts.json", posts)


def merge_posts(new_posts: list[dict]) -> list[dict]:
    """Merge new posts into the cache by post id (new data wins), no duplicates."""
    existing = {p["id"]: p for p in load_posts()}
    for post in new_posts:
        existing[post["id"]] = {**existing.get(post["id"], {}), **post}
    merged = list(existing.values())
    save_posts(merged)
    return merged


# --- download queue ----------------------------------------------------------


def load_queue() -> list[dict]:
    return _read("download_queue.json", [])


def save_queue(queue: list[dict]) -> None:
    _write("download_queue.json", queue)


# --- failed downloads --------------------------------------------------------


def append_failed(post: dict, error: str) -> None:
    failed = _read("failed_downloads.json", [])
    for entry in failed:
        if entry.get("id") == post.get("id"):
            entry["error"] = error
            entry["timestamp"] = _now_iso()
            entry["retry_count"] = entry.get("retry_count", 0) + 1
            _write("failed_downloads.json", failed)
            return
    failed.append({
        "id": post.get("id"),
        "title": post.get("title"),
        "subreddit": post.get("subreddit"),
        "url": post.get("url"),
        "error": error,
        "timestamp": _now_iso(),
        "retry_count": 1,
    })
    _write("failed_downloads.json", failed)


def load_failed() -> list[dict]:
    return _read("failed_downloads.json", [])


# --- completed ---------------------------------------------------------------


def load_completed() -> set[str]:
    return set(_read("completed.json", []))


def mark_completed(post_id: str) -> None:
    completed = load_completed()
    completed.add(post_id)
    _write("completed.json", sorted(completed))


def is_completed(post_id: str) -> bool:
    return post_id in load_completed()


# --- seen posts (dedup across fetches) ---------------------------------------


def load_seen() -> set[str]:
    return set(_read("seen_posts.json", []))


def mark_seen(post_ids: list[str] | set[str]) -> None:
    seen = load_seen()
    seen.update(post_ids)
    _write("seen_posts.json", sorted(seen))


def is_seen(post_id: str) -> bool:
    return post_id in load_seen()


# --- fetch bookmark ----------------------------------------------------------


def load_bookmark() -> dict:
    return _read("fetch_bookmark.json", {})


def save_bookmark(last_fullname: str, posts_fetched: int) -> None:
    _write("fetch_bookmark.json", {
        "last_fullname": last_fullname,
        "last_fetch_timestamp": _now_iso(),
        "posts_fetched_this_session": posts_fetched,
    })


# --- download log ------------------------------------------------------------


def append_download_log(entry: dict) -> None:
    log = _read("download_log.json", [])
    log.append({**entry, "timestamp": _now_iso()})
    _write("download_log.json", log)


def load_download_log() -> list[dict]:
    return _read("download_log.json", [])
