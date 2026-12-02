from __future__ import annotations

import heapq
import itertools
from dataclasses import replace
from datetime import datetime, timezone

from .bus import EventBus
from .cue_agent import CueAgent, Match
from .events import DIRECTOR_ACTIONS, DirectorEvent, PithosSpeech, Utterance
from .log import Entry
from .model import Script
from .twin import Twin

Event = Utterance | DirectorEvent | PithosSpeech
EVENT_KINDS = {Utterance: "utt", DirectorEvent: "director", PithosSpeech: "pithos"}
GATE_TAIL_S = 0.5
OVERRIDE_ACTIONS = {
    "fire": "fire",
    "go": "fire",
    "skip": "skip",
    "mute": "mute",
    "pause": "pause",
    "resume": "resume",
    "stop": "stop",
}


class Orchestrator:
    def __init__(self, script: Script, agent: CueAgent, start_idx: int = 0, bus: EventBus | None = None):
        self.script, self.agent = script, agent
        self.twin = Twin(script)
        self.twin.cursor = start_idx - 1
        self.bus = bus or EventBus("unsaved", 0.0, datetime.now(timezone.utc))
        if 0 <= start_idx < len(script.rows):
            self.bus.scene_id = script.rows[start_idx].scene_id
        self.log: list[Entry] = []
        self.scene: str | None = None
        self.queue: list = []
        self.seq = itertools.count()
        self.paused = False
        self.stopped = False
        self.held: list[str] = []
        self.pithos: PithosSpeech | None = None
        self.gate_until = float("-inf")
        self.correlations = itertools.count(1)
        self.segments = itertools.count(1)

    def push(self, t: float, kind: str, payload) -> None:
        heapq.heappush(self.queue, (t, next(self.seq), kind, payload))

    def feed(self, event: Event) -> None:
        self.push(event.t, EVENT_KINDS[type(event)], event)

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

    def speaking(self, t: float) -> bool:
        return self.pithos is not None or t < self.gate_until

    def next_pending(self) -> str | None:
        for row in self.script.rows[max(self.twin.cursor, 0):]:
            for cue_id in row.cues:
                if self.twin.is_pending(cue_id):
                    return cue_id
        return None

    def on_utt(self, t: float, utt: Utterance) -> None:
        during = self.speaking(t)
        segment_id = f"a{next(self.segments):05d}"
        self.bus.publish(t, "stt", "asr.segment", {
            "segment_id": segment_id,
            "utterance_id": utt.event_id,
            "text": utt.text,
            "zone_id": "room",
            "start_ms": None,
            "end_ms": None,
            "confidence": utt.confidence,
            "language": "en",
            "is_final": utt.final,
            "during_pithos": during,
            "source": utt.source,
            "stt_lag_ms": utt.lag_ms,
        })
        if during or self.paused or self.stopped:
            return
        match = self.agent.observe(utt, self.twin)
        if match:
            self.bus.publish(t, "cue_agent", "script.line_matched", {
                "segment_id": segment_id,
                "row_idx": match.idx,
                "match_score": match.score,
            })
            self.reach(match.idx, t, "fuzzy", match.score, fire_row_cues=True, match=match, segment_id=segment_id)

    def on_pithos(self, t: float, event: PithosSpeech) -> None:
        if event.speaking:
            known_row = event.row_idx is not None and 0 <= event.row_idx < len(self.script.rows)
            self.pithos = event if known_row or event.row_idx is None else replace(event, row_idx=None)
            return
        started = self.pithos
        if started is None:
            return
        self.end_pithos(t, interrupted=False, text=event.text)
        if not self.paused and not self.stopped and started.row_idx is not None:
            self.reach(started.row_idx, t, "pithos", None, fire_row_cues=True)

    def end_pithos(self, t: float, interrupted: bool, text: str = "") -> None:
        started = self.pithos
        if started is None:
            return
        self.pithos = None
        self.gate_until = t + GATE_TAIL_S
        row_text = self.script.rows[started.row_idx].text if started.row_idx is not None else ""
        spoken = text or started.text or row_text
        self.bus.publish(t, "pithos", "pithos.utterance", {
            "row_idx": started.row_idx,
            "text": spoken,
            "trigger_event_id": None,
            "generation_ms": None,
            "tts_ms": started.tts_ms,
            "cache_hit": started.cache_hit,
            "duration_ms": round((t - started.t) * 1000),
            "interrupted": interrupted,
        })
        detail = ("(interrupted) " if interrupted else "") + spoken[:60]
        self.log.append(Entry(t, "PITHOS", row_idx=started.row_idx, via="pithos", detail=detail))

    def on_director(self, t: float, event: DirectorEvent) -> None:
        if event.action not in DIRECTOR_ACTIONS:
            raise ValueError(f"unknown director action: {event.action}")
        if self.stopped:
            self.override(t, event, event.cue_id, accepted=False, reason="show stopped")
            return
        if event.action == "marker":
            self.bus.publish(t, "director", "marker.manual", {"marker": event.marker, "zone_id": "room"})
            self.log.append(Entry(t, "MARKER", via="director", detail=event.marker or ""))
            return
        if event.action in ("fire", "go", "skip"):
            self.director_cue(t, event)
            return
        self.override(t, event)
        self.log.append(Entry(t, event.action.upper(), via="director", detail=event.reason or ""))
        if event.action in ("mute", "stop"):
            self.end_pithos(t, interrupted=True)
        if event.action == "pause":
            self.paused = True
        elif event.action == "resume":
            self.paused = False
            self.agent.reset_stream()
            held, self.held = self.held, []
            for cue_id in held:
                if self.twin.is_pending(cue_id):
                    self.fire(cue_id, t, "timer")
        elif event.action == "stop":
            self.stopped = True

    def director_cue(self, t: float, event: DirectorEvent) -> None:
        cue_id = event.cue_id if event.action == "fire" else event.cue_id or self.next_pending()
        if cue_id is None:
            self.override(t, event, None, accepted=False, reason="no pending cue")
            return
        if cue_id not in self.script.cues:
            self.override(t, event, cue_id, accepted=False, reason="unknown cue")
            return
        if not self.twin.is_pending(cue_id):
            self.override(t, event, cue_id, accepted=False, reason="cue already fired or dropped")
            return
        cue = self.script.cues[cue_id]
        if event.action == "skip":
            self.override(t, event, cue_id)
            self.twin.dropped.add(cue_id)
            self.log.append(Entry(t, "SKIP", cue_id, cue.row_idx, "director", None, "skipped by the director"))
            return
        correlation_id = self.new_correlation(cue_id)
        self.override(t, event, cue_id, correlation_id=correlation_id)
        self.reach(cue.row_idx, t, "director", None, fire_row_cues=False)
        self.fire(cue_id, t, "director", correlation_id=correlation_id)

    def override(
        self,
        t: float,
        event: DirectorEvent,
        cue_id: str | None = None,
        accepted: bool = True,
        reason: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        self.bus.publish(t, "director", "director.override", {
            "action": OVERRIDE_ACTIONS.get(event.action, event.action),
            "command": event.action,
            "cue_id": cue_id,
            "accepted": accepted,
            "reason": reason or event.reason,
        }, correlation_id)
        if not accepted:
            self.log.append(Entry(t, "REJECT", cue_id, via="director", detail=f"{event.action}: {reason}"))

    def on_timer(self, t: float, cue_id: str) -> None:
        if self.stopped or not self.twin.is_pending(cue_id):
            return
        if self.paused:
            self.held.append(cue_id)
            return
        self.fire(cue_id, t, "timer")

    def reach(
        self,
        idx: int,
        t: float,
        via: str,
        score: float | None,
        fire_row_cues: bool,
        match: Match | None = None,
        segment_id: str | None = None,
    ) -> None:
        tw = self.twin
        if idx > tw.cursor:
            for cue_id in tw.advance(idx, t):
                cue = self.script.cues[cue_id]
                if cue.on_skip == "catch_up":
                    self.fire(cue_id, t, "catch_up", score)
                else:
                    tw.dropped.add(cue_id)
                    self.log.append(Entry(t, "MISSED", cue_id, cue.row_idx, "skipped", score, "jumped over"))
                    self.bus.publish(t, "orchestrator", "cue.dropped", {
                        "cue_id": cue_id, "row_idx": cue.row_idx, "reason": "jumped over"})
            row = self.script.rows[idx]
            self.log.append(Entry(t, "CURSOR", row_idx=idx, via=via, score=score,
                                  detail=f"reached idx {idx}: {row.text[:60]!r}"))
            if row.scene_id != self.scene:
                self.change_scene(t, idx, row.scene_id)
        if fire_row_cues:
            for cue_id in self.script.rows[idx].cues:
                if tw.is_pending(cue_id) and self.script.cues[cue_id].trigger != "director":
                    correlation_id = self.new_correlation(cue_id)
                    if match is not None:
                        self.bus.publish(t, "cue_agent", "cue.line_detected", {
                            "cue_id": cue_id,
                            "row_idx": idx,
                            "matched_text": match.matched_text,
                            "match_score": match.score,
                            "threshold": match.threshold,
                            "segment_id": segment_id,
                        }, correlation_id)
                    self.fire(cue_id, t, via, score, correlation_id)

    def change_scene(self, t: float, idx: int, scene_id: str) -> None:
        from_scene, self.scene = self.scene, scene_id
        self.bus.scene_id = scene_id
        drift = self.twin.drift(idx)
        self.log.append(Entry(t, "SCENE", row_idx=idx, detail=f"{scene_id}  drift {drift:+.0f}s"))
        self.bus.publish(t, "orchestrator", "scene.changed", {
            "from_scene": from_scene,
            "to_scene": scene_id,
            "planned_ms": self.bus.session_ms(self.script.scene(scene_id).start_t),
            "actual_ms": self.bus.session_ms(t),
        })

    def fire(self, cue_id: str, t: float, via: str, score: float | None = None,
             correlation_id: str | None = None) -> None:
        cue = self.script.cues[cue_id]
        self.twin.fired[cue_id] = t
        what = f"sound {cue.file}" if cue.kind == "sound" else f"slide {cue.slide}"
        kind = "NOTIFY" if cue.operator == "human" else "FIRE"
        if kind == "NOTIFY":
            what += "  (live, operator does this)"
        self.log.append(Entry(t, kind, cue_id, cue.row_idx, via, score, what))
        self.bus.publish(t, "orchestrator", "cue.fired", {
            "cue_id": cue_id,
            "trigger": "director" if via == "director" else "auto",
            "via": via,
            "kind": cue.kind,
            "operator": cue.operator,
            "file": cue.file,
            "slide": cue.slide,
            "row_idx": cue.row_idx,
            "match_score": score,
        }, correlation_id or self.new_correlation(cue_id))
        for other in self.script.cues.values():
            if other.after_cue == cue_id and self.twin.is_pending(other.id):
                self.push(t + other.seconds, "timer", other.id)

    def new_correlation(self, cue_id: str) -> str:
        return f"{cue_id}-{next(self.correlations):04d}"
