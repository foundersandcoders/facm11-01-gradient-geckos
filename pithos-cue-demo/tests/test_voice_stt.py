from __future__ import annotations

import asyncio
import json
import threading
import wave
from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlparse

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("websockets")

from cuemvp.voice.stt import (
    END_OF_INPUT,
    DeepgramListener,
    FileInput,
    Heard,
    Timeline,
    listen_url,
    parse_result,
    to_mono_pcm,
)

RATE = 16000
BLOCK = b"\x01\x00" * 640


def results(text: str, final: bool, start: float, duration: float) -> str:
    return json.dumps({"type": "Results", "is_final": final, "start": start, "duration": duration,
                       "channel": {"alternatives": [{"transcript": text, "confidence": 0.9}]}})


def test_lag_is_measured_from_when_the_audio_was_captured() -> None:
    timeline = Timeline(RATE)
    for index in range(5):
        timeline.sent(BLOCK, captured=100.0 + index * 0.04)

    heard = parse_result(json.loads(results("Time is up.", True, 0.0, 0.12)), timeline, now=100.30)

    assert heard == Heard("Time is up.", True, 220, 0.9)


def test_empty_and_non_result_messages_are_ignored() -> None:
    timeline = Timeline(RATE)

    assert parse_result(json.loads(results("", True, 0, 1)), timeline, 0) is None
    assert parse_result({"type": "Metadata"}, timeline, 0) is None


def test_the_url_asks_for_nova_3_interim_results_utterance_ends_and_keyterms() -> None:
    query = parse_qs(urlparse(listen_url(48000, ["Pithos", "FaustWorks"])).query)

    assert query["model"] == ["nova-3"]
    assert query["sample_rate"] == ["48000"]
    assert query["interim_results"] == ["true"]
    assert query["utterance_end_ms"] == ["1000"]
    assert query["keyterm"] == ["Pithos", "FaustWorks"]


def test_a_multichannel_block_is_mixed_to_mono_16_bit() -> None:
    block = np.array([[0.5, -0.5], [0.25, 0.25]], dtype=np.float32)

    assert np.frombuffer(to_mono_pcm(block), dtype="<i2").tolist() == [0, 8192]


class ScriptedSource:
    name = "scripted"
    sample_rate = RATE

    def __init__(self, blocks: int):
        self.blocks = blocks
        self.stopped = False

    def start(self, push) -> None:
        for index in range(self.blocks):
            push(BLOCK, float(index))
        push(END_OF_INPUT, float(self.blocks))

    def stop(self) -> None:
        self.stopped = True


class FakeSocket:
    def __init__(self, server: FakeDeepgram):
        self.server = server
        self.sent: list[bytes | str] = []
        self.inbox: asyncio.Queue[str | None] = asyncio.Queue()

    async def send(self, data) -> None:
        self.sent.append(data)
        await self.server.behaviour(self, data)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        message = await self.inbox.get()
        if message is None:
            raise StopAsyncIteration
        return message


class FakeDeepgram:
    def __init__(self, drop_first_after: int | None = None, refuse_first: bool = False):
        self.drop_first_after = drop_first_after
        self.refuse_first = refuse_first
        self.sockets: list[FakeSocket] = []
        self.urls: list[str] = []
        self.headers: list[dict] = []
        self.attempts = 0

    @asynccontextmanager
    async def connect(self, url, additional_headers, open_timeout):
        self.attempts += 1
        if self.refuse_first and self.attempts == 1:
            raise OSError("network unreachable")
        self.urls.append(url)
        self.headers.append(additional_headers)
        socket = FakeSocket(self)
        self.sockets.append(socket)
        yield socket

    async def behaviour(self, socket: FakeSocket, data) -> None:
        audio = [d for d in socket.sent if isinstance(d, bytes)]
        first = socket is self.sockets[0]
        if first and self.drop_first_after is not None and len(audio) >= self.drop_first_after:
            socket.inbox.put_nowait(None)
            await asyncio.sleep(0.05)
            return
        if isinstance(data, str) and json.loads(data) == {"type": "CloseStream"}:
            socket.inbox.put_nowait(results("Time is up.", True, 0.0, len(audio) * 0.04))
            socket.inbox.put_nowait(json.dumps({"type": "UtteranceEnd", "last_word_end": 0.5}))
            socket.inbox.put_nowait(None)

    def audio_blocks(self) -> int:
        return sum(isinstance(d, bytes) for s in self.sockets for d in s.sent)


class Recorder:
    def __init__(self):
        self.heard: list[Heard] = []
        self.statuses: list[str] = []
        self.utterance_ends = 0
        self.off = threading.Event()

    def on_heard(self, heard: Heard) -> None:
        self.heard.append(heard)

    def on_status(self, state: str, detail: str) -> None:
        self.statuses.append(state)
        if state == "off":
            self.off.set()

    def on_utterance_end(self) -> None:
        self.utterance_ends += 1


def run_listener(server: FakeDeepgram, blocks: int = 5) -> tuple[DeepgramListener, Recorder, ScriptedSource]:
    recorder, source = Recorder(), ScriptedSource(blocks)
    listener = DeepgramListener("test-key", source, recorder.on_heard, recorder.on_status, recorder.on_utterance_end,
                                ["Pithos"], connect=server.connect, backoff_s=(0.01,))
    listener.start()
    assert recorder.off.wait(5), recorder.statuses
    listener.thread.join(2)
    return listener, recorder, source


def test_the_listener_streams_audio_and_reports_results() -> None:
    server = FakeDeepgram()

    _, recorder, source = run_listener(server)

    assert [h.text for h in recorder.heard] == ["Time is up."]
    assert recorder.utterance_ends == 1
    assert recorder.statuses == ["connecting", "live", "off"]
    assert server.audio_blocks() == 5
    assert server.headers[0] == {"Authorization": "Token test-key"}
    assert "keyterm=Pithos" in server.urls[0]
    assert source.stopped


def test_a_dropped_connection_reconnects_and_sends_the_buffered_audio() -> None:
    server = FakeDeepgram(drop_first_after=2)

    listener, recorder, _ = run_listener(server, blocks=8)

    assert len(server.sockets) == 2
    assert server.audio_blocks() == 8
    assert recorder.statuses == ["connecting", "live", "reconnecting", "connecting", "live", "off"]
    assert [h.text for h in recorder.heard] == ["Time is up."]
    assert listener.connections == 2


def test_a_refused_connection_is_retried() -> None:
    server = FakeDeepgram(refuse_first=True)

    _, recorder, _ = run_listener(server)

    assert server.attempts == 2
    assert recorder.statuses[:3] == ["connecting", "reconnecting", "connecting"]
    assert [h.text for h in recorder.heard] == ["Time is up."]


def test_the_buffer_drops_the_oldest_audio_when_it_is_full() -> None:
    listener = DeepgramListener("k", ScriptedSource(0), lambda h: None, lambda s, d: None)
    listener.max_blocks = 3

    async def fill() -> list[float]:
        listener.blocks = asyncio.Queue()
        for index in range(5):
            listener.enqueue(BLOCK, float(index))
        return [listener.blocks.get_nowait()[1] for _ in range(listener.blocks.qsize())]

    assert asyncio.run(fill()) == [2.0, 3.0, 4.0]
    assert listener.dropped_blocks == 2


def test_a_wav_file_is_read_as_mono(tmp_path) -> None:
    path = tmp_path / "line.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(np.array([[100, 300], [-200, -400]], dtype="<i2").tobytes())

    source = FileInput(path)

    assert source.sample_rate == RATE
    assert source.samples.tolist() == [200, -300]
