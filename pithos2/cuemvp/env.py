"""Read API keys from the environment or from pithos2/.env.

Copy .env.demo to .env and fill it in. A key set in the environment wins
over the one in the file. The voice mode, the game master and the observers
all read their keys through this module.
"""

from __future__ import annotations

import os
from pathlib import Path

from .paths import ENV_FILE


def read_env_file(path: Path) -> dict[str, str]:
    """Read NAME=value lines from a .env file. Missing file: no values."""
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")  # "A=b" -> ("A", "=", "b")
        if sep and not name.strip().startswith("#"):  # skip comments and lines without "="
            values[name.strip()] = value.strip().strip("\"'")
    return values


def load_key(name: str, env_file: Path = ENV_FILE) -> str:
    """Find a key: the environment wins, then the .env file. "" if neither has it."""
    return os.environ.get(name) or read_env_file(env_file).get(name, "")
