from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import httpx
import numpy as np

from . import DEFAULT_VOICE
from .mixer import SAMPLE_RATE

SPEAK_URL = "https://api.deepgram.com/v1/speak"
DEMO_SLOTS: dict[str, Sequence[str]] = {
    "Name": ["Pithos"],
    "role": ["practitioner"],
    "Number": ["Twelve", "Seven", "Three", "Two"],
}
SLOT = re.compile(r"\[([^\]]*)\]")
STAGE_DIRECTION = re.compile(r"\([^)]*\)")
ALTERNATIVE = "(Or:)"


def is_templated(text: str) -> bool:
    return bool(SLOT.search(text)) or ALTERNATIVE in text


def spoken_text(text: str, slots: Mapping[str, Sequence[str]] = DEMO_SLOTS) -> str:
    used: dict[str, int] = {}

    def fill(match: re.Match) -> str:
        name = match.group(1).strip()
        values = slots.get(name)
        if values:
            index = used.get(name, 0)
            used[name] = index + 1
            return values[min(index, len(values) - 1)]
        if "/" in name:
            return name.split("/")[0].strip()
        return ""

    text = text.split(ALTERNATIVE)[0]
    text = SLOT.sub(fill, text)
    text = STAGE_DIRECTION.sub(" ", text)
    text = re.sub(r"[*_]", "", text)
    text = re.sub(r"\s+", " ", text)
    return re.sub(r" ([.,!?;:])", r"\1", text).strip()


def to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0


def to_pcm(samples: np.ndarray) -> bytes:
    return np.clip(np.round(np.asarray(samples) * 32768.0), -32768, 32767).astype("<i2").tobytes()


class Aura:
    def __init__(self, key: str, voice: str = DEFAULT_VOICE, client: httpx.Client | None = None):
        self.key, self.voice = key, voice
        self.client = client or httpx.Client(timeout=httpx.Timeout(15.0, connect=5.0))

    def stream(self, text: str) -> Iterator[np.ndarray]:
        carry = b""
        with self.client.stream(
            "POST", SPEAK_URL,
            params={"model": self.voice, "encoding": "linear16", "sample_rate": SAMPLE_RATE, "container": "none"},
            headers={"Authorization": f"Token {self.key}"},
            json={"text": text},
        ) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                data = carry + chunk
                cut = len(data) - len(data) % 2
                carry = data[cut:]
                if cut:
                    yield to_float(data[:cut])

    def render(self, text: str) -> np.ndarray:
        parts = list(self.stream(text))
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


class Cache:
    def __init__(self, root: Path, voice: str = DEFAULT_VOICE):
        self.root, self.voice = root, voice

    def path(self, text: str) -> Path:
        digest = hashlib.sha256(f"{self.voice}|{SAMPLE_RATE}|{text}".encode()).hexdigest()[:20]
        return self.root / f"{digest}.pcm"

    def get(self, text: str) -> np.ndarray | None:
        path = self.path(text)
        return to_float(path.read_bytes()) if path.is_file() else None

    def put(self, text: str, samples: np.ndarray) -> Path:
        path = self.path(text)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(to_pcm(samples))
        partial.replace(path)
        return path
