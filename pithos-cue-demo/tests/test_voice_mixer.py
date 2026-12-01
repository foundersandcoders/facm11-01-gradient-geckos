from __future__ import annotations

import pytest

np = pytest.importorskip("numpy")

from cuemvp.voice.mixer import Mixer, Source, dispatch


def tone(value: float, frames: int) -> np.ndarray:
    return np.full(frames, value, dtype=np.float32)


def kinds(events) -> list[str]:
    return [kind for _, kind in events]


def test_a_closed_source_starts_plays_and_ends() -> None:
    mixer, source = Mixer(), Source()
    source.write(tone(0.5, 150))
    source.close()
    mixer.add(source)

    first, events1 = mixer.render(100)
    second, events2 = mixer.render(100)

    assert kinds(events1) == ["start"]
    assert kinds(events2) == ["end"]
    assert np.allclose(first, 0.5)
    assert np.allclose(second[:50], 0.5) and np.allclose(second[50:], 0.0)
    assert mixer.active == 0


def test_a_streaming_source_waits_for_audio_without_ending() -> None:
    mixer, source = Mixer(), Source()
    mixer.add(source)

    silent, events = mixer.render(100)
    source.write(tone(0.25, 100))
    _, started = mixer.render(100)
    source.close()
    _, ended = mixer.render(100)

    assert events == [] and np.allclose(silent, 0.0)
    assert kinds(started) == ["start"]
    assert kinds(ended) == ["end"]


def test_sources_are_mixed_and_clipped() -> None:
    mixer = Mixer()
    for value in (0.75, 0.75):
        source = Source()
        source.write(tone(value, 10))
        mixer.add(source)

    out, _ = mixer.render(10)

    assert np.allclose(out, 1.0)


def test_stop_all_interrupts_every_source_on_the_next_block() -> None:
    mixer, source = Mixer(), Source()
    source.write(tone(0.5, 10_000))
    mixer.add(source)
    mixer.render(100)

    mixer.stop_all()
    out, events = mixer.render(100)

    assert kinds(events) == ["interrupted"]
    assert np.allclose(out, 0.0)
    assert mixer.active == 0


def test_dispatch_calls_the_source_callbacks() -> None:
    calls = []
    source = Source(on_start=lambda: calls.append("start"), on_end=lambda interrupted: calls.append(interrupted))

    for kind in ("start", "end", "interrupted"):
        dispatch(source, kind)

    assert calls == ["start", False, True]
