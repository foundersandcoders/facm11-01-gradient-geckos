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


def fmt_t(t: float, origin: float = 0.0) -> str:
    """Show clock time t as HH:MM:SS since origin, the moment the session started.

    It rounds to milliseconds and then drops the fraction, as the telemetry and
    the observer window do, so the director clock and the observer cards agree.
    """
    total = max(0, round((t - origin) * 1000)) // 1000
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"
