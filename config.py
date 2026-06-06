"""Configuration loading/saving with an auto-backup before every write."""
import copy
import json
import shutil

from paths import CONFIG_PATH, CONFIG_BAK_PATH

DEFAULT_CONFIG = {
    "reddit": {
        "client_id": "",
        "client_secret": "",
        "username": "",
        "password": "",
        "user_agent": "RDownloader/1.0 by YOUR_USERNAME",
    },
    "ollama": {
        "host": "http://localhost:11434",
        "model": "qwen3:8b",
        "think": False,
    },
    "subreddit_mappings": {},
    "ignored_subreddits": [],
    "download_path": "./downloads",
    "spoiler_path": "./downloads/spoilers",
    "use_llm": False,
    "batch_size": 25,
}


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively fill missing keys in `override` from `base`."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_config() -> dict:
    """Load config.json, filling any missing keys with defaults."""
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return copy.deepcopy(DEFAULT_CONFIG)
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        user_config = json.load(f)
    return _deep_merge(DEFAULT_CONFIG, user_config)


def save_config(config: dict) -> None:
    """Back up the existing config, then write the new one."""
    if CONFIG_PATH.exists():
        shutil.copy2(CONFIG_PATH, CONFIG_BAK_PATH)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
