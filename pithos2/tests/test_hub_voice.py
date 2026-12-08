from __future__ import annotations

import pytest
from helpers import SCRIPT

from cuemvp.server import hub as hub_module
from cuemvp.server.hub import ROOM_QUIET_S, Hub

ONE_MORE_MINUTE = "One more minute, Annja. The customers are waiting, and so is the signing of the contract."
OBJECTIONS_ROW = 249


class FakeLine:
    def __init__(self, row_idx: int, text: str, tts_ms: int = 5, cache_hit: bool = True):
        self.row_idx, self.text, self.tts_ms, self.cache_hit = row_idx, text, tts_ms, cache_hit


class FakeRig:
    input_label = "fake mic"
    output_label = "fake speaker (20 ms)"
    voice_name = "aura-2-thalia-en"

    def __init__(self):
        self.said: list[int] = []
        self.busy = False
        self.stops = 0
        self.listen_calls: list[bool] = []

    def say(self, row_idx: int, text: str) -> bool:
        self.said.append(row_idx)
        self.busy = True
        return True

    def stop(self) -> None:
        self.stops += 1

    def listen(self, on: bool) -> None:
        self.listen_calls.append(on)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(hub_module.time, "monotonic", fake)
    return fake


def voice_hub() -> tuple[Hub, FakeRig, list]:
    hub, rig = Hub(SCRIPT), FakeRig()
    hub.reset("tagging_in")
    hub.attach_voice(rig)
    records: list = []
    hub.session.orch.bus.subscribe(records.append)
    return hub, rig, records


def reach_time_is_up(hub: Hub) -> None:
    hub.say(ONE_MORE_MINUTE, source="deepgram")
    hub.say("Time is up.", source="deepgram")


def test_pithos_waits_until_the_speaker_has_finished(clock: Clock) -> None:
    hub, rig, _ = voice_hub()
    reach_time_is_up(hub)

    hub.tick()
    assert rig.said == []

    clock.now += 0.3
    hub.utterance_ended()
    hub.tick()
    assert rig.said == [OBJECTIONS_ROW]


def test_pithos_also_speaks_after_a_quiet_spell_without_an_utterance_end(clock: Clock) -> None:
    hub, rig, _ = voice_hub()
    reach_time_is_up(hub)

    clock.now += ROOM_QUIET_S + 0.1
    hub.tick()

    assert rig.said == [OBJECTIONS_ROW]


def test_voice_mode_starts_with_pithos_speaking_its_own_lines(clock: Clock) -> None:
    hub, _, _ = voice_hub()

    assert hub.voice_state()["auto"] is True


def test_each_line_is_spoken_once_and_only_when_auto_is_on(clock: Clock) -> None:
    hub, rig, _ = voice_hub()
    hub.set_voice_auto(False)
    reach_time_is_up(hub)
    clock.now += 5

    hub.tick()
    assert rig.said == []

    hub.set_voice_auto(True)
    hub.tick()
    rig.busy = False
    hub.tick()
    assert rig.said == [OBJECTIONS_ROW]


def test_real_playback_drives_the_gate_cursor_and_telemetry(clock: Clock) -> None:
    hub, _, records = voice_hub()
    line = FakeLine(OBJECTIONS_ROW, "Objections logged. Effect on the contract: none.", tts_ms=7)

    hub.pithos_started(line)
    assert hub.session.speaking()
    hub.say("Time is up.", source="deepgram")
    hub.pithos_ended(line, interrupted=False)

    assert hub.session.twin.cursor == OBJECTIONS_ROW
    [utterance] = [r for r in records if r.event_type == "pithos.utterance"]
    assert utterance.payload["tts_ms"] == 7
    assert utterance.payload["cache_hit"] is True
    segment = next(r for r in records if r.event_type == "asr.segment")
    assert segment.payload["during_pithos"] is True
    assert segment.payload["source"] == "deepgram"


def test_mute_and_end_show_stop_the_voice(clock: Clock) -> None:
    hub, rig, _ = voice_hub()

    hub.director("mute")
    hub.director("stop")

    assert rig.stops == 2


def test_an_interrupted_line_does_not_move_the_cursor(clock: Clock) -> None:
    hub, _, _ = voice_hub()
    cursor = hub.session.twin.cursor
    line = FakeLine(OBJECTIONS_ROW, "Objections logged.")

    hub.pithos_started(line)
    hub.director("mute")
    hub.pithos_ended(line, interrupted=True)

    assert hub.session.twin.cursor == cursor
    assert hub.tts["detail"] == "interrupted"


def test_a_voice_error_is_shown_to_the_director(clock: Clock) -> None:
    hub, _, _ = voice_hub()
    messages = hub.subscribe()

    hub.voice_error(FakeLine(OBJECTIONS_ROW, ""), "ConnectError: offline")

    notes = []
    while not messages.empty():
        message = messages.get_nowait()
        if message["type"] == "note":
            notes.append(message["text"])
    assert notes == [f"Pithos could not speak row {OBJECTIONS_ROW}: ConnectError: offline"]
    assert hub.voice_state()["tts"]["state"] == "error"


def test_stt_status_reaches_the_state_and_a_lost_connection_is_noted(clock: Clock) -> None:
    hub, _, _ = voice_hub()

    hub.stt_status("live", "")
    assert hub.voice_state()["listening"] is True
    hub.stt_status("reconnecting", "ConnectionClosed")
    hub.stt_status("off", "input finished")

    assert hub.voice_state()["listening"] is False
    assert hub.voice_state()["stt"]["detail"] == "input finished"
    assert any(m["type"] == "note" and "speech to text lost" in m["text"] for m in hub.chat)
