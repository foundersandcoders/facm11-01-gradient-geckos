from __future__ import annotations

from pathlib import Path

from ..env import load_key
from ..paths import ENV_FILE

KEY_NAME = "DEEPGRAM_API_KEY"


class MissingKeyError(RuntimeError):
    pass


def deepgram_key(env_file: Path = ENV_FILE) -> str:
    key = load_key(KEY_NAME, env_file)
    if not key:
        raise MissingKeyError(f"{KEY_NAME} is not set. Put it in {env_file} or in the environment.")
    return key
