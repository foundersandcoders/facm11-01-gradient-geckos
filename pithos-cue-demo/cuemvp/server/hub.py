from __future__ import annotations

import queue
import threading
from pathlib import Path

from ..events import fmt_t
from ..log import Entry, format_entry
from ..model import Script
from ..session import Session
from .media import cue_info, index_media
from .player import Player


class Hub:
    def __init__(self, script: Script, sessions_root: Path | None = None):
        self.script = script
        self.sessions_root = sessions_root
        self.lock = threading.RLock()
        self.subscribers: list[queue.Queue] = []
        self.media = index_media(script)
        self.chat: list[dict] = []
        self.mode = "idle"
        self.generation = 0
        self.player = Player(self)
        self.session: Session | None = None
        self.reset()

    def reset(self, scene: str = "foyer", speed: float = 1.0, kind: str = "live") -> None:
        with self.lock:
            self.generation += 1
            self.mode = "idle"
            if self.session is not None:
                self.session.close()
            self.session = Session(self.script, scene, speed, self.sessions_root, kind)
            self.chat = []
            self.publish({"type": "reset"})
            self.publish(self.state())

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue()
        with self.lock:
            self.subscribers.append(q)
            q.put(self.state())
            for entry in self.session.orch.log:
                q.put(self.entry_message(entry))
            for message in self.chat:
                q.put(message)
            q.put({"type": "ready"})
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.subscribers:
                self.subscribers.remove(q)

    def publish(self, message: dict) -> None:
        if message["type"] in ("heard", "note") and message.get("final", True):
            self.chat = (self.chat + [message])[-200:]
        for q in list(self.subscribers):
            q.put(message)

    def entry_message(self, e: Entry) -> dict:
        return {"type": "log", "kind": e.kind, "cue": e.cue_id, "text": format_entry(e),
                "info": cue_info(self.script, self.media, e.cue_id) if e.cue_id else None}

    def state(self) -> dict:
        tw, s = self.session.twin, self.session
        drift = tw.drift(tw.cursor) if tw.cursor >= 0 else None
        now = s.clock.now()
        return {"type": "state", "cursor": tw.cursor, "drift": None if drift is None else round(drift, 1),
                "clock": fmt_t(now), "fired": sorted(tw.fired), "dropped": sorted(tw.dropped),
                "scene": s.scene, "upcoming": s.upcoming(), "mode": self.mode,
                "paused": s.orch.paused, "stopped": s.orch.stopped, "speaking": s.speaking(),
                "next_cue": s.orch.next_pending()}

    def publish_entries(self, entries: list[Entry]) -> None:
        for e in entries:
            self.publish(self.entry_message(e))
        if entries:
            self.publish(self.state())

    def tick(self) -> None:
        with self.lock:
            self.publish_entries(self.session.tick())

    def say(self, text: str, final: bool = True, source: str = "mic") -> None:
        text = text.strip()
        if not text:
            return
        with self.lock:
            self.publish({"type": "heard", "text": text, "final": final, "source": source,
                          "clock": fmt_t(self.session.clock.now()), "gated": self.session.speaking()})
            self.publish_entries(self.session.say(text, final))
            if final and self.session.note:
                self.publish({"type": "note", "text": self.session.note})

    def director(self, action: str, cue_id: str | None = None, marker: str | None = None) -> None:
        with self.lock:
            cue = cue_id.strip().upper() if cue_id and cue_id.strip() else None
            self.publish_entries(self.session.director(action, cue, marker))

    def pithos(self, speaking: bool, row_idx: int | None, text: str) -> None:
        with self.lock:
            if not speaking:
                self.publish({"type": "heard", "text": text, "final": True, "source": "pithos",
                              "clock": fmt_t(self.session.clock.now()), "gated": False})
            self.publish_entries(self.session.pithos(speaking, row_idx, text))
            self.publish(self.state())
        if not speaking:
            self.player.pithos_done.set()

    def play(self, noise: str, seed: int, speed: float, scene: str, tts: bool) -> None:
        self.reset(scene, speed, "play")
        with self.lock:
            self.mode = "play"
            self.publish(self.state())
        self.player.start(noise, seed, scene, tts, self.generation)
