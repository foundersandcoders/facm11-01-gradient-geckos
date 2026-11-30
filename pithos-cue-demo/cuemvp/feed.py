from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .events import DIRECTOR_ACTIONS, DirectorEvent, PithosSpeech, Utterance

FeedEvent = Utterance | DirectorEvent | PithosSpeech


def load_feed(path: Path, origin: float = 0.0) -> list[FeedEvent]:
    events: list[FeedEvent] = []
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                events.append(parse_item(json.loads(line), origin, f"f{number}"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path.name} line {number}: {exc}") from exc
    return events


def parse_item(value: Any, origin: float, event_id: str) -> FeedEvent:
    if not isinstance(value, dict):
        raise TypeError("feed item must be an object")
    t = value.get("t")
    if not isinstance(t, (int, float)) or isinstance(t, bool) or not math.isfinite(t) or t < 0:
        raise ValueError("t must be a non-negative number of seconds")
    at = origin + t
    if "text" in value and "pithos" not in value:
        text, final = value["text"], value.get("final", True)
        if not isinstance(text, str) or not isinstance(final, bool):
            raise ValueError("text must be a string and final a boolean")
        return Utterance(at, text, event_id, final)
    if "director" in value:
        action = value["director"]
        if action not in DIRECTOR_ACTIONS:
            raise ValueError(f"unknown director action {action!r}")
        return DirectorEvent(at, value.get("cue"), action, value.get("marker"), value.get("reason"))
    if "pithos" in value:
        state = value["pithos"]
        if state not in ("start", "end"):
            raise ValueError("pithos must be 'start' or 'end'")
        row = value.get("row")
        if row is not None and (not isinstance(row, int) or isinstance(row, bool)):
            raise ValueError("row must be an integer")
        return PithosSpeech(at, state == "start", row, str(value.get("text", "")))
    raise ValueError("feed item needs 'text', 'director' or 'pithos'")
