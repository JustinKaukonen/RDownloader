# RDownloader — Next Steps

_Created: 2026-06-06_

Ordered, actionable to-do list. See `checkpoint.md` for current status and `PLAN.md` for the
full roadmap.

## 🔴 Blocking — Reddit API access

The app can't fetch saved posts until Reddit grants API access.

1. **Unstick the access-request form** (`ticket_form_id=14868593862164`):
   - Fill every required field (check below the fold / fields revealed by dropdowns).
   - Use full `https://` URLs; tick any terms-agreement checkbox; complete CAPTCHA.
   - Disable ad-blocker / privacy extensions, or use an incognito window with extensions off.
   - Be logged into the correct Reddit account.
   - If still stuck: note the exact field labels + what Submit does, and we'll pinpoint it.
2. **After approval:** register a **script** app at <https://www.reddit.com/prefs/apps>,
   copy `client_id` + `secret` into `config.json`, set a real `user_agent`
   (`RDownloader/1.0 by u/<username>`).

## 🟡 Decision needed — RSS fallback

Do we build the RSS hybrid stopgap while approval is pending?

- **Pros:** no approval needed; can start downloading your newest saved posts now.
- **Cons:** only ~25 newest, no upvote/unsave, must re-fetch each post's `.json` for media URLs.
- **If yes:** add `rss_client.py` (private feed token → list → per-post `.json` for media +
  flags), a `source: "rss" | "api"` config toggle, and local-only completion tracking.
- **Status:** _awaiting your go/no-go._

## 🟢 Ready to do now (no Reddit access required)

3. `python -m pip install -r requirements.txt` (installs praw, yt-dlp, dearpygui, ollama, …).
4. Launch the UI to smoke-test layout: `python main.py` → **Load Cached** (empty is fine).
5. (Optional) Stand up Ollama: install, `ollama pull qwen3:8b`, set `use_llm: true`,
   confirm **Run Classification** works against seeded/cached posts.
6. Two offered-but-unbuilt items:
   - [ ] README "Reddit API compliance" section.
   - [ ] First-run terms-acknowledgement flag in `config.json`.

## ⏭️ After fetch works — verify the core loop

7. **Fetch** → confirm `data/cached_posts.json` + `fetch_bookmark.json` written.
8. **Download Selected** → confirm files land in `downloads/{prefix}/` (and
   `downloads/spoilers/{prefix}/` for NSFW/spoiler) with correct names; completed posts get
   upvoted + unsaved.
9. **Resume test:** kill mid-batch, restart, confirm queue/bookmark picks up.
10. **Failure test:** force a bad URL, confirm it lands in `failed_downloads.json`.

## 🧊 Deferred features (later iterations, from PLAN.md)

Failed / Skipped / Download History tabs · queue drag-drop reorder · sticky/pinned columns ·
inline title editing · Ctrl+Z undo · gallery per-image uncheck · cross-post duplicate
detection · Windows toast notifications · config import/export UI · Pixiv cookie auth.
