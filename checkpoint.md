# RDownloader — Checkpoint

_Last updated: 2026-06-06_

## Where we are

Built the **vertical slice** of RDownloader: a runnable end-to-end path from your
`PLAN.md` (config → Reddit fetch → JSON cache → naming → media download → optional
Ollama classification → minimal Dear PyGui UI). Core logic is implemented and unit-tested;
live fetch/download is pending your Reddit credentials.

## Key decisions (differ from original PLAN.md)

1. **Local Ollama instead of Google Gemini** — Gemini's free tier was too restrictive;
   you run an AMD RX 7800 XT (16GB). Default model `qwen3:8b` (`think:false` for speed),
   configurable to `gemma3:12b` / `qwen3:14b`. Uses Ollama's JSON-schema `format` for
   reliable structured output. Stays optional behind `use_llm`.
2. **Vertical slice first** — runnable core before UI polish; advanced tabs/UX deferred.

## Status

| Area | State |
|------|-------|
| `config.py` / `config.json` | ✅ Done (deep-merge defaults, `.bak` auto-backup) |
| `paths.py` | ✅ Done (root-relative paths, dir creation) |
| `storage.py` | ✅ Done (atomic JSON I/O, merge-by-id dedup) |
| `naming.py` | ✅ Done (char-once rule, sanitize, webp→png, dedup) |
| `reddit_client.py` | ✅ Code complete — ⏳ untested live (needs creds) |
| `media_downloader.py` | ✅ Code complete — ⏳ untested live (needs deps + a real post) |
| `llm_classifier.py` | ✅ Code complete — ⏳ untested live (needs Ollama running) |
| `ui/app.py` + `main.py` | ✅ Code complete — ⏳ not launched yet (needs `dearpygui` installed) |
| `tests/` | ✅ 22/22 passing (`naming` + `storage`, no creds/network) |

## Verified so far

- `python -m pytest tests/ -v` → **22 passed**.
- All modules byte-compile (`py_compile`).
- Pure stack imports + `config.load_config()` succeed.

## Reddit API access — BLOCKED (approval gate)

⚠️ **Correction to earlier assumption:** creating a script app is **not** sufficient on its
own. Reddit's 2025 policy adds an **access-request/approval gate** (a support ticket form,
`ticket_form_id=14868593862164`) that applies even to personal/non-commercial use. We are
currently **stuck on that form** — Submit does nothing (likely a blank/invalid required
field or an ad-blocker breaking the submit script).

Once approval clears, the rest still holds:
- Register a **script** app at <https://www.reddit.com/prefs/apps>, redirect uri
  `http://localhost:8080` (unused). `client_id` = string under the app name; `secret` = the
  secret field.
- Free tier: 100 queries/min per client ID (PRAW handles OAuth + we back off on 429).
- **Must** use a unique descriptive `user_agent`, e.g. `RDownloader/1.0 by u/<username>`.
- Same account whose saved posts you're downloading; avoid 2FA (or append `:TOTP` to password).

**Submit-button troubleshooting:** fill every required field (some below the fold / hidden
until a dropdown is picked); use full `https://` URLs; tick any terms checkbox; disable
ad-block / privacy extensions or use incognito with extensions off; be logged in.

## RSS fallback vs full API

Investigated a no-approval-needed path: Reddit's **private RSS feed token**
(<https://www.reddit.com/prefs/feeds/> → "saved" feed). Media downloading itself needs no
API (yt-dlp/requests fetch from URLs); the API matters for the **saved-posts list + rich
metadata** and **write actions**.

| Capability | Full API (PRAW) | Private RSS |
|---|---|---|
| List saved posts | ✅ | ✅ |
| **Full backlog / pagination** | ✅ `limit=None` | ❌ only ~25 newest |
| Resume bookmark (`after`) | ✅ | ❌ |
| NSFW/spoiler/`is_video`/gallery metadata | ✅ structured | ❌ not in feed |
| Direct media URL | ✅ | ❌ link is the comments page |
| Detect already-upvoted (`likes`) | ✅ | ❌ |
| **Upvote / unsave** | ✅ | ❌ read-only |
| Needs approval form | ✅ yes | ❌ no |

**RSS dealbreakers:** no upvote/unsave, only ~25 newest, no media URLs/flags in feed.
**Possible hybrid stopgap:** RSS list → append `.json` to each permalink for media+flags →
local `completed.json` for dedup, no write-backs. Not built yet (decision pending; see
`next-steps.md`).

## Next steps (need you / your machine)

1. `python -m pip install -r requirements.txt`
2. Register the script app; fill Reddit creds + real `user_agent` in `config.json`.
3. `python main.py` → **Fetch Saved Posts** → confirm posts populate and
   `data/cached_posts.json` + `fetch_bookmark.json` are written.
4. (Optional LLM) `ollama pull qwen3:8b`, set `use_llm: true` → **Run Classification**.
5. Select posts → **Download Selected** → confirm files in `downloads/{prefix}/`
   (or `downloads/spoilers/{prefix}/`) and that completed posts get upvoted/unsaved.

## Deferred to later iterations (from PLAN.md)

Failed / Skipped / Download History tabs · queue drag-drop reorder · sticky/pinned columns ·
inline title editing · Ctrl+Z undo stack · gallery per-image uncheck · cross-post duplicate
detection · Windows toast notifications · config import/export UI · Pixiv cookie auth beyond
best-effort `Referer`.

## Open items / TODO before "done"

- [ ] First-run terms-acknowledgement flag in `config.json` (offered, not yet added).
- [ ] README "Reddit API compliance" section (offered, not yet added).
- [ ] Live integration test of fetch + one download per source type.
