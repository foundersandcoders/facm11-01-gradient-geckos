from __future__ import annotations

import os
from pathlib import Path

from ..paths import ROOT

KEY_NAME = "DEEPGRAM_API_KEY"


class MissingKeyError(RuntimeError):
    pass


def read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and not name.strip().startswith("#"):
            values[name.strip()] = value.strip().strip("\"'")
    return values


def deepgram_key(env_file: Path = ROOT / ".env") -> str:
    key = os.environ.get(KEY_NAME) or read_env_file(env_file).get(KEY_NAME, "")
    if not key:
        raise MissingKeyError(f"{KEY_NAME} is not set. Put it in {env_file} or in the environment.")
    return key
