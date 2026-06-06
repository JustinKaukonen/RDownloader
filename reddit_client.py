"""PRAW wrapper: authenticate, fetch saved posts, upvote, unsave."""
import time
from typing import Callable, Iterator

import praw
import prawcore

import storage
from media_downloader import detect_source


class RedditClient:
    def __init__(self, config: dict):
        creds = config["reddit"]
        self.reddit = praw.Reddit(
            client_id=creds["client_id"],
            client_secret=creds["client_secret"],
            username=creds["username"],
            password=creds["password"],
            user_agent=creds["user_agent"],
        )
        # Surface auth errors early.
        self.username = self.reddit.user.me().name

    def _extract(self, submission) -> dict:
        """Pull the fields we cache from a PRAW Submission."""
        url = submission.url or ""
        preview_url = None
        try:
            images = submission.preview.get("images", []) if hasattr(submission, "preview") else []
            if images:
                preview_url = images[0]["source"]["url"]
        except Exception:
            preview_url = None

        gallery_count = 0
        gallery_items: list[str] = []
        if getattr(submission, "is_gallery", False) and getattr(submission, "media_metadata", None):
            gallery_count = len(submission.media_metadata)
            # Preserve gallery order from gallery_data; fall back to metadata keys.
            order = [it["media_id"] for it in
                     getattr(submission, "gallery_data", {}).get("items", [])]
            if not order:
                order = list(submission.media_metadata.keys())
            for media_id in order:
                meta = submission.media_metadata.get(media_id, {})
                source = meta.get("s", {})
                item_url = source.get("u") or source.get("gif")
                if item_url:
                    gallery_items.append(item_url.replace("&amp;", "&"))

        return {
            "id": submission.id,
            "fullname": submission.fullname,  # e.g. t3_abc123
            "title": submission.title,
            "subreddit": str(submission.subreddit),
            "url": url,
            "permalink": f"https://www.reddit.com{submission.permalink}",
            "is_video": bool(submission.is_video),
            "spoiler": bool(submission.spoiler),
            "over_18": bool(submission.over_18),
            "link_flair_text": submission.link_flair_text,
            "created_utc": submission.created_utc,
            "source_type": detect_source(url).name,
            "media_url": url,
            "preview_url": preview_url,
            "gallery_count": gallery_count,
            "gallery_items": gallery_items,
            "character": None,
            "suggested_prefix": None,
            "checked": True,
        }

    def fetch_saved_posts(self, resume: bool = False,
                          progress: Callable[[int], None] | None = None) -> Iterator[dict]:
        """Yield new saved Submissions as cache dicts, skipping already-handled ones.

        Skips Comments, already-completed IDs, and posts already upvoted
        (submission.likes is True). Writes a fetch bookmark each page.
        """
        completed = storage.load_completed()
        seen = storage.load_seen()

        params = {}
        if resume:
            bookmark = storage.load_bookmark()
            if bookmark.get("last_fullname"):
                params["after"] = bookmark["last_fullname"]

        count = 0
        for item in self.reddit.user.me().saved(limit=None, params=params):
            if not isinstance(item, praw.models.Submission):
                continue  # skip saved comments
            if item.id in completed or item.id in seen:
                continue
            if item.likes is True:  # already upvoted => already processed
                seen.add(item.id)
                continue

            post = self._retry(lambda: self._extract(item))
            count += 1
            storage.mark_seen([item.id])
            storage.save_bookmark(item.fullname, count)
            if progress:
                progress(count)
            yield post

    def upvote_post(self, post_id: str) -> None:
        self._retry(lambda: self.reddit.submission(id=post_id).upvote())

    def unsave_post(self, post_id: str) -> None:
        self._retry(lambda: self.reddit.submission(id=post_id).unsave())

    @staticmethod
    def _retry(fn, attempts: int = 5):
        """Run fn with exponential backoff on rate-limit / server errors."""
        delay = 2
        for attempt in range(attempts):
            try:
                return fn()
            except (prawcore.exceptions.TooManyRequests,
                    prawcore.exceptions.ServerError) as exc:
                if attempt == attempts - 1:
                    raise
                wait = getattr(exc, "retry_after", None) or delay
                time.sleep(wait)
                delay = min(delay * 2, 60)
