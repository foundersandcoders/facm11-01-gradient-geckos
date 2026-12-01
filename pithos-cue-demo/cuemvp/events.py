from __future__ import annotations

from dataclasses import dataclass

DIRECTOR_ACTIONS = ("fire", "go", "skip", "mute", "pause", "resume", "stop", "marker")


@dataclass(frozen=True)
class Utterance:
    t: float
    text: str
    event_id: str
    final: bool = True
    source: str = "mic"
    lag_ms: int | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class DirectorEvent:
    t: float
    cue_id: str | None = None
    action: str = "fire"
    marker: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class PithosSpeech:
    t: float
    speaking: bool
    row_idx: int | None = None
    text: str = ""
    tts_ms: int | None = None
    cache_hit: bool | None = None


def fmt_t(t: float) -> str:
    total = round(t) + 15 * 3600 + 50 * 60
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"
