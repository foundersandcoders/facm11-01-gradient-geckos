from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Utterance:
    t: float
    text: str
    event_id: str
    final: bool = True


@dataclass(frozen=True)
class DirectorEvent:
    t: float
    cue_id: str


def fmt_t(t: float) -> str:
    total = int(round(t)) + 15 * 3600 + 50 * 60
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"
