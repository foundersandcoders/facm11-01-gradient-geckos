from __future__ import annotations

import threading
import time

from ..events import DirectorEvent
from ..sim import simulate

PITHOS_TIMEOUT_S = 45


class Player:
    def __init__(self, hub):
        self.hub = hub
        self.pithos_done = threading.Event()

    def start(self, noise: str, seed: int, scene: str, tts: bool, generation: int) -> None:
        script = self.hub.script
        lo = script.first_row(scene)
        sim = simulate(script, noise=noise, seed=seed, rows=range(lo, len(script.rows)),
                       skip_speakers=frozenset({"Pithos"}) if tts else frozenset())
        items = [(e.t, "event", e) for e in sim.events] + [(t, "pithos", idx) for t, idx in sim.skipped]
        items.sort(key=lambda item: item[0])
        threading.Thread(target=self.run, args=(items, generation), daemon=True).start()

    def run(self, items: list, generation: int) -> None:
        hub = self.hub
        speed = hub.session.speed
        offset = 0.0
        for t, kind, payload in items:
            while hub.generation == generation and hub.session.clock.now() < t + offset:
                time.sleep(0.02)
            if hub.generation != generation:
                return
            if kind == "event":
                if isinstance(payload, DirectorEvent):
                    hub.director(payload.action, payload.cue_id, payload.marker)
                else:
                    hub.say(payload.text, payload.final, "sim")
            else:
                offset += self.wait_for_pithos(payload, generation) * speed
        if hub.generation == generation:
            with hub.lock:
                hub.mode = "idle"
                hub.publish(hub.state())

    def wait_for_pithos(self, idx: int, generation: int) -> float:
        hub = self.hub
        row = hub.script.rows[idx]
        self.pithos_done.clear()
        with hub.lock:
            hub.publish({"type": "pithos_speak", "idx": idx, "text": row.text})
        started = time.monotonic()
        while (hub.generation == generation and not self.pithos_done.wait(0.1)
               and time.monotonic() - started < PITHOS_TIMEOUT_S):
            pass
        return time.monotonic() - started
