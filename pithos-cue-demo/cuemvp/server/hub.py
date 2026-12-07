from __future__ import annotations

import queue
import threading
import time
from pathlib import Path

from ..gm import Beats, GameMaster, GMConfig, GMDriver, load_beats
from ..log import Entry, format_entry
from ..model import Script
from ..session import Session
from .media import cue_info, index_media
from .player import Player

ROOM_QUIET_S = 1.5
LISTENING = ("connecting", "live", "reconnecting")


class Hub:
    def __init__(self, script: Script, sessions_root: Path | None = None, gm: GameMaster | None = None,
                 gm_config: GMConfig | None = None, beats: Beats | None = None):
        self.script = script
        self.gm, self.gm_config = gm, gm_config or GMConfig()
        self.beats = beats or (load_beats() if gm is not None else None)
        self.driver: GMDriver | None = None
        self.sessions_root = sessions_root
        self.lock = threading.RLock()
        self.subscribers: list[queue.Queue] = []
        self.media = index_media(script)
        self.chat: list[dict] = []
        self.mode = "idle"
        self.generation = 0
        self.player = Player(self)
        self.session: Session | None = None
        self.rig = None
        self.voice_auto = False
        self.spoken: set[int] = set()
        self.last_words_at = float("-inf")
        self.utterance_end_at = float("-inf")
        self.stt = {"state": "off", "detail": "", "lag_ms": None}
        self.tts = {"state": "idle", "detail": "", "tts_ms": None, "cache_hit": None}
        self.reset()

    def attach_voice(self, rig) -> None:
        with self.lock:
            self.rig = rig
            self.voice_auto = True
            self.publish(self.state())

    def reset(self, scene: str = "foyer", speed: float = 1.0, kind: str = "live") -> None:
        with self.lock:
            self.generation += 1
            self.mode = "idle"
            self.spoken = set()
            if self.rig is not None:
                self.rig.stop()
            if self.session is not None:
                self.session.close()
            if self.driver is not None:
                self.driver.close()
            self.session = Session(self.script, scene, speed, self.sessions_root, kind)
            if self.gm is not None:
                self.driver = GMDriver(self.session.orch, self.gm, self.gm_config, self.beats,
                                       self.gm_speak, self.gm_alert)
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
        return {"type": "log", "kind": e.kind, "cue": e.cue_id, "text": format_entry(e, self.session.clock.t0),
                "info": cue_info(self.script, self.media, e.cue_id) if e.cue_id else None}

    def state(self) -> dict:
        tw, s = self.session.twin, self.session
        drift = tw.drift(tw.cursor) if tw.cursor >= 0 else None
        now = s.clock.now()
        return {"type": "state", "cursor": tw.cursor, "drift": None if drift is None else round(drift, 1),
                "clock": s.stamp(now), "fired": sorted(tw.fired), "dropped": sorted(tw.dropped),
                "scene": s.scene, "upcoming": s.upcoming(), "mode": self.mode,
                "paused": s.orch.paused, "stopped": s.orch.stopped, "speaking": s.speaking(),
                "next_cue": s.orch.next_pending(), "voice": self.voice_state()}

    def voice_state(self) -> dict | None:
        if self.rig is None:
            return None
        return {"input": self.rig.input_label, "output": self.rig.output_label, "tts_voice": self.rig.voice_name,
                "listening": self.stt["state"] in LISTENING, "auto": self.voice_auto,
                "stt": dict(self.stt), "tts": dict(self.tts)}

    def publish_entries(self, entries: list[Entry]) -> None:
        for e in entries:
            self.publish(self.entry_message(e))
        if entries:
            self.publish(self.state())

    def tick(self) -> None:
        with self.lock:
            self.publish_entries(self.session.tick())
            if self.driver is not None:
                self.driver.step(self.session.clock.now())
                self.publish_entries(self.session.drain())
            self.maybe_speak()

    def gm_speak(self, t: float, text: str) -> str | None:
        """Speak a game master line through the same path as Pithos's scripted lines."""
        if self.mode != "idle":
            return "a simulated show is playing"
        if self.rig is None:
            self.publish({"type": "pithos_speak", "idx": None, "text": text})
            return None
        if self.rig.busy:
            return "the speaker is busy"
        self.tts.update(state="rendering", detail="game master line", tts_ms=None, cache_hit=None)
        if not self.rig.say(None, text):
            self.tts.update(state="idle", detail="game master line not spoken")
            return "the voice could not speak the line"
        self.publish(self.state())
        return None

    def gm_alert(self, text: str) -> None:
        self.publish({"type": "note", "text": text})

    def maybe_speak(self) -> None:
        s = self.session
        if (self.rig is None or not self.voice_auto or self.mode != "idle" or s.orch.paused or s.orch.stopped
                or self.rig.busy or s.speaking() or not self.room_quiet()):
            return
        upcoming = s.upcoming(1)
        if not upcoming or upcoming[0]["speaker"] != "Pithos" or upcoming[0]["idx"] in self.spoken:
            return
        row = upcoming[0]
        self.spoken.add(row["idx"])
        self.speak_row(row["idx"], row["text"])

    def room_quiet(self) -> bool:
        return self.utterance_end_at > self.last_words_at or time.monotonic() - self.last_words_at > ROOM_QUIET_S

    def utterance_ended(self) -> None:
        with self.lock:
            self.utterance_end_at = time.monotonic()

    def speak_row(self, idx: int, text: str) -> None:
        if self.rig is None:
            self.publish({"type": "pithos_speak", "idx": idx, "text": text})
            return
        self.tts.update(state="rendering", detail=f"row {idx}", tts_ms=None, cache_hit=None)
        if not self.rig.say(idx, text):
            self.tts.update(state="idle", detail=f"row {idx} not spoken: nothing to say or already speaking")
            self.player.pithos_done.set()
        self.publish(self.state())

    def set_voice_auto(self, on: bool) -> None:
        with self.lock:
            self.voice_auto = on
            self.publish(self.state())

    def listen(self, on: bool) -> None:
        if self.rig is None:
            return
        self.rig.listen(on)
        with self.lock:
            self.publish(self.state())

    def heard(self, heard) -> None:
        if heard.final:
            with self.lock:
                self.stt["lag_ms"] = heard.lag_ms
        self.say(heard.text, heard.final, "deepgram", heard.lag_ms, heard.confidence)

    def stt_status(self, state: str, detail: str) -> None:
        with self.lock:
            if self.stt["state"] == "live" and state == "reconnecting":
                self.publish({"type": "note", "text": f"speech to text lost: {detail}"})
            self.stt.update(state=state, detail=detail)
            self.publish(self.state())

    def pithos_started(self, line) -> None:
        with self.lock:
            self.tts.update(state="speaking", detail=f"row {line.row_idx}", tts_ms=line.tts_ms, cache_hit=line.cache_hit)
        self.pithos(True, line.row_idx, line.text, line.tts_ms, line.cache_hit)

    def pithos_ended(self, line, interrupted: bool) -> None:
        with self.lock:
            self.tts.update(state="idle", detail="interrupted" if interrupted else "")
        if interrupted:
            with self.lock:
                self.publish({"type": "heard", "text": line.text, "final": True, "source": "pithos",
                              "clock": self.session.stamp(), "gated": False, "interrupted": True})
                self.publish(self.state())
            self.player.pithos_done.set()
            return
        self.pithos(False, line.row_idx, line.text)

    def voice_error(self, line, reason: str) -> None:
        with self.lock:
            self.tts.update(state="error", detail=f"row {line.row_idx}: {reason}")
            self.publish({"type": "note", "text": f"Pithos could not speak row {line.row_idx}: {reason}"})
            self.publish(self.state())
        self.player.pithos_done.set()

    def say(self, text: str, final: bool = True, source: str = "mic", lag_ms: int | None = None,
            confidence: float | None = None) -> None:
        text = text.strip()
        if not text:
            return
        with self.lock:
            gated = self.session.speaking()
            if not gated:
                self.last_words_at = time.monotonic()
            self.publish({"type": "heard", "text": text, "final": final, "source": source, "lag_ms": lag_ms,
                          "clock": self.session.stamp(), "gated": gated})
            self.publish_entries(self.session.say(text, final, source, lag_ms, confidence))
            if final and self.session.note:
                self.publish({"type": "note", "text": self.session.note})

    def director(self, action: str, cue_id: str | None = None, marker: str | None = None) -> None:
        with self.lock:
            cue = cue_id.strip().upper() if cue_id and cue_id.strip() else None
            if action in ("mute", "stop") and self.rig is not None:
                self.rig.stop()
            self.publish_entries(self.session.director(action, cue, marker))

    def pithos(self, speaking: bool, row_idx: int | None, text: str, tts_ms: int | None = None,
               cache_hit: bool | None = None) -> None:
        with self.lock:
            if not speaking:
                self.publish({"type": "heard", "text": text, "final": True, "source": "pithos",
                              "clock": self.session.stamp(), "gated": False})
            self.publish_entries(self.session.pithos(speaking, row_idx, text, tts_ms, cache_hit))
            self.publish(self.state())
        if not speaking:
            self.player.pithos_done.set()

    def play(self, noise: str, seed: int, speed: float, scene: str, tts: bool) -> None:
        self.reset(scene, speed, "play")
        with self.lock:
            self.mode = "play"
            self.publish(self.state())
        self.player.start(noise, seed, scene, tts, self.generation)
