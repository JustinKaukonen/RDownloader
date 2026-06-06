# RDownloader

Desktop app to fetch your Reddit saved posts, optionally classify them with a **local
Ollama model**, review them in a checkbox UI, and download media (images, videos, GIFs,
galleries) with configurable naming. Completed posts are upvoted and unsaved.

This is the **vertical slice**: config → fetch → cache → classify → download → minimal UI.
See `PLAN.md` for the full roadmap and deferred features.

## Setup

```powershell
python -m pip install -r requirements.txt
```

Copy the template to your local, git-ignored config (keeps your secrets out of git):

```powershell
Copy-Item config.example.json config.json
```

Then edit `config.json`:

- **`reddit`** — create a *script* app at <https://www.reddit.com/prefs/apps>, then fill in
  `client_id`, `client_secret`, your `username`/`password`, and a unique `user_agent`.
- **`ollama`** (optional, only if `use_llm: true`) — install [Ollama](https://ollama.com),
  then `ollama pull qwen3:8b`. Swap `model` for `gemma3:12b` or `qwen3:14b` for higher
  quality. `think: false` keeps qwen3 fast by skipping its reasoning trace.
- **`subreddit_mappings`** — maps a subreddit to a filename `prefix` and optional
  `default_character`.

## Run

```powershell
python main.py
```

Flow: **Fetch Saved Posts** (or **Resume Fetch** to continue from the last bookmark) →
optionally **Run Classification** → review/uncheck rows → **Download Selected**. Files land in
`downloads/{prefix}/`, or `downloads/spoilers/{prefix}/` for NSFW/spoiler posts.

## Tests

```powershell
python -m pytest tests/ -v
```

`naming` and `storage` are covered and need no network or credentials.

## Layout

| File | Role |
|------|------|
| `config.py` / `config.json` | Settings load/save with `.bak` auto-backup |
| `reddit_client.py` | PRAW: fetch saved posts, upvote, unsave, fetch-bookmark resume |
| `storage.py` | Atomic JSON I/O under `data/` (cache, queue, completed, seen, log) |
| `naming.py` | `{prefix} {character?} {title\|keywords}_{timestamp}.{ext}` |
| `media_downloader.py` | Source detection, `requests`/`yt-dlp` download, WebP→PNG, pHash |
| `llm_classifier.py` | Ollama structured-JSON classification (optional) |
| `ui/app.py` | Dear PyGui window (worker thread + thread-safe UI queue) |
