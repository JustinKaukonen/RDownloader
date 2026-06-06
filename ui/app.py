"""Minimal Dear PyGui front end: fetch -> review checkboxes -> download.

Long-running work (fetch, classify, download) runs on a worker thread; UI mutations
are marshalled back to the render thread through a thread-safe queue drained each frame.
"""
import queue
import threading
import webbrowser

import dearpygui.dearpygui as dpg

import storage
from config import load_config, save_config
import llm_classifier
import media_downloader


class App:
    def __init__(self):
        self.config = load_config()
        self.posts: list[dict] = []
        self.row_checks: dict[str, int | str] = {}  # post_id -> checkbox tag
        self.ui_queue: "queue.Queue" = queue.Queue()
        self.worker: threading.Thread | None = None

    # --- thread plumbing ----------------------------------------------------

    def _post(self, fn):
        """Schedule a callable to run on the render thread."""
        self.ui_queue.put(fn)

    def _drain(self):
        while True:
            try:
                fn = self.ui_queue.get_nowait()
            except queue.Empty:
                return
            try:
                fn()
            except Exception as exc:  # keep the frame loop alive
                print("UI update error:", exc)

    def _busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _run_worker(self, target):
        if self._busy():
            self._set_status("Busy — wait for the current task to finish.")
            return
        self.worker = threading.Thread(target=target, daemon=True)
        self.worker.start()

    # --- status helpers -----------------------------------------------------

    def _set_status(self, text: str):
        self._post(lambda: dpg.set_value("status", text))

    def _set_progress(self, frac: float):
        self._post(lambda: dpg.set_value("progress", max(0.0, min(1.0, frac))))

    # --- actions: fetch -----------------------------------------------------

    def fetch(self, resume: bool):
        def task():
            self._set_status("Connecting to Reddit...")
            try:
                from reddit_client import RedditClient
                client = RedditClient(self.config)
            except Exception as exc:
                self._set_status(f"Reddit auth failed: {exc}")
                return
            new = []
            try:
                for post in client.fetch_saved_posts(resume=resume,
                                                      progress=lambda n: self._set_status(
                                                          f"Fetched {n} new posts...")):
                    new.append(post)
            except Exception as exc:
                self._set_status(f"Fetch error: {exc}")
            if new:
                self.posts = storage.merge_posts(new)
            else:
                self.posts = storage.load_posts()
            self._post(self.rebuild_table)
            self._set_status(f"Fetched {len(new)} new posts ({len(self.posts)} cached).")
        self._run_worker(task)

    def load_cached(self):
        self.posts = storage.load_posts()
        self.rebuild_table()
        self._set_status(f"Loaded {len(self.posts)} cached posts.")

    # --- actions: classify --------------------------------------------------

    def classify(self):
        def task():
            self._set_status("Classifying with Ollama...")
            results = llm_classifier.classify_posts(
                self.posts, self.config,
                progress=lambda n: self._set_progress(n / max(1, len(self.posts))))
            llm_classifier.apply_classifications(self.posts, results)
            storage.save_posts(self.posts)
            self._post(self.rebuild_table)
            self._set_status("Classification complete.")
            self._set_progress(0.0)
        self._run_worker(task)

    # --- actions: download --------------------------------------------------

    def _sync_checks(self):
        for post in self.posts:
            tag = self.row_checks.get(post["id"])
            if tag is not None:
                post["checked"] = dpg.get_value(tag)

    def download_selected(self):
        self._sync_checks()
        selected = [p for p in self.posts if p.get("checked")]
        if not selected:
            self._set_status("Nothing selected.")
            return

        def task():
            client = None
            try:
                from reddit_client import RedditClient
                client = RedditClient(self.config)
            except Exception as exc:
                self._set_status(f"(Downloading without Reddit actions: {exc})")

            ok = fail = 0
            for i, post in enumerate(selected, start=1):
                self._set_status(f"Downloading {i}/{len(selected)}: {post['title'][:40]}")
                self._set_progress(i / len(selected))
                result = media_downloader.download_post(post, self.config)
                if result["success"]:
                    ok += 1
                    storage.mark_completed(post["id"])
                    if client:
                        try:
                            client.upvote_post(post["id"])
                            client.unsave_post(post["id"])
                        except Exception:
                            pass  # post-actions are best-effort
                else:
                    fail += 1
                    storage.append_failed(post, result["error"])
            self._set_status(f"Done. {ok} downloaded, {fail} failed.")
            self._set_progress(0.0)
        self._run_worker(task)

    # --- table --------------------------------------------------------------

    def rebuild_table(self):
        if dpg.does_item_exist("posts_table"):
            dpg.delete_item("posts_table", children_only=True, slot=1)
        else:
            return
        self.row_checks.clear()

        for post in self.posts:
            with dpg.table_row(parent="posts_table"):
                chk = dpg.add_checkbox(default_value=bool(post.get("checked", True)))
                self.row_checks[post["id"]] = chk
                dpg.add_text(post.get("subreddit", ""))
                dpg.add_text(post.get("character") or "")
                dpg.add_text((post.get("title") or "")[:60])
                dpg.add_text(post.get("source_type", ""))
                dpg.add_text(post.get("suggested_prefix") or "")
                nsfw = "NSFW" if post.get("over_18") else ("Spoiler" if post.get("spoiler") else "")
                dpg.add_text(nsfw)
                link = post.get("permalink", "")
                dpg.add_button(label="open", user_data=link,
                               callback=lambda s, a, u: webbrowser.open(u))
        self._update_counts()

    def _update_counts(self):
        loaded = len(self.posts)
        checked = sum(1 for p in self.posts if p.get("checked"))
        downloaded = len(storage.load_completed())
        dpg.set_value("counts", f"{loaded} loaded / {checked} checked / {downloaded} downloaded")

    # --- build window -------------------------------------------------------

    def build(self):
        dpg.create_context()
        with dpg.window(tag="primary"):
            with dpg.group(horizontal=True):
                dpg.add_button(label="Fetch Saved Posts", callback=lambda: self.fetch(False))
                dpg.add_button(label="Resume Fetch", callback=lambda: self.fetch(True))
                dpg.add_button(label="Load Cached", callback=self.load_cached)
                dpg.add_button(label="Run Classification", callback=self.classify)
                dpg.add_button(label="Download Selected", callback=self.download_selected)
            dpg.add_text("", tag="counts")
            dpg.add_text("Ready.", tag="status")
            dpg.add_progress_bar(tag="progress", default_value=0.0, width=-1)
            with dpg.table(tag="posts_table", header_row=True, resizable=True,
                           borders_innerH=True, borders_outerH=True, borders_innerV=True,
                           scrollY=True, height=-1):
                dpg.add_table_column(label="")
                dpg.add_table_column(label="Subreddit")
                dpg.add_table_column(label="Character")
                dpg.add_table_column(label="Title")
                dpg.add_table_column(label="Source")
                dpg.add_table_column(label="Prefix")
                dpg.add_table_column(label="Flag")
                dpg.add_table_column(label="Link")

        dpg.create_viewport(title="RDownloader", width=1100, height=700)
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window("primary", True)

        # Load whatever is already cached on startup.
        self.posts = storage.load_posts()
        self.rebuild_table()

    def run(self):
        self.build()
        while dpg.is_dearpygui_running():
            self._drain()
            dpg.render_dearpygui_frame()
        dpg.destroy_context()


def run():
    App().run()
