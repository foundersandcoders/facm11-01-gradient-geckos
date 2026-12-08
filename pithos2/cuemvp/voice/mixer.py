from __future__ import annotations

import queue
import threading
import traceback
from collections import deque
from collections.abc import Callable

import numpy as np

SAMPLE_RATE = 48000
BLOCK_FRAMES = 480


class Source:
    def __init__(self, on_start: Callable[[], None] | None = None,
                 on_end: Callable[[bool], None] | None = None):
        self.on_start, self.on_end = on_start, on_end
        self.chunks: deque[np.ndarray] = deque()
        self.offset = 0
        self.closed = False
        self.started = False
        self.cancelled = False
        self.lock = threading.Lock()

    def write(self, samples: np.ndarray) -> None:
        with self.lock:
            if not self.cancelled and len(samples):
                self.chunks.append(np.asarray(samples, dtype=np.float32))

    def close(self) -> None:
        with self.lock:
            self.closed = True

    def cancel(self) -> None:
        with self.lock:
            self.cancelled = True
            self.chunks.clear()

    @property
    def exhausted(self) -> bool:
        with self.lock:
            return self.closed and not self.chunks

    def read(self, frames: int) -> np.ndarray:
        parts = []
        with self.lock:
            while frames > 0 and self.chunks:
                chunk = self.chunks[0]
                taken = chunk[self.offset:self.offset + frames]
                parts.append(taken)
                frames -= len(taken)
                self.offset += len(taken)
                if self.offset >= len(chunk):
                    self.chunks.popleft()
                    self.offset = 0
        return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


class Mixer:
    def __init__(self) -> None:
        self.sources: list[Source] = []
        self.lock = threading.Lock()

    def add(self, source: Source) -> None:
        with self.lock:
            self.sources.append(source)

    def stop_all(self) -> None:
        with self.lock:
            for source in self.sources:
                source.cancel()

    @property
    def active(self) -> int:
        with self.lock:
            return len(self.sources)

    def render(self, frames: int) -> tuple[np.ndarray, list[tuple[Source, str]]]:
        out = np.zeros(frames, dtype=np.float32)
        events: list[tuple[Source, str]] = []
        with self.lock:
            kept = []
            for source in self.sources:
                if source.cancelled:
                    events.append((source, "interrupted"))
                    continue
                data = source.read(frames)
                if len(data):
                    out[:len(data)] += data
                    if not source.started:
                        source.started = True
                        events.append((source, "start"))
                if source.exhausted:
                    events.append((source, "end"))
                else:
                    kept.append(source)
            self.sources = kept
        np.clip(out, -1.0, 1.0, out=out)
        return out, events


def dispatch(source: Source, kind: str) -> None:
    try:
        if kind == "start" and source.on_start:
            source.on_start()
        elif kind in ("end", "interrupted") and source.on_end:
            source.on_end(kind == "interrupted")
    except Exception:  # noqa: BLE001
        traceback.print_exc()


class AudioOut:
    def __init__(self, device: int | None, samplerate: int = SAMPLE_RATE, blocksize: int = BLOCK_FRAMES):
        import sounddevice as sd

        self.mixer = Mixer()
        self.events: queue.Queue[tuple[Source, str]] = queue.Queue()
        info = sd.query_devices(device, "output")
        self.name = info["name"]
        self.channels = min(2, int(info["max_output_channels"]))
        self.stream = sd.OutputStream(device=device, samplerate=samplerate, channels=self.channels,
                                      dtype="float32", blocksize=blocksize, latency="low",
                                      callback=self.callback)
        threading.Thread(target=self.dispatcher, daemon=True, name="audio-events").start()
        self.stream.start()

    @property
    def latency_ms(self) -> int:
        return round(self.stream.latency * 1000)

    def callback(self, outdata, frames, time_info, status) -> None:
        mono, events = self.mixer.render(frames)
        outdata[:] = mono[:, None]
        for event in events:
            self.events.put(event)

    def dispatcher(self) -> None:
        while True:
            dispatch(*self.events.get())

    def play(self, source: Source) -> None:
        self.mixer.add(source)

    def stop_all(self) -> None:
        self.mixer.stop_all()

    def close(self) -> None:
        self.stream.stop()
        self.stream.close()
