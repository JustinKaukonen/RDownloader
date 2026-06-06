"""Filename generation: {prefix} {character?} {title|keywords}_{timestamp}.{ext}

The character name must appear exactly once in the final name. See PLAN.md Step 4.
"""
import re
from datetime import datetime, timezone
from pathlib import Path

# Extensions we emit. .webp is intentionally absent (converted to .png on download).
_VALID_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".mp4", ".webm", ".mkv"}
_TITLE_MAX = 60


def _sanitize(text: str) -> str:
    """Lowercase, strip filesystem-unsafe characters, collapse whitespace."""
    text = text.lower()
    text = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", " ", text)  # filesystem-unsafe
    text = re.sub(r"[^\w\s-]", " ", text, flags=re.UNICODE)  # punctuation/emoji
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _strip_word(text: str, word: str) -> str:
    """Remove whole-word occurrences of `word` (case-insensitive) from text."""
    if not word:
        return text
    pattern = re.compile(rf"\b{re.escape(word)}\b", flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", pattern.sub(" ", text)).strip()


def get_prefix(post: dict, config: dict) -> str:
    """Configured prefix for the post's subreddit, else the subreddit name."""
    subreddit = post.get("subreddit", "")
    mapping = config.get("subreddit_mappings", {}).get(subreddit)
    if mapping and mapping.get("prefix"):
        return _sanitize(mapping["prefix"])
    return _sanitize(subreddit)


def _timestamp(post: dict) -> str:
    created = post.get("created_utc")
    if created:
        dt = datetime.fromtimestamp(float(created), tz=timezone.utc)
    else:
        dt = datetime.now(timezone.utc)
    return dt.strftime("%Y%m%d_%H%M%S")


def _extension(post: dict) -> str:
    """Pick an output extension from media/url metadata; default .jpg, never .webp."""
    candidate = post.get("media_url") or post.get("url") or ""
    ext = Path(candidate.split("?")[0]).suffix.lower()
    if ext == ".webp":
        return ".png"
    if ext in _VALID_EXTS:
        return ext
    if post.get("is_video"):
        return ".mp4"
    return ".jpg"


def build_stem(post: dict, config: dict, character_name: str | None = None,
               keywords: str | None = None) -> str:
    """Build the descriptive stem (no timestamp/extension) with the char-once rule."""
    prefix = get_prefix(post, config)

    # Descriptive segment: LLM keywords if given, else the (edited) title.
    descriptive = _sanitize(keywords) if keywords else _sanitize(
        post.get("title", ""))[:_TITLE_MAX].strip()

    char = (character_name or "").strip()
    char_in_prefix = bool(char) and _strip_word(prefix, char) != prefix

    if char:
        # Character is rendered once: keep it in the prefix if already there,
        # otherwise as its own segment. Either way strip it from the descriptive text.
        descriptive = _strip_word(descriptive, char)

    segments = [prefix]
    if char and not char_in_prefix:
        segments.append(_sanitize(char))
    if descriptive:
        segments.append(descriptive)

    stem = " ".join(s for s in segments if s)
    return re.sub(r"\s+", " ", stem).strip()


def generate_filename(post: dict, config: dict, character_name: str | None = None,
                      keywords: str | None = None, dest_dir: Path | None = None,
                      index: int | None = None) -> str:
    """Return a filename. If dest_dir is given, add a counter suffix to avoid clobbering.

    `index` adds a zero-padded gallery suffix (e.g. _01) before the timestamp.
    """
    stem = build_stem(post, config, character_name, keywords)
    if index is not None:
        stem = f"{stem}_{index:02d}"
    timestamp = _timestamp(post)
    ext = _extension(post)
    filename = f"{stem}_{timestamp}{ext}"

    if dest_dir is not None:
        counter = 1
        base = f"{stem}_{timestamp}"
        while (dest_dir / filename).exists():
            filename = f"{base}_{counter}{ext}"
            counter += 1
    return filename
