"""RDownloader entry point."""
from config import load_config
from paths import ensure_dirs
from ui.app import run


def main():
    config = load_config()
    ensure_dirs(config)
    run()


if __name__ == "__main__":
    main()
