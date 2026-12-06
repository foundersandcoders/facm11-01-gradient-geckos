from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .bus import EventBus
from .cue_agent import CueAgent
from .events import DirectorEvent, PithosSpeech, Utterance, fmt_t
from .gm import Beats, GameMaster, GMConfig, GMDriver, load_beats, offline_speaker
from .log import Entry
from .model import Script
from .observer_export import write_observer_transcript
from .orchestrator import Event, Orchestrator
from .telemetry import SessionWriter, new_session_id


class WallClock:
    def __init__(self, t0: float = 0.0, speed: float = 1.0):
        self.t0, self.speed, self.start = t0, speed, time.monotonic()

    def now(self) -> float:
        return self.t0 + (time.monotonic() - self.start) * self.speed


def scene_origin(script: Script, scene: str) -> tuple[int, float]:
    first_row = script.first_row(scene)
    return first_row, script.rows[first_row].planned_t


def open_bus(kind: str, origin: float, sessions_root: Path | None,
             started: datetime | None = None) -> tuple[EventBus, SessionWriter | None]:
    started = started or datetime.now(timezone.utc)
    session_id = new_session_id(kind, started, sessions_root)
    bus = EventBus(session_id, origin, started)
    if sessions_root is None:
        return bus, None
    writer = SessionWriter(sessions_root, session_id)
    bus.subscribe(writer)
    return bus, writer


@dataclass(frozen=True)
class OfflineRun:
    log: list[Entry]
    fired: dict[str, float]
    dropped: frozenset[str]
    directory: Path | None


def run_with_gm(orch: Orchestrator, driver: GMDriver, events: list[Event], start: float,
                tick: float = 0.5, tail: float = 15.0) -> list[Entry]:
    """Replay events on a simulated clock, stepping the game master every tick of show time."""
    for e in events:
        orch.feed(e)
    end = max((e.t for e in events), default=start) + tail
    t = start
    while t <= end:
        orch.advance(t)
        driver.step(t)
        t = round(t + tick, 6)
    orch.advance(float("inf"))
    return orch.log


def run_offline(script: Script, events: list[Event], first_row: int, sessions_root: Path | None,
                started: datetime | None = None, gm: GameMaster | None = None,
                gm_config: GMConfig | None = None, beats: Beats | None = None) -> OfflineRun:
    origin = script.rows[first_row].planned_t
    bus, writer = open_bus("sim", origin, sessions_root, started)
    try:
        orch = Orchestrator(script, CueAgent(script), start_idx=script.first_spoken(first_row), bus=bus)
        if gm is None:
            log = orch.run(events)
        else:
            driver = GMDriver(orch, gm, gm_config or GMConfig(), beats or load_beats(), offline_speaker(orch),
                              sync=True)
            log = run_with_gm(orch, driver, events, origin)
    finally:
        if writer is not None:
            writer.close()
    if writer is not None:
        write_observer_transcript(writer.directory, script)
    return OfflineRun(log, dict(orch.twin.fired), frozenset(orch.twin.dropped),
                      writer.directory if writer else None)


class Session:
    def __init__(self, script: Script, scene: str = "foyer", speed: float = 1.0,
                 sessions_root: Path | None = None, kind: str = "live"):
        self.script, self.scene, self.speed = script, scene, speed
        first_row, origin = scene_origin(script, scene)
        self.clock = WallClock(origin, speed)
        bus, self.writer = open_bus(kind, origin, sessions_root)
        self.orch = Orchestrator(script, CueAgent(script), start_idx=script.first_spoken(first_row), bus=bus)
        self.count = 0
        self.sent = 0

    @property
    def twin(self):
        return self.orch.twin

    @property
    def note(self) -> str:
        return self.orch.agent.last_note

    @property
    def directory(self) -> Path | None:
        return self.writer.directory if self.writer else None

    def close(self) -> None:
        if self.writer is not None and not self.writer.discard_if_empty():
            write_observer_transcript(self.writer.directory, self.script)

    def stamp(self, t: float | None = None) -> str:
        """Clock text for t (default: now), counting from 00:00:00 at the session start."""
        return fmt_t(self.clock.now() if t is None else t, self.clock.t0)

    def speaking(self) -> bool:
        return self.orch.speaking(self.clock.now())

    def drain(self) -> list[Entry]:
        new = self.orch.log[self.sent:]
        self.sent = len(self.orch.log)
        return new

    def tick(self) -> list[Entry]:
        self.orch.advance(self.clock.now())
        return self.drain()

    def push(self, event: Event) -> list[Entry]:
        self.orch.advance(event.t)
        self.orch.feed(event)
        self.orch.advance(event.t)
        return self.drain()

    def say(self, text: str, final: bool = True, source: str = "mic", lag_ms: int | None = None,
            confidence: float | None = None) -> list[Entry]:
        self.count += 1
        return self.push(Utterance(round(self.clock.now(), 2), text, f"live{self.count}", final,
                                   source, lag_ms, confidence))

    def director(self, action: str = "fire", cue_id: str | None = None, marker: str | None = None,
                 reason: str | None = None) -> list[Entry]:
        return self.push(DirectorEvent(self.clock.now(), cue_id, action, marker, reason))

    def pithos(self, speaking: bool, row_idx: int | None = None, text: str = "", tts_ms: int | None = None,
               cache_hit: bool | None = None) -> list[Entry]:
        return self.push(PithosSpeech(self.clock.now(), speaking, row_idx, text, tts_ms, cache_hit))

    def upcoming(self, n: int = 4) -> list[dict]:
        out = []
        for _, idx in self.twin.armed(n):
            row = self.script.rows[idx]
            out.append({"idx": idx, "speaker": row.speaker, "text": row.text,
                        "cues": [c for c in row.cues if self.twin.is_pending(c)]})
        return out
