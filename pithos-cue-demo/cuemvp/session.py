from __future__ import annotations

import time

from .cue_agent import CueAgent
from .events import DirectorEvent, Utterance
from .log import Entry
from .model import Script
from .orchestrator import Orchestrator


class WallClock:
    def __init__(self, t0: float = 0.0, speed: float = 1.0):
        self.t0, self.speed, self.start = t0, speed, time.monotonic()

    def now(self) -> float:
        return self.t0 + (time.monotonic() - self.start) * self.speed


class Session:
    def __init__(self, script: Script, scene: str = "foyer", speed: float = 1.0):
        self.script, self.scene, self.speed = script, scene, speed
        first_row = script.first_row(scene)
        self.clock = WallClock(script.rows[first_row].planned_t if first_row else 0.0, speed)
        self.orch = Orchestrator(script, CueAgent(script), start_idx=script.first_spoken(first_row))
        self.count = 0
        self.sent = 0

    @property
    def twin(self):
        return self.orch.twin

    @property
    def note(self) -> str:
        return self.orch.agent.last_note

    def drain(self) -> list[Entry]:
        new = self.orch.log[self.sent:]
        self.sent = len(self.orch.log)
        return new

    def tick(self) -> list[Entry]:
        self.orch.advance(self.clock.now())
        return self.drain()

    def say(self, text: str, final: bool = True) -> list[Entry]:
        t = self.clock.now()
        self.orch.advance(t)
        self.count += 1
        self.orch.feed(Utterance(round(t, 2), text, f"live{self.count}", final))
        self.orch.advance(t)
        return self.drain()

    def director(self, cue_id: str) -> list[Entry]:
        if cue_id not in self.script.cues:
            return []
        t = self.clock.now()
        self.orch.advance(t)
        self.orch.feed(DirectorEvent(t, cue_id))
        self.orch.advance(t)
        return self.drain()

    def upcoming(self, n: int = 4) -> list[dict]:
        out = []
        for _, idx in self.twin.armed(n):
            row = self.script.rows[idx]
            out.append({"idx": idx, "speaker": row.speaker, "text": row.text,
                        "cues": [c for c in row.cues if self.twin.is_pending(c)]})
        return out
