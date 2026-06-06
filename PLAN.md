# Plan: Reddit Saved Posts Downloader (RDownloader)

## Summary

A Python desktop application using Dear PyGui that fetches a user's saved Reddit posts, optionally classifies them with Google Gemini, presents them in a checkbox UI for selection, and downloads media (images, videos, GIFs) with configurable naming conventions. Posts are cached locally as JSON to minimize API calls, downloads are batched with resume support, and completed posts are upvoted and unsaved.

---

## Architecture Overview

```
RDownloader/
├── main.py                  # Entry point, launches UI
├── config.py                # Config loading/saving utility
├── config.json              # User configuration (subreddit mappings, ignored subs, API keys)
├── requirements.txt         # Dependencies
├── reddit_client.py         # PRAW wrapper: fetch saved posts, upvote, unsave
├── media_downloader.py      # Download logic per source type (Reddit, Imgur, Pixiv)
├── llm_classifier.py        # Google Gemini integration for post classification
├── naming.py                # File naming logic (prefix, character, title, timestamp)
├── storage.py               # JSON file I/O for caching, failed downloads, queue
├── ui/
│   ├── app.py               # Dear PyGui main window and layout
│   ├── post_list_view.py    # Scrollable checkbox list of posts
│   ├── config_view.py       # Settings/configuration panel
│   └── progress_view.py     # Download progress and status
├── data/
│   ├── cached_posts.json    # Cached saved posts metadata
│   ├── download_queue.json  # Posts queued for download (resume support)
│   ├── failed_downloads.json# Failed downloads with error details
│   ├── completed.json       # Record of successfully downloaded post IDs
│   ├── seen_posts.json      # All post IDs ever seen (prevents reprocessing)
│   ├── skipped_posts.json   # Posts skipped/unchecked by user
│   ├── fetch_bookmark.json  # Pagination bookmark for resuming API fetch
│   ├── download_log.json    # Maps downloaded files to Reddit permalinks
│   └── ui_state.json        # Saved window layout, column widths, active tab
├── downloads/               # Normal downloads, sub-sorted by prefix
│   ├── trails/
│   ├── genshin varesa/
│   └── ...
└── downloads/spoilers/      # NSFW/Spoiler-flagged downloads, sub-sorted by prefix
    ├── trails/
    └── ...
```

---

## Phase 1: Core Infrastructure

### Step 1 — Project Setup & Configuration

- **`requirements.txt`**: `praw`, `yt-dlp`, `dearpygui`, `google-generativeai`, `requests`, `Pillow`, `plyer`
- **`config.json`** schema:
  ```json
  {
    "reddit": {
      "client_id": "",
      "client_secret": "",
      "username": "",
      "password": "",
      "user_agent": "RDownloader/1.0 by YOUR_USERNAME"
    },
    "gemini_api_key": "",
    "subreddit_mappings": {
      "Falcom": {"prefix": "trails", "default_character": null},
      "Varesa_Mains": {"prefix": "genshin varesa", "default_character": "Varesa"}
    },
    "ignored_subreddits": [],
    "download_path": "./downloads",
    "spoiler_path": "./downloads/spoilers",
    "use_llm": false,
    "batch_size": 25
  }
  ```
- **`config.py`** — loading/saving utility with auto-backup (`config.json.bak` written before every save)

### Step 2 — Reddit Client (`reddit_client.py`)

- Authenticate via PRAW OAuth2 (script-type app)
- **`fetch_saved_posts()`** — iterate `reddit.user.me().saved(limit=None)` with pagination
  - For each post, extract: `id`, `title`, `subreddit`, `url`, `permalink`, `is_video`, `spoiler`, `over_18`, `link_flair_text`, `created_utc`, `media` dict, `preview` images
  - Skip `Comment` objects (only process `Submission`)
  - Check against local `completed.json` — skip any post IDs already downloaded
  - Check `submission.likes` — if `True`, the post is already upvoted (comes free with the post data, no extra API call). Skip as already-processed.
- **`upvote_post(post_id)`** — upvote a submission after successful download
- **`unsave_post(post_id)`** — unsave after successful download + upvote
- Rate limit handling: PRAW handles 60 req/min automatically; add exponential backoff on 429 errors
- If rate limit hit mid-fetch, save progress to `cached_posts.json` and allow resume

**Fetch Bookmark / Resume Support:**
- Reddit's API paginates saved posts using "fullname" tokens (e.g., `t3_abc123`). The `params={"after": fullname}` tells PRAW to resume from that point.
- After each page of results, save the last post's fullname to `data/fetch_bookmark.json`:
  ```json
  {
    "last_fullname": "t3_abc123",
    "last_fetch_timestamp": "2026-06-01T14:30:00Z",
    "posts_fetched_this_session": 150
  }
  ```
- On next session, load the bookmark and pass it as the `after` parameter to skip already-seen posts
- Maintain a `seen_post_ids` set (from `completed.json` + `cached_posts.json`) for deduplication even without the bookmark
- UI shows "Resume Fetch" button (uses bookmark) vs "Fetch All" (starts fresh), plus "Last fetched: 3 days ago"
- Unsaving posts between sessions may shift pagination order — the bookmark handles this gracefully since Reddit returns posts newer than the `after` token

### Step 3 — Local JSON Storage (`storage.py`)

| File | Purpose |
|------|---------|
| `cached_posts.json` | Post metadata (id, title, subreddit, url, NSFW, spoiler, flair, date, source_type, media_url, preview_url) |
| `download_queue.json` | Posts selected for download but not yet processed |
| `failed_downloads.json` | Posts that failed with error message, timestamp, retry count |
| `completed.json` | Set of post IDs successfully downloaded |
| `seen_posts.json` | All post IDs ever seen (includes skipped text posts, ignored subs) |
| `skipped_posts.json` | Posts explicitly skipped/unchecked by user |
| `fetch_bookmark.json` | Last-fetched post fullname + timestamp for resuming pagination |
| `download_log.json` | Maps downloaded filepaths to Reddit permalink, post ID, timestamp, pHash |
| `ui_state.json` | Window size, position, column widths, sort order, active tab |

- Functions: `save_posts()`, `load_posts()`, `append_failed()`, `mark_completed()`, `load_queue()`, `save_queue()`, `load_bookmark()`, `save_bookmark()`, `is_seen()`
- On fetch: merge new posts with existing cache (by post ID), don't duplicate
- Mark every fetched post ID in `seen_posts.json` regardless of download decision — prevents reprocessing text posts and ignored subreddits on future fetches
- **Auto-save every ~30 seconds** — cached posts, checkbox states, title edits, and queue state are persisted periodically so a crash doesn't lose work

### Step 4 — File Naming (`naming.py`)

- **`generate_filename(post, config, character_name=None, keywords=None)`** → string
- Logic:
  1. **Determine prefix**: look up `subreddit_mappings[post.subreddit].prefix`, else use subreddit name
  2. **Character name placement** — must only appear exactly once in the final filename:
     - If already in prefix (e.g., prefix="genshin varesa", char="Varesa") → don't add again
     - If NOT in prefix → insert immediately after prefix, before title/keywords
     - If in title snippet → strip it from title (already covered by prefix or character segment)
  3. **With LLM** (keywords provided): `"{prefix} {character?} {keywords}"` — 2-4 descriptive words from Gemini (character removed from keywords if present)
  4. **Without LLM**: `"{prefix} {character?} {title_snippet}"` — full sanitized title (truncated ~60 chars), character stripped if already placed
  5. Sanitize (remove special chars unsafe for filenames)
  6. Append timestamp: `_YYYYMMDD_HHMMSS`
  7. Append extension: `.jpg`, `.png`, `.mp4`, `.gif` (never `.webp` — see Step 5)
- Handle duplicates: if file exists, increment a counter suffix
- **Examples:**
  - Char in prefix: `"genshin varesa"` + `"Varesa"` + `"Varesa is cute"` → `genshin varesa is cute_20260601_143000.png`
  - Char NOT in prefix: `"trails"` + `"Renne"` + `"Renne fanart summer"` → `trails renne fanart summer_20260601_143000.png`
  - LLM keywords: `"genshin varesa"` + `"Varesa"` + keywords `"cute summer"` → `genshin varesa cute summer_20260601_143000.png`
  - No character: `"trails"` + `None` + `"New game announced"` → `trails new game announced_20260601_143000.png`

---

## Phase 2: Media Downloading

### Step 5 — Source Detection & Download (`media_downloader.py`)

- **`detect_source(url)`** → enum: `REDDIT_IMAGE`, `REDDIT_VIDEO`, `REDDIT_GALLERY`, `IMGUR`, `PIXIV`, `DIRECT_LINK`, `UNKNOWN`
- Per-source download strategies:

| Source | Strategy |
|--------|----------|
| Reddit image (`i.redd.it`) | `requests.get()` |
| Reddit video (`v.redd.it`) | `yt-dlp` (merges separate video+audio streams) |
| Reddit gallery | Parse `media_metadata` for each image URL, download all as numbered files |
| Imgur (single + albums) | `yt-dlp` (native Imgur support) |
| Pixiv | `yt-dlp` with `Referer: https://www.pixiv.net/` header; may need cookies |
| Direct links (`.jpg`, `.png`, `.gif`, `.mp4`) | `requests.get()` |
| Unknown | Try `yt-dlp` as catch-all; if that fails, log as "unsupported source" |

- **`download_post(post, dest_path)`** → success/failure with error details
- Save to: `downloads/{prefix}/` or `downloads/spoilers/{prefix}/` based on `over_18` OR `spoiler` flag

**WebP Conversion:**
- Convert `.webp` images to `.png` (default, lossless, preserves transparency) using Pillow
- Delete original `.webp` after successful conversion
- Could offer a config toggle for `.jpg` output if file size is a concern

**File Integrity Verification:**
- Images: verify with `Image.open().verify()` — corrupt/truncated files go to `failed_downloads.json`
- Videos: check for non-zero size and valid container header
- Only mark as completed in `completed.json` after integrity check passes

**Duplicate Image Detection:**
- Compute perceptual hash (pHash) of each downloaded image, store in `download_log.json`
- Before saving, compare pHash against existing entries — flag near-matches as potential duplicates
- User reviews and decides whether to keep or skip

### Step 6 — Batch Processing & Resume

- Process downloads in configurable batch sizes (default 25)
- Before each batch, check rate limit status
- **On failure** (network error, rate limit, etc.):
  - Save remaining posts to `download_queue.json`
  - Log failed post to `failed_downloads.json` with error details
  - Show status in UI
- **On success**: mark completed → upvote → unsave (only unsave if both download and upvote succeeded)
- **Resume**: load `download_queue.json` on next run, continue from where it left off

---

## Phase 3: LLM Classification (Optional)

### Step 7 — Google Gemini Integration (`llm_classifier.py`)

- Use `google-generativeai` library with free tier (Gemini 1.5 Flash — 15 RPM, 1M tokens/day free)
- **`classify_posts(posts, subreddit_mappings)`** → list of classification results:
  ```json
  {
    "post_id": "...",
    "suggested_prefix": "trails",
    "character_name": "Renne",
    "is_downloadable": true,
    "confidence": 0.9,
    "reasoning": "Fanart of character Renne from Trails series"
  }
  ```
- Prompt engineering — send batch of post titles + subreddit context, ask Gemini to:
  1. Determine if post is fanart/video/gif (downloadable) vs text/discussion (skip)
  2. Extract character name if present in title
  3. Suggest display prefix based on subreddit mappings provided
  4. Flag posts with very similar titles across subreddits as potential cross-post duplicates
- Batch titles in groups of ~20 to minimize API calls
- **"Classify selected only" mode** — user can select specific rows and classify just those instead of all posts. Right-click menu adds "Classify all from r/[subreddit]" / "Classify all [source type]" for targeted batch classification.
- **Similar title detection** — Gemini flags potential cross-posts (e.g., "Varesa summer fanart" in both r/Varesa_Mains and r/GenshinImpact). Duplicate groups are visually linked in the UI. User can right-click → "Mark as duplicate" to skip.
- Fallback: if Gemini unavailable or `use_llm=false`, skip classification and mark all media posts as downloadable

---

## Phase 4: User Interface (Dear PyGui)

### Step 8 — Main Application Window (`ui/app.py`)

- **Menu bar**: File (Import queue, Export queue, Open downloads folder), Settings, Help
- **Tab bar**: Fetch & Classify | Download Queue | Failed Downloads | Skipped Posts | Download History | Settings
- **Status bar**: connection status, rate limit remaining, download progress
- **Window layout persistence** — save/restore window size, position, column widths, sort order, active tab via `data/ui_state.json`

### Step 9 — Fetch & Classify Tab (`ui/post_list_view.py`)

**Action Buttons:**
- "Fetch Saved Posts" / "Resume Fetch" — triggers Reddit fetch (resume uses bookmark)
- "Load Cached Posts" — loads from `cached_posts.json`
- "Run LLM Classification" — sends to Gemini; dropdown toggles "Classify all" vs "Classify selected only"
- "Queue Selected for Download" — moves checked posts to download queue
- "Download Now" — immediately downloads checked posts, skipping the queue tab

**Post Count Indicators:**
- Live counts above the table: "150 loaded / 89 checked / 12 ignored / 30 text-only / 19 downloaded"
- Updates in real-time as checkboxes are toggled

**Text Search / Filter Bar:**
- Live keyword search across subreddit, character, and title columns
- "Show only checked" / "Show only unchecked" toggle for focused review
- Filter by subreddit, source type, NSFW/Spoiler status
- "Select All" / "Deselect All" / "Invert Selection" buttons

**Table Columns:**
- [Checkbox] | Subreddit [⚙ Assign] | Character | Title (editable) | Source Type | Suggested Prefix | Date | NSFW/Spoiler?
- **All columns sortable** — click header for ascending/descending
- **Color-coded source type** — subtle color tag per source (Reddit, Imgur, Pixiv, etc.) for visual scanning
- **Gallery preview count** — e.g., "Gallery (8 images)" from `media_metadata`
- **Post flair** — shown as tag next to title from `submission.link_flair_text`; auto-unchecks "Discussion"/"Question"/"News" flairs
- **"Reviewed" indicator** — subtle dimmed background on rows you've already clicked/viewed
- **Sticky columns** — Checkbox, Subreddit, Character pinned on left during horizontal scroll
- Auto-uncheck: ignored subreddits, text-only posts, non-media links (`reddit.com/r/.../comments/`)

**Quick-Assign Prefix (⚙ button):**
- Button next to subreddit name opens a popup to set prefix alias + optional default character
- Applies to all rows from that subreddit; saves to `config.json` for persistence
- Default character auto-fills the Character column (user can override per-row)

**Editable Title Column:**
- Double-click to edit inline; press Enter or click away to confirm
- This value becomes the filename (after prefix/character); edits are preserved in cached data

**Preview Filename Tooltip:**
- Hover over a row → tooltip shows the final generated filename (e.g., `genshin varesa cute summer_20260601_143000.png`)
- Updates in real-time as prefix/character/title are edited

**Bulk Actions (right-click context menus):**
- **Subreddit column**: "Select all from r/Falcom" / "Deselect all from r/Falcom" / "Add to ignored subreddits"
- **Character column**: "Select all with character 'Renne'" / "Deselect all with character 'Renne'"
- **Source Type column**: "Select all [source type]" / "Deselect all [source type]"
- All bulk actions are bidirectional — every "Deselect" has a matching "Select"

**Right-Click Context Menu (per row):**
- "Open post in browser" — opens Reddit permalink in default browser
- "Mark as skipped" — sends to Skipped Posts tab
- "Mark as duplicate" — unchecks and sends to Skipped Posts with reason "duplicate"
- "Set prefix for selected" / "Set character for selected" — batch edit popup

**Multi-Select & Batch Edit:**
- Shift+Click to range-select rows
- Space toggles all selected checkboxes at once
- Right-click selected → "Set prefix for selected" / "Set character for selected"

**Keyboard Shortcuts:**
| Key | Action |
|-----|--------|
| `Space` | Toggle checkbox on selected row |
| `Ctrl+A` | Select all checkboxes |
| `Delete` | Uncheck selected row(s) |
| `Arrow keys` | Navigate between rows |
| `Enter` | Edit title field on selected row |
| `Shift+Click` | Range-select rows |
| `Ctrl+Z` | Undo last bulk action (tracks last 5-10) |

**Preview Panel (right side):**
- **No row selected** → subreddit statistics leaderboard: "r/Falcom: 42 posts (38 images, 4 videos) / r/Varesa_Mains: 28 posts (25 images, 3 galleries)"
- **Row selected:**
  - Images: display thumbnail (from `submission.preview` — no extra API call)
  - Videos: clickable link to open in browser
  - Galleries: thumbnail grid of all images in the gallery (from `media_metadata`), each with a checkbox. All checked by default. User can uncheck specific images to skip them during download — only checked images are saved. Useful for large galleries (20-30 images) where only a few are worth keeping.
  - Info: full original title, subreddit, post date, post flair, source URL
- No preview available → placeholder with post title

### Step 10 — Download Queue Tab

- Queued posts with per-post status: Pending, Downloading, Complete, Failed
- "Start Download" / "Pause" / "Resume" buttons
- **Drag-and-drop reorder** — prioritize specific downloads by dragging
- "Save Queue" — persist to JSON for later resume
- **Download speed / ETA** — average speed and estimated time remaining
- **Session summary** — popup after batch completes: "Downloaded 45 files (38 images, 7 videos), 3 failed, 2 skipped. Total: 230 MB"
- **System notification** — Windows toast notification (via `plyer`) on batch completion
- **"Open downloads folder"** — opens downloads directory in Explorer; also in menu bar

### Step 11 — Failed Downloads Tab

- Table: Title, Subreddit, Error Message, Retry Count
- "Retry Selected" / "Retry All" buttons
- "Export Failed" — save to file for manual inspection

### Step 12 — Skipped Posts Tab

- Posts that were unchecked when a batch was downloaded, or explicitly marked as skipped/duplicate
- Table: Title, Subreddit, Source Type, Date, Reason ("unchecked by user" / "text-only" / "ignored subreddit" / "duplicate")
- Actions: "Re-queue selected" (move back to Fetch & Classify), "Unsave selected" (unsave from Reddit), "Clear all"
- Added to `seen_posts.json` so they don't reappear on future fetches
- Persisted to `data/skipped_posts.json` across sessions

### Step 13 — Download History Tab

- Read-only searchable table of `download_log.json`: filename, Reddit permalink, subreddit, character, download date, file size
- Search/filter bar to find specific files
- Right-click: "Open file" (default viewer), "Open Reddit post" (browser), "Show in Explorer" (containing folder)

### Step 14 — Settings Tab (`ui/config_view.py`)

- Reddit API credentials (masked password field)
- Gemini API key (masked)
- Subreddit mappings editor (add/remove/edit: subreddit → prefix + default character)
- Ignored subreddits list editor
- Download paths
- Batch size slider
- "Use LLM" toggle
- "Save Settings" button
- **Export/Import Config** — migrate settings to a new machine
- **Config backup** — auto-save `config.json.bak` before every write

---

## Phase 5: NSFW/Spoiler Handling & Edge Cases

### Step 15 — NSFW & Spoiler Content Access

- Reddit has two separate flags: `over_18` (NSFW) and `spoiler` — both available via PRAW (`submission.over_18`, `submission.spoiler`)
- Not all subreddits use both tags; some use NSFW as a de facto spoiler tag
- **Both flags route to the spoilers folder** — treat identically for download destination
- PRAW can access NSFW content if the account has "I am over 18" enabled
- Spoiler-tagged posts do not require special permissions
- If NSFW posts fail via API:
  - Fallback: `yt-dlp` with browser cookies (`--cookies-from-browser`)
  - Alternative: `requests` with exported browser session cookies
  - Log which posts needed fallback
- All NSFW/Spoiler posts → `downloads/spoilers/{prefix}/`

### Step 16 — Post-Download Actions

- **Upvote** — after successful download
- **Unsave** — only if BOTH download and upvote succeeded; PRAW's `submission.unsave()` is bundled with the same session (no extra API cost)
- **Download log** — record each download in `data/download_log.json`: filepath, Reddit permalink, post ID, timestamp, pHash. Allows tracing any file back to its source.
- If unsave fails (e.g., rate limit), log it but don't treat as a download failure

---

## Decisions

| Decision | Choice |
|----------|--------|
| UI Framework | Dear PyGui (GPU-accelerated, good for media-heavy desktop app) |
| LLM | Google Gemini free tier (Gemini 1.5 Flash, 15 RPM free) |
| Storage | JSON files (simple, human-readable, easy to inspect/edit) |
| Media engine | `yt-dlp` primary (Reddit video, Imgur, catch-all), `requests` for direct images |
| Already-downloaded detection | Local `completed.json` + `submission.likes` field (free with post data) |
| Naming format | `{prefix} {character?} {title_snippet}_{timestamp}.{ext}` |
| Gallery handling | Numbered files in same folder (e.g., `trails renne post_01.png`, `_02.png`); preview panel lets user uncheck specific images to skip |
| NSFW/Spoiler folder | `downloads/spoilers/` with prefix subfolders |
| Rate limit strategy | PRAW auto-throttles; on hard failure, persist state and allow resume |
| WebP handling | Auto-convert to PNG (default) via Pillow |

---

## Verification

1. **Unit test `naming.py`** — filename generation with special chars, long titles, missing prefix, with/without character, deduplication logic
2. **Unit test `storage.py`** — JSON round-trip, duplicate prevention, merge logic
3. **Integration test Reddit fetch** — authenticate, fetch 5 saved posts, verify data structure
4. **Integration test downloads** — one post per source type (Reddit image, Reddit video, Imgur, Pixiv)
5. **Manual test UI flow** — Fetch → Classify → Select → Download → verify files in correct folders with correct names
6. **Manual test resume** — start download, kill mid-batch, restart, verify queue picks up
7. **Manual test failed retry** — force failure (bad URL), verify it appears in failed tab, retry

---

## Further Considerations

1. **Pixiv authentication** — Pixiv blocks unauthenticated downloads. May need `PHPSESSID` cookie or `pixivpy` with refresh token. Support as best-effort, log failures gracefully.
2. **Gemini rate limits** — Free tier is 15 RPM. Batching 20 titles/request handles ~300 posts/min. For 1000+ saved posts, may need pacing or classification caching.
