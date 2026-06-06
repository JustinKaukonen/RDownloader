"""Unit tests for naming.py — the character-once rule, sanitizing, extensions, dedup."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import naming  # noqa: E402

CONFIG = {
    "subreddit_mappings": {
        "Falcom": {"prefix": "trails", "default_character": None},
        "Varesa_Mains": {"prefix": "genshin varesa", "default_character": "Varesa"},
    }
}


def _post(**kw):
    base = {"subreddit": "Falcom", "title": "", "url": "http://x/a.png", "created_utc": 0}
    base.update(kw)
    return base


def test_char_in_prefix_not_repeated():
    post = _post(subreddit="Varesa_Mains", title="Varesa is cute")
    stem = naming.build_stem(post, CONFIG, character_name="Varesa")
    assert stem == "genshin varesa is cute"


def test_char_not_in_prefix_inserted_once():
    post = _post(subreddit="Falcom", title="Renne fanart summer")
    stem = naming.build_stem(post, CONFIG, character_name="Renne")
    assert stem == "trails renne fanart summer"


def test_llm_keywords_path():
    post = _post(subreddit="Varesa_Mains", title="ignored title")
    stem = naming.build_stem(post, CONFIG, character_name="Varesa", keywords="cute summer")
    assert stem == "genshin varesa cute summer"


def test_no_character():
    post = _post(subreddit="Falcom", title="New game announced")
    stem = naming.build_stem(post, CONFIG, character_name=None)
    assert stem == "trails new game announced"


def test_unmapped_subreddit_uses_subreddit_name():
    post = _post(subreddit="SomeOtherSub", title="cool art")
    stem = naming.build_stem(post, CONFIG)
    assert stem == "someothersub cool art"


def test_special_chars_sanitized():
    post = _post(subreddit="Falcom", title='Re:nne <3 / "best" \\ girl?!')
    stem = naming.build_stem(post, CONFIG)
    assert "/" not in stem and "\\" not in stem and ":" not in stem
    assert '"' not in stem and "?" not in stem


def test_long_title_truncated():
    post = _post(subreddit="Falcom", title="word " * 40)
    stem = naming.build_stem(post, CONFIG)
    # "trails " prefix + up to 60 chars of title.
    assert len(stem) <= len("trails ") + 60


def test_extension_webp_becomes_png():
    post = _post(title="art", url="http://x/image.webp")
    fname = naming.generate_filename(post, CONFIG)
    assert fname.endswith(".png")


def test_extension_video_defaults_mp4():
    post = _post(title="clip", url="http://x/novel", is_video=True)
    fname = naming.generate_filename(post, CONFIG)
    assert fname.endswith(".mp4")


def test_extension_unknown_defaults_jpg():
    post = _post(title="art", url="http://x/no_ext_here")
    fname = naming.generate_filename(post, CONFIG)
    assert fname.endswith(".jpg")


def test_timestamp_format():
    post = _post(title="art", created_utc=1717250400)  # fixed epoch
    fname = naming.generate_filename(post, CONFIG)
    # _YYYYMMDD_HHMMSS.ext
    assert fname.count("_") >= 2
    assert fname.split("_")[-2].isdigit()


def test_duplicate_counter(tmp_path):
    post = _post(title="dup art", created_utc=0)
    first = naming.generate_filename(post, CONFIG, dest_dir=tmp_path)
    (tmp_path / first).write_bytes(b"x")
    second = naming.generate_filename(post, CONFIG, dest_dir=tmp_path)
    assert first != second


def test_gallery_index_suffix():
    post = _post(title="gallery", url="http://x/a.png", created_utc=0)
    fname = naming.generate_filename(post, CONFIG, index=3)
    assert "_03_" in fname
