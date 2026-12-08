from __future__ import annotations

import threading

import pytest

np = pytest.importorskip("numpy")

from helpers import SCRIPT

from cuemvp.voice.mixer import Mixer, Source, dispatch
from cuemvp.voice.speaker import PithosVoice, prepare
from cuemvp.voice.tts import Cache, spoken_text

FIXED_ROW = 249
TEMPLATED_ROW = 185


class FakeAura:
    def __init__(self, fail: bool = False):
        self.texts: list[str] = []
        self.fail = fail
        self.release = threading.Event()
        self.release.set()

    def stream(self, text: str):
        self.texts.append(text)
        if self.fail:
            raise ConnectionError("Deepgram is down")
        yield np.full(100, 0.1, dtype=np.float32)
        self.release.wait(2)
        yield np.full(100, 0.2, dtype=np.float32)

    def render(self, text: str) -> np.ndarray:
        return np.concatenate(list(self.stream(text)))


class FakeOut:
    def __init__(self):
        self.mixer = Mixer()

    def play(self, source: Source) -> None:
        self.mixer.add(source)

    def stop_all(self) -> None:
        self.mixer.stop_all()

    def pump(self, blocks: int = 1, frames: int = 100) -> None:
        for _ in range(blocks):
            for event in self.mixer.render(frames)[1]:
                dispatch(*event)


class Calls:
    def __init__(self):
        self.started, self.ended, self.errors = [], [], []
        self.error_seen = threading.Event()

    def start(self, line):
        self.started.append(line)

    def end(self, line, interrupted):
        self.ended.append((line.row_idx, interrupted))

    def error(self, line, reason):
        self.errors.append((line.row_idx, reason))
        self.error_seen.set()


def make_voice(tmp_path, aura=None):
    out, calls, aura = FakeOut(), Calls(), aura or FakeAura()
    voice = PithosVoice(out, aura, Cache(tmp_path), calls.start, calls.end, calls.error)
    return voice, out, calls, aura


def wait_for_render() -> None:
    for thread in threading.enumerate():
        if thread.name == "aura-render":
            thread.join(2)


def test_a_cached_line_plays_without_calling_aura(tmp_path) -> None:
    voice, out, calls, aura = make_voice(tmp_path)
    text = spoken_text(SCRIPT.rows[FIXED_ROW].text)
    voice.cache.put(text, np.full(150, 0.3, dtype=np.float32))

    assert voice.say(FIXED_ROW, SCRIPT.rows[FIXED_ROW].text)
    out.pump(2)

    assert aura.texts == []
    [line] = calls.started
    assert (line.row_idx, line.text, line.cache_hit) == (FIXED_ROW, text, True)
    assert line.tts_ms is not None
    assert calls.ended == [(FIXED_ROW, False)]
    assert not voice.busy


def test_a_fixed_line_missing_from_the_cache_streams_and_is_then_cached(tmp_path) -> None:
    voice, out, calls, aura = make_voice(tmp_path)

    voice.say(FIXED_ROW, SCRIPT.rows[FIXED_ROW].text)
    wait_for_render()
    out.pump(3)

    assert aura.texts == ["Objections logged. Effect on the contract: none."]
    assert calls.started[0].cache_hit is False
    assert calls.ended == [(FIXED_ROW, False)]
    assert voice.cache.get(aura.texts[0]) is not None


def test_a_templated_line_is_always_rendered_live_and_never_cached(tmp_path) -> None:
    voice, out, _, aura = make_voice(tmp_path)

    voice.say(TEMPLATED_ROW, SCRIPT.rows[TEMPLATED_ROW].text)
    wait_for_render()
    out.pump(3)

    assert aura.texts[0].startswith("Logged. Twelve follow the score.")
    assert voice.cache.get(aura.texts[0]) is None


def test_playback_starts_before_the_render_finishes(tmp_path) -> None:
    aura = FakeAura()
    aura.release.clear()
    voice, out, calls, _ = make_voice(tmp_path, aura)

    voice.say(TEMPLATED_ROW, SCRIPT.rows[TEMPLATED_ROW].text)
    for _ in range(50):
        out.pump()
        if calls.started:
            break
        threading.Event().wait(0.01)

    assert calls.started and not calls.ended
    aura.release.set()
    wait_for_render()
    out.pump(3)
    assert calls.ended == [(TEMPLATED_ROW, False)]


def test_a_second_line_is_refused_while_pithos_speaks(tmp_path) -> None:
    voice, out, _, _ = make_voice(tmp_path)
    voice.cache.put(spoken_text(SCRIPT.rows[FIXED_ROW].text), np.full(1000, 0.3, dtype=np.float32))

    assert voice.say(FIXED_ROW, SCRIPT.rows[FIXED_ROW].text)
    out.pump()

    assert voice.busy
    assert not voice.say(258, SCRIPT.rows[258].text)


def test_stop_interrupts_the_line(tmp_path) -> None:
    voice, out, calls, _ = make_voice(tmp_path)
    voice.cache.put(spoken_text(SCRIPT.rows[FIXED_ROW].text), np.full(1000, 0.3, dtype=np.float32))
    voice.say(FIXED_ROW, SCRIPT.rows[FIXED_ROW].text)
    out.pump()

    voice.stop()
    out.pump()

    assert calls.ended == [(FIXED_ROW, True)]
    assert not voice.busy


def test_an_aura_failure_is_reported_and_frees_the_voice(tmp_path) -> None:
    voice, out, calls, _ = make_voice(tmp_path, FakeAura(fail=True))

    voice.say(FIXED_ROW, SCRIPT.rows[FIXED_ROW].text)
    assert calls.error_seen.wait(2)
    wait_for_render()
    out.pump()

    assert calls.errors == [(FIXED_ROW, "ConnectionError: Deepgram is down")]
    assert calls.started == [] and calls.ended == []
    assert not voice.busy


def test_prepare_renders_fixed_lines_once_and_skips_templated_ones(tmp_path) -> None:
    aura, cache = FakeAura(), Cache(tmp_path)

    first = prepare(SCRIPT, aura, cache, report=lambda _: None)
    second = prepare(SCRIPT, aura, cache, report=lambda _: None)

    assert first == {"cached": 0, "rendered": 18, "live": 5}
    assert second == {"cached": 18, "rendered": 0, "live": 5}
    assert len(aura.texts) == 18
