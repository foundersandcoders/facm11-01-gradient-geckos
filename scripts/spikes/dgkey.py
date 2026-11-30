import os
from pathlib import Path


def deepgram_key() -> str:
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip() == "DEEPGRAM_API_KEY":
                os.environ.setdefault("DEEPGRAM_API_KEY", value.strip().strip("\"'"))
    key = os.environ.get("DEEPGRAM_API_KEY", "")
    if not key:
        raise SystemExit("DEEPGRAM_API_KEY is not set")
    return key
