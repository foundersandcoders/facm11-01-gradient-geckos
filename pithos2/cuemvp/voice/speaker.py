from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

import httpx
import numpy as np

from ..model import Script
from .mixer import SAMPLE_RATE, Source
from .tts import DEMO_SLOTS, Aura, Cache, is_templated, spoken_text


class Output(Protocol):
    def play(self, source: Source) -> None: ...

    def stop_all(self) -> None: ...


@dataclass
class Line:
    row_idx: int | None
    text: str
    cache_hit: bool
    requested: float = field(default_factory=time.monotonic)
    tts_ms: int | None = None


StartCallback = Callable[[Line], None]
EndCallback = Callable[[Line, bool], None]
ErrorCallback = Callable[[Line, str], None]


class PithosVoice:
    def __init__(self, out: Output, aura: Aura, cache: Cache, on_start: StartCallback, on_end: EndCallback,
                 on_error: ErrorCallback, slots: Mapping[str, Sequence[str]] = DEMO_SLOTS):
        self.out, self.aura, self.cache = out, aura, cache
        self.on_start, self.on_end, self.on_error = on_start, on_end, on_error
        self.slots = slots
        self.current: Line | None = None
        self.lock = threading.Lock()

    @property
    def busy(self) -> bool:
        with self.lock:
            return self.current is not None

    def say(self, row_idx: int | None, row_text: str) -> bool:
        text = spoken_text(row_text, self.slots)
        if not text:
            return False
        cached = None if is_templated(row_text) else self.cache.get(text)
        with self.lock:
            if self.current is not None:
                return False
            line = Line(row_idx, text, cached is not None)
            self.current = line
        source = Source(on_start=lambda: self.started(line), on_end=lambda interrupted: self.ended(line, interrupted))
        if cached is not None:
            source.write(cached)
            source.close()
            self.out.play(source)
        else:
            self.out.play(source)
            threading.Thread(target=self.render, args=(line, source, not is_templated(row_text)),
                             daemon=True, name="aura-render").start()
        return True

    def render(self, line: Line, source: Source, keep: bool) -> None:
        parts: list[np.ndarray] = []
        try:
            for chunk in self.aura.stream(line.text):
                if source.cancelled:
                    return
                source.write(chunk)
                parts.append(chunk)
        except (httpx.HTTPError, OSError) as exc:
            self.on_error(line, f"{type(exc).__name__}: {exc}")
        else:
            if keep and parts:
                self.cache.put(line.text, np.concatenate(parts))
        finally:
            source.close()

    def started(self, line: Line) -> None:
        line.tts_ms = round((time.monotonic() - line.requested) * 1000)
        self.on_start(line)

    def ended(self, line: Line, interrupted: bool) -> None:
        with self.lock:
            if self.current is line:
                self.current = None
        if line.tts_ms is not None:
            self.on_end(line, interrupted)

    def stop(self) -> None:
        self.out.stop_all()


def pithos_rows(script: Script) -> list[tuple[int, str]]:
    return [(row.idx, row.text) for row in script.rows if row.speaker == "Pithos"]


def prepare(script: Script, aura: Aura, cache: Cache, slots: Mapping[str, Sequence[str]] = DEMO_SLOTS,
            report: Callable[[str], None] = print) -> dict[str, int]:
    counts = {"cached": 0, "rendered": 0, "live": 0}
    for idx, row_text in pithos_rows(script):
        if is_templated(row_text):
            counts["live"] += 1
            report(f"  live      row {idx}: rendered at show time")
            continue
        text = spoken_text(row_text, slots)
        if cache.get(text) is not None:
            counts["cached"] += 1
            report(f"  cached    row {idx}")
            continue
        started = time.monotonic()
        samples = aura.render(text)
        cache.put(text, samples)
        counts["rendered"] += 1
        report(f"  rendered  row {idx}: {len(samples) / SAMPLE_RATE:.1f}s of audio in {time.monotonic() - started:.1f}s")
    return counts
