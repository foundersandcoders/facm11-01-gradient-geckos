"""Turn a session's telemetry into the transcript the observer agents read.

The observers in ../pithos (observer_window, observer_run) read a JSONL file
with one event per line: {"t", "source", "location", "text"} and, for lines
the harness matched to the script, "scripted": true. This module writes that
file, observer_transcript.jsonl, next to telemetry.jsonl in the session folder.

What goes in, in telemetry order:

- final speech segments, as `speech` lines. A segment is marked scripted, so
  observers never flag the cast's lines, when the cue agent matched it to a
  script line, or when most of its words appear in order in a script line.
  The second check catches lines the cue agent skipped over or half heard: it
  only looks a few lines ahead and only at each line's last words.
  Segments heard while Pithos was speaking are left out: they are its echo.
- what Pithos said, as scripted `speech` lines.
- fired cues, scene changes, markers and pause/resume/mute/stop, as `sm` lines.

`t` is seconds since the session started, so 00:00:00 in the observer window is
the moment the director pressed start.
"""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .matcher import norm, speech
from .model import Script, load_script

OBSERVER_TRANSCRIPT = "observer_transcript.jsonl"
ROOM = "room"
DIRECTOR_ACTIONS_SHOWN = {"pause", "resume", "mute", "stop"}
MIN_WORDS = 3  # shorter segments ("Yes.", "Done!") are too common to call scripted by wording alone
MIN_SHARE = 0.8  # share of the segment's words that must appear, in order, in one script line


class ScriptWording:
    """Tells whether a piece of speech closely follows a line of the script."""

    def __init__(self, script: Script):
        self.rows = [norm(speech(row.text)).split() for row in script.rows]
        self.row_sets = [set(words) for words in self.rows]

    def follows(self, text: str) -> bool:
        words = norm(text).split()
        if len(words) < MIN_WORDS:
            return False
        needed = MIN_SHARE * len(words)
        unique = set(words)
        for row, row_set in zip(self.rows, self.row_sets):
            if len(unique & row_set) < MIN_SHARE * len(unique):
                continue  # cheap check first: not enough shared words at all
            blocks = SequenceMatcher(None, words, row, autojunk=False).get_matching_blocks()
            if sum(block.size for block in blocks) >= needed:
                return True
        return False


def observer_lines(records: list[dict[str, Any]], script: Script | None = None) -> list[dict[str, Any]]:
    """Map telemetry records to observer transcript lines, keeping their order."""
    matched = {
        r["payload"]["segment_id"]
        for r in records
        if r["event_type"] == "script.line_matched"
    }
    wording = ScriptWording(script) if script is not None else None
    lines: list[dict[str, Any]] = []
    for record in records:
        line = _line_for(record, matched, wording, script)
        if line is not None:
            lines.append(line)
    return lines


def _line_for(record: dict[str, Any], matched: set[str], wording: ScriptWording | None,
              script: Script | None) -> dict[str, Any] | None:
    t = record["t_session_ms"] / 1000
    payload = record["payload"]
    kind = record["event_type"]

    if kind == "asr.segment":
        if not payload.get("is_final") or payload.get("during_pithos"):
            return None
        text = payload["text"].strip()
        if not text:
            return None
        line = {"t": t, "source": "speech", "location": payload.get("zone_id") or ROOM}
        if payload["segment_id"] in matched or (wording is not None and wording.follows(text)):
            line["scripted"] = True
        line["text"] = text
        return line

    if kind == "pithos.utterance":
        text = payload["text"].strip()
        if not text:
            return None
        if payload.get("interrupted"):
            text += " (cut off)"
        # A line with no script row is improvised (the game master's), not scripted.
        return {"t": t, "source": "speech", "location": ROOM, "scripted": payload.get("row_idx") is not None,
                "text": text}

    if kind == "cue.fired":
        return _sm(t, _cue_text(payload, script))
    if kind == "scene.changed":
        return _sm(t, f"Scene: {payload['to_scene']}.")
    if kind == "marker.manual":
        return _sm(t, f"Marker: {payload.get('marker') or 'unnamed'}.")
    if kind == "director.override":
        command = payload.get("command")
        if payload.get("accepted") and command in DIRECTOR_ACTIONS_SHOWN:
            return _sm(t, f"Director: {command}.")
    return None


def _sm(t: float, text: str) -> dict[str, Any]:
    return {"t": t, "source": "sm", "location": ROOM, "text": text}


def _cue_text(payload: dict[str, Any], script: Script | None) -> str:
    cue_id = payload["cue_id"]
    if payload.get("kind") == "slide":
        what = f"slide {payload.get('slide')}"
    else:
        what = f"sound {payload.get('file')}"
    if payload.get("operator") == "human":
        what += ", played live"
    cue = script.cues.get(cue_id) if script is not None else None
    desc = f" ({cue.desc})" if cue is not None and cue.desc else ""
    return f"{cue_id}: {what}{desc}."


def read_telemetry(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def write_observer_transcript(session_dir: Path, script: Script | None = None) -> Path:
    """Write observer_transcript.jsonl into the session folder and return its path."""
    script = script or load_script()
    lines = observer_lines(read_telemetry(session_dir / "telemetry.jsonl"), script)
    out = session_dir / OBSERVER_TRANSCRIPT
    with out.open("w", encoding="utf-8") as file:
        for line in lines:
            file.write(json.dumps(line, ensure_ascii=False) + "\n")
    return out


def latest_session(sessions_root: Path) -> Path | None:
    """The most recently changed session folder that has telemetry, if any."""
    candidates = [p.parent for p in sessions_root.glob("*/telemetry.jsonl")]
    return max(candidates, key=lambda p: (p / "telemetry.jsonl").stat().st_mtime, default=None)
