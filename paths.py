"""Centralized filesystem paths, all resolved relative to the project root."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
CONFIG_PATH = ROOT / "config.json"
CONFIG_BAK_PATH = ROOT / "config.json.bak"


def ensure_dirs(config: dict | None = None) -> None:
    """Create data/ and the configured download folders if they don't exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if config:
        Path(config["download_path"]).mkdir(parents=True, exist_ok=True)
        Path(config["spoiler_path"]).mkdir(parents=True, exist_ok=True)


def data_file(name: str) -> Path:
    return DATA_DIR / name
