from __future__ import annotations

import heapq
import itertools

from .cue_agent import CueAgent
from .events import DirectorEvent, Utterance
from .log import Entry
from .model import Script
from .twin import Twin

Event = Utterance | DirectorEvent


class Orchestrator:
    def __init__(self, script: Script, agent: CueAgent, start_idx: int = 0):
        self.script, self.agent = script, agent
        self.twin = Twin(script)
        self.twin.cursor = start_idx - 1
        self.log: list[Entry] = []
        self.scene: str | None = None
        self.queue: list = []
        self.seq = itertools.count()

    def push(self, t: float, kind: str, payload) -> None:
        heapq.heappush(self.queue, (t, next(self.seq), kind, payload))

    def feed(self, event: Event) -> None:
        self.push(event.t, "utt" if isinstance(event, Utterance) else "director", event)

    def next_due(self) -> float:
        return self.queue[0][0] if self.queue else float("inf")

    def advance(self, until: float) -> None:
        while self.queue and self.queue[0][0] <= until:
            t, _, kind, payload = heapq.heappop(self.queue)
            getattr(self, f"on_{kind}")(t, payload)

    def run(self, events: list[Event]) -> list[Entry]:
        for e in events:
            self.feed(e)
        self.advance(float("inf"))
        return self.log

    def on_utt(self, t: float, utt: Utterance) -> None:
        match = self.agent.observe(utt, self.twin)
        if match:
            self.reach(match.idx, t, "fuzzy", match.score, fire_row_cues=True)

    def on_director(self, t: float, event: DirectorEvent) -> None:
        if not self.twin.is_pending(event.cue_id):
            return
        self.reach(self.script.cues[event.cue_id].row_idx, t, "director", None, fire_row_cues=False)
        self.fire(event.cue_id, t, "director")

    def on_timer(self, t: float, cue_id: str) -> None:
        if self.twin.is_pending(cue_id):
            self.fire(cue_id, t, "timer")

    def reach(self, idx: int, t: float, via: str, score: float | None, fire_row_cues: bool) -> None:
        tw = self.twin
        if idx > tw.cursor:
            for cue_id in tw.advance(idx, t):
                cue = self.script.cues[cue_id]
                if cue.on_skip == "catch_up":
                    self.fire(cue_id, t, "catch_up", score)
                else:
                    tw.dropped.add(cue_id)
                    self.log.append(Entry(t, "MISSED", cue_id, cue.row_idx, "skipped", score, "jumped over"))
            row = self.script.rows[idx]
            self.log.append(Entry(t, "CURSOR", row_idx=idx, via=via, score=score,
                                  detail=f"reached idx {idx}: {row.text[:60]!r}"))
            if row.scene_id != self.scene:
                self.scene = row.scene_id
                drift = tw.drift(idx)
                self.log.append(Entry(t, "SCENE", row_idx=idx, detail=f"{row.scene_id}  drift {drift:+.0f}s"))
        if fire_row_cues:
            for cue_id in self.script.rows[idx].cues:
                if tw.is_pending(cue_id) and self.script.cues[cue_id].trigger != "director":
                    self.fire(cue_id, t, via, score)

    def fire(self, cue_id: str, t: float, via: str, score: float | None = None) -> None:
        cue = self.script.cues[cue_id]
        self.twin.fired[cue_id] = t
        what = f"sound {cue.file}" if cue.kind == "sound" else f"slide {cue.slide}"
        kind = "NOTIFY" if cue.operator == "human" else "FIRE"
        if kind == "NOTIFY":
            what += "  (live, operator does this)"
        self.log.append(Entry(t, kind, cue_id, cue.row_idx, via, score, what))
        for other in self.script.cues.values():
            if other.after_cue == cue_id and self.twin.is_pending(other.id):
                self.push(t + other.seconds, "timer", other.id)
