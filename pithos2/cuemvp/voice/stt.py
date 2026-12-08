from __future__ import annotations

import asyncio
import bisect
import contextlib
import json
import threading
import time
import wave
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

import numpy as np
import websockets

from .tts import to_pcm

LISTEN_URL = "wss://api.deepgram.com/v1/listen"
BLOCK_S = 0.04
BUFFER_S = 20.0
BACKOFF_S = (0.5, 1.0, 2.0, 4.0)
CLOSE_WAIT_S = 5.0
UTTERANCE_END_MS = 1000
END_OF_INPUT = None

Push = Callable[[bytes | None, float], None]


class AudioInputError(RuntimeError):
    pass


@dataclass(frozen=True)
class Heard:
    text: str
    final: bool
    lag_ms: int | None
    confidence: float | None


class AudioInput(Protocol):
    name: str
    sample_rate: int

    def start(self, push: Push) -> None: ...

    def stop(self) -> None: ...


class Timeline:
    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self.ends: list[float] = []
        self.captured: list[float] = []
        self.sent_s = 0.0

    def sent(self, data: bytes, captured: float) -> None:
        self.sent_s += len(data) / 2 / self.sample_rate
        self.ends.append(self.sent_s)
        self.captured.append(captured)

    def captured_at(self, audio_s: float) -> float | None:
        if not self.captured:
            return None
        index = bisect.bisect_left(self.ends, audio_s - 1e-6)
        return self.captured[min(index, len(self.captured) - 1)]


def parse_result(message: dict, timeline: Timeline, now: float) -> Heard | None:
    if message.get("type") != "Results":
        return None
    alternative = message["channel"]["alternatives"][0]
    text = alternative.get("transcript", "").strip()
    if not text:
        return None
    end = float(message.get("start", 0)) + float(message.get("duration", 0))
    captured = timeline.captured_at(end)
    lag = None if captured is None else max(0, round((now - captured) * 1000))
    return Heard(text, bool(message.get("is_final")), lag, alternative.get("confidence"))


def listen_url(sample_rate: int, keyterms: Sequence[str] = (), endpointing_ms: int = 300) -> str:
    params = [("model", "nova-3"), ("language", "en"), ("encoding", "linear16"),
              ("sample_rate", sample_rate), ("channels", 1), ("interim_results", "true"),
              ("endpointing", endpointing_ms), ("utterance_end_ms", UTTERANCE_END_MS), ("smart_format", "true")]
    params += [("keyterm", term) for term in keyterms]
    return f"{LISTEN_URL}?{urlencode(params)}"


def to_mono_pcm(block: np.ndarray) -> bytes:
    return to_pcm(block.mean(axis=1) if block.ndim == 2 else block)


class MicInput:
    def __init__(self, device: int | None):
        import sounddevice as sd

        self.sd = sd
        info = sd.query_devices(device, "input")
        self.device = device
        self.name = info["name"]
        self.channels = int(info["max_input_channels"])
        self.sample_rate = int(info["default_samplerate"])
        self.stream = None

    def start(self, push: Push) -> None:
        def callback(indata, frames, time_info, status) -> None:
            push(to_mono_pcm(indata), time.monotonic())

        try:
            self.stream = self.sd.InputStream(device=self.device, samplerate=self.sample_rate, channels=self.channels,
                                              dtype="float32", blocksize=int(self.sample_rate * BLOCK_S),
                                              callback=callback)
            self.stream.start()
        except self.sd.PortAudioError as exc:
            raise AudioInputError(f"{self.name}: {exc}") from exc

    def stop(self) -> None:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None


class FileInput:
    def __init__(self, path: Path, lead_in_s: float = 1.0):
        self.path = path
        self.name = path.name
        self.lead_in_s = lead_in_s
        with wave.open(str(path), "rb") as wav:
            if wav.getsampwidth() != 2:
                raise ValueError(f"{path} must be 16-bit PCM")
            self.sample_rate = wav.getframerate()
            channels = wav.getnchannels()
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        self.samples = samples.reshape(-1, channels).mean(axis=1).astype("<i2")
        self.stopping = threading.Event()

    def start(self, push: Push) -> None:
        self.stopping.clear()
        threading.Thread(target=self.run, args=(push,), daemon=True, name="file-input").start()

    def run(self, push: Push) -> None:
        block = int(self.sample_rate * BLOCK_S)
        lead_in = np.zeros(int(self.sample_rate * self.lead_in_s), dtype="<i2")
        audio = np.concatenate([lead_in, self.samples, lead_in])
        started = time.monotonic()
        for index, offset in enumerate(range(0, len(audio), block)):
            due = started + (index + 1) * BLOCK_S
            if self.stopping.wait(max(0.0, due - time.monotonic())):
                return
            push(audio[offset:offset + block].tobytes(), time.monotonic())
        push(END_OF_INPUT, time.monotonic())

    def stop(self) -> None:
        self.stopping.set()


Connect = Callable[..., object]


class DeepgramListener:
    def __init__(self, key: str, source: AudioInput, on_heard: Callable[[Heard], None],
                 on_status: Callable[[str, str], None], on_utterance_end: Callable[[], None] = lambda: None,
                 keyterms: Sequence[str] = (), connect: Connect = websockets.connect,
                 backoff_s: Sequence[float] = BACKOFF_S):
        self.key, self.source = key, source
        self.on_heard, self.on_status, self.on_utterance_end = on_heard, on_status, on_utterance_end
        self.keyterms = list(keyterms)
        self.connect = connect
        self.backoff_s = backoff_s
        self.max_blocks = int(BUFFER_S / BLOCK_S)
        self.thread: threading.Thread | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.stopping: asyncio.Event | None = None
        self.dropped_blocks = 0
        self.connections = 0
        self.input_finished = False

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        ready = threading.Event()
        self.thread = threading.Thread(target=lambda: asyncio.run(self.main(ready)), daemon=True, name="deepgram")
        self.thread.start()
        ready.wait(5)

    def stop(self, wait_s: float = CLOSE_WAIT_S) -> None:
        if self.running and self.loop is not None and self.stopping is not None:
            self.loop.call_soon_threadsafe(self.stopping.set)
            self.thread.join(wait_s)

    def push_threadsafe(self, data: bytes | None, captured: float) -> None:
        if self.loop is not None and not self.loop.is_closed():
            with contextlib.suppress(RuntimeError):
                self.loop.call_soon_threadsafe(self.enqueue, data, captured)

    def enqueue(self, data: bytes | None, captured: float) -> None:
        if self.blocks.qsize() >= self.max_blocks:
            self.blocks.get_nowait()
            self.dropped_blocks += 1
        self.blocks.put_nowait((data, captured))

    async def main(self, ready: threading.Event) -> None:
        self.loop = asyncio.get_running_loop()
        self.stopping = asyncio.Event()
        self.input_finished = False
        self.blocks: asyncio.Queue[tuple[bytes | None, float]] = asyncio.Queue()
        ready.set()
        try:
            self.source.start(self.push_threadsafe)
        except AudioInputError as exc:
            self.on_status("error", f"audio input failed: {exc}")
            return
        try:
            await self.connect_loop()
        finally:
            self.source.stop()
            self.on_status("off", "input finished" if self.input_finished else "")

    async def connect_loop(self) -> None:
        url = listen_url(self.source.sample_rate, self.keyterms)
        headers = {"Authorization": f"Token {self.key}"}
        failures = 0
        while not self.stopping.is_set():
            self.on_status("connecting", "")
            detail = "connection closed"
            try:
                async with self.connect(url, additional_headers=headers, open_timeout=5) as socket:
                    failures = 0
                    self.connections += 1
                    self.on_status("live", "")
                    if await self.session(socket):
                        return
            # asyncio.TimeoutError is TimeoutError from Python 3.11; on 3.10 it must be named too.
            except (OSError, TimeoutError, asyncio.TimeoutError, websockets.WebSocketException) as exc:
                detail = f"{type(exc).__name__}: {exc}"
            if self.stopping.is_set():
                return
            delay = self.backoff_s[min(failures, len(self.backoff_s) - 1)]
            failures += 1
            self.on_status("reconnecting", f"{detail}; retry in {delay:g}s, audio is buffered")
            with contextlib.suppress(TimeoutError, asyncio.TimeoutError):
                await asyncio.wait_for(self.stopping.wait(), delay)

    async def session(self, socket) -> bool:
        timeline = Timeline(self.source.sample_rate)
        sender = asyncio.create_task(self.send(socket, timeline))
        receiver = asyncio.create_task(self.receive(socket, timeline))
        stopper = asyncio.create_task(self.stopping.wait())
        done, _ = await asyncio.wait({sender, receiver, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finished = stopper in done or (sender in done and not sender.cancelled() and sender.exception() is None)
        if stopper in done and sender not in done:
            sender.cancel()
            with contextlib.suppress(Exception):
                await socket.send(json.dumps({"type": "CloseStream"}))
        if finished:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(receiver, CLOSE_WAIT_S)
        for task in (sender, receiver, stopper):
            task.cancel()
        await asyncio.gather(sender, receiver, stopper, return_exceptions=True)
        return finished

    async def send(self, socket, timeline: Timeline) -> None:
        while True:
            data, captured = await self.blocks.get()
            if data is END_OF_INPUT:
                self.input_finished = True
                await socket.send(json.dumps({"type": "CloseStream"}))
                return
            try:
                await socket.send(data)
            except Exception:
                self.requeue(data, captured)
                raise
            timeline.sent(data, captured)

    def requeue(self, data: bytes, captured: float) -> None:
        pending = [(data, captured)]
        while not self.blocks.empty():
            pending.append(self.blocks.get_nowait())
        for item in pending[-self.max_blocks:]:
            self.blocks.put_nowait(item)

    async def receive(self, socket, timeline: Timeline) -> None:
        with contextlib.suppress(websockets.ConnectionClosed):
            async for raw in socket:
                if isinstance(raw, bytes):
                    continue
                message = json.loads(raw)
                if message.get("type") == "UtteranceEnd":
                    self.on_utterance_end()
                    continue
                heard = parse_result(message, timeline, time.monotonic())
                if heard is not None:
                    self.on_heard(heard)
