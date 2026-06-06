"""Source detection and per-source download strategies.

Direct images use `requests`; videos / Imgur / Pixiv / unknown fall back to `yt-dlp`.
Downloads route to downloads/spoilers/{prefix}/ when over_18 or spoiler is set.
"""
import re
from enum import Enum, auto
from pathlib import Path

import requests

import naming
import storage

_IMG_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
_VID_EXTS = (".mp4", ".webm", ".mkv", ".mov")
_UA = "RDownloader/1.0"


class Source(Enum):
    REDDIT_IMAGE = auto()
    REDDIT_VIDEO = auto()
    REDDIT_GALLERY = auto()
    IMGUR = auto()
    PIXIV = auto()
    DIRECT_LINK = auto()
    UNKNOWN = auto()


def detect_source(url: str) -> Source:
    u = (url or "").lower()
    if "i.redd.it" in u:
        return Source.REDDIT_IMAGE
    if "v.redd.it" in u:
        return Source.REDDIT_VIDEO
    if "reddit.com/gallery" in u:
        return Source.REDDIT_GALLERY
    if "imgur.com" in u:
        return Source.IMGUR
    if "pixiv.net" in u or "pximg.net" in u:
        return Source.PIXIV
    path = u.split("?")[0]
    if path.endswith(_IMG_EXTS) or path.endswith(_VID_EXTS):
        return Source.DIRECT_LINK
    return Source.UNKNOWN


# --- destination -------------------------------------------------------------


def dest_dir_for(post: dict, config: dict) -> Path:
    base = config["spoiler_path"] if (post.get("over_18") or post.get("spoiler")) \
        else config["download_path"]
    prefix = naming.get_prefix(post, config) or "misc"
    path = Path(base) / prefix
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- raw download helpers ----------------------------------------------------


def _download_direct(url: str, dest_path: Path) -> Path:
    headers = {"User-Agent": _UA}
    if "pximg.net" in url or "pixiv.net" in url:
        headers["Referer"] = "https://www.pixiv.net/"
    with requests.get(url, headers=headers, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(dest_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 16):
                f.write(chunk)
    return dest_path


def _download_ytdlp(url: str, dest_dir: Path, stem: str, post: dict) -> Path:
    import yt_dlp

    outtmpl = str(dest_dir / f"{stem}.%(ext)s")
    opts = {
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "merge_output_format": "mp4",
    }
    if detect_source(url) == Source.PIXIV:
        opts["http_headers"] = {"Referer": "https://www.pixiv.net/"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return Path(ydl.prepare_filename(info))


# --- post-processing ---------------------------------------------------------


def _convert_webp(path: Path) -> Path:
    """Convert a .webp image to .png (lossless), delete the original."""
    from PIL import Image

    png_path = path.with_suffix(".png")
    with Image.open(path) as img:
        img.save(png_path, "PNG")
    path.unlink(missing_ok=True)
    return png_path


def _verify_image(path: Path) -> bool:
    from PIL import Image

    try:
        with Image.open(path) as img:
            img.verify()
        return True
    except Exception:
        return False


def _phash(path: Path) -> str | None:
    try:
        import imagehash
        from PIL import Image

        with Image.open(path) as img:
            return str(imagehash.phash(img))
    except Exception:
        return None


def _finalize(path: Path, post: dict) -> tuple[Path, str | None]:
    """WebP-convert, integrity-check, compute pHash. Raises on corruption."""
    if path.suffix.lower() == ".webp":
        path = _convert_webp(path)

    ext = path.suffix.lower()
    if ext in _IMG_EXTS or ext == ".png":
        if not _verify_image(path):
            raise ValueError(f"corrupt image: {path.name}")
        return path, _phash(path)
    # video / other: require non-zero size
    if path.stat().st_size == 0:
        raise ValueError(f"empty file: {path.name}")
    return path, None


# --- public entry point ------------------------------------------------------


def download_post(post: dict, config: dict) -> dict:
    """Download a single post's media. Returns {success, files, error}."""
    dest = dest_dir_for(post, config)
    source = detect_source(post.get("url", ""))
    character = post.get("character")
    keywords = post.get("keywords")
    files: list[str] = []

    try:
        if source == Source.REDDIT_GALLERY:
            items = post.get("gallery_items") or []
            if not items:
                raise ValueError("gallery has no downloadable items")
            for i, item_url in enumerate(items, start=1):
                fname = naming.generate_filename(
                    {**post, "media_url": item_url}, config, character, keywords,
                    dest_dir=dest, index=i)
                final, ph = _finalize(_download_direct(item_url, dest / fname), post)
                files.append(str(final))
                storage.append_download_log({
                    "filepath": str(final), "permalink": post.get("permalink"),
                    "post_id": post.get("id"), "phash": ph})

        elif source in (Source.REDDIT_IMAGE, Source.DIRECT_LINK):
            fname = naming.generate_filename(post, config, character, keywords, dest_dir=dest)
            final, ph = _finalize(_download_direct(post["url"], dest / fname), post)
            files.append(str(final))
            storage.append_download_log({
                "filepath": str(final), "permalink": post.get("permalink"),
                "post_id": post.get("id"), "phash": ph})

        else:  # REDDIT_VIDEO, IMGUR, PIXIV, UNKNOWN -> yt-dlp
            stem = naming.build_stem(post, config, character, keywords)
            stem = f"{stem}_{naming._timestamp(post)}"
            raw = _download_ytdlp(post["url"], dest, _sanitize_stem(stem), post)
            final, ph = _finalize(raw, post)
            files.append(str(final))
            storage.append_download_log({
                "filepath": str(final), "permalink": post.get("permalink"),
                "post_id": post.get("id"), "phash": ph})

        return {"success": True, "files": files, "error": None}
    except Exception as exc:  # noqa: BLE001 — any failure is a download failure
        return {"success": False, "files": files, "error": str(exc)}


def _sanitize_stem(stem: str) -> str:
    """yt-dlp outtmpl safety: drop characters Windows rejects in paths."""
    return re.sub(r'[<>:"/\\|?*]', " ", stem).strip()
