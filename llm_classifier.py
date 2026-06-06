"""Local LLM post classification via Ollama.

Sends batches of post titles + subreddit context to a local Ollama model and asks
for structured JSON: is the post downloadable media, what character is shown, and
which prefix to use. Falls back to "all media downloadable" if Ollama is unreachable
or use_llm is disabled.
"""
import json

# JSON schema Ollama enforces on the model output (structured outputs).
_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "post_id": {"type": "string"},
                    "suggested_prefix": {"type": "string"},
                    "character_name": {"type": "string"},
                    "is_downloadable": {"type": "boolean"},
                    "confidence": {"type": "number"},
                    "reasoning": {"type": "string"},
                },
                "required": ["post_id", "is_downloadable"],
            },
        }
    },
    "required": ["results"],
}

_SYSTEM = (
    "You classify saved Reddit posts for a fan-art downloader. For each post decide:\n"
    "1. is_downloadable: true if it is an image/gif/video/gallery worth saving (fan art, "
    "screenshots, clips); false for text posts, discussions, questions, news, links.\n"
    "2. character_name: the single character depicted if the title names one, else \"\".\n"
    "3. suggested_prefix: pick from the provided subreddit->prefix mappings; if the post's "
    "subreddit isn't mapped, use the subreddit name lowercased.\n"
    "Return strict JSON matching the schema. confidence is 0..1."
)


def _build_user_prompt(posts: list[dict], mappings: dict) -> str:
    mapping_lines = [f"  r/{sub} -> prefix '{m.get('prefix')}', "
                     f"default character '{m.get('default_character')}'"
                     for sub, m in mappings.items()]
    post_lines = [
        f"  post_id={p['id']} | r/{p.get('subreddit')} | flair={p.get('link_flair_text')} "
        f"| title={p.get('title')!r}"
        for p in posts
    ]
    return (
        "Subreddit -> prefix mappings:\n" + ("\n".join(mapping_lines) or "  (none)") +
        "\n\nPosts to classify:\n" + "\n".join(post_lines)
    )


def _fallback(posts: list[dict]) -> list[dict]:
    """No LLM: treat all non-text posts as downloadable, no character/prefix guess."""
    out = []
    for p in posts:
        flair = (p.get("link_flair_text") or "").lower()
        is_text = any(k in flair for k in ("discussion", "question", "news"))
        out.append({
            "post_id": p["id"],
            "suggested_prefix": None,
            "character_name": None,
            "is_downloadable": not is_text,
            "confidence": 0.0,
            "reasoning": "fallback (LLM disabled/unavailable)",
        })
    return out


def classify_posts(posts: list[dict], config: dict, batch_size: int = 20,
                   progress=None) -> list[dict]:
    """Classify posts; returns one result dict per post (order not guaranteed)."""
    if not config.get("use_llm") or not posts:
        return _fallback(posts)

    try:
        import ollama
    except ImportError:
        return _fallback(posts)

    oc = config["ollama"]
    client = ollama.Client(host=oc.get("host"))
    mappings = config.get("subreddit_mappings", {})
    results: list[dict] = []

    for start in range(0, len(posts), batch_size):
        batch = posts[start:start + batch_size]
        try:
            resp = client.chat(
                model=oc.get("model", "qwen3:8b"),
                messages=[
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": _build_user_prompt(batch, mappings)},
                ],
                format=_RESULT_SCHEMA,
                think=oc.get("think", False),
                options={"temperature": 0},
            )
            parsed = json.loads(resp["message"]["content"])
            results.extend(_normalize(parsed.get("results", []), batch))
        except Exception:
            results.extend(_fallback(batch))
        if progress:
            progress(min(start + batch_size, len(posts)))

    return results


def _normalize(raw_results: list[dict], batch: list[dict]) -> list[dict]:
    """Coerce empty strings to None and backfill any posts the model dropped."""
    by_id = {r.get("post_id"): r for r in raw_results}
    out = []
    for p in batch:
        r = by_id.get(p["id"])
        if not r:
            out.extend(_fallback([p]))
            continue
        out.append({
            "post_id": p["id"],
            "suggested_prefix": (r.get("suggested_prefix") or None),
            "character_name": (r.get("character_name") or None),
            "is_downloadable": bool(r.get("is_downloadable", True)),
            "confidence": float(r.get("confidence", 0.0) or 0.0),
            "reasoning": r.get("reasoning", ""),
        })
    return out


def apply_classifications(posts: list[dict], results: list[dict]) -> list[dict]:
    """Merge classification results back into post dicts in place."""
    by_id = {r["post_id"]: r for r in results}
    for p in posts:
        r = by_id.get(p["id"])
        if not r:
            continue
        if r.get("character_name"):
            p["character"] = r["character_name"]
        if r.get("suggested_prefix"):
            p["suggested_prefix"] = r["suggested_prefix"]
        p["checked"] = bool(r.get("is_downloadable", True))
        p["llm_confidence"] = r.get("confidence")
    return posts
