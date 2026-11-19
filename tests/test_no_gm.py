import asyncio
from pathlib import Path

from pithos.io.sim import SimInput
from pithos.log import JsonlLog, read_log
from pithos.runner import ShowRunner
from pithos.show import load_show


SHOWS = Path(__file__).parents[1] / "shows"


class RecordingOutput:
    def __init__(self) -> None:
        self.spoken: list[tuple[str | None, str]] = []
        self.sounds: list[str] = []
        self.beats: list[str] = []

    async def begin_beat(self, beat) -> None:
        self.beats.append(beat.id)

    async def speak(self, text: str, by: str | None = None) -> None:
        self.spoken.append((by, text))

    async def fire_cue(self, sound: str, show_directory: Path) -> None:
        self.sounds.append(sound)


def test_show_completes_on_default_cues_without_game_master(tmp_path: Path) -> None:
    show_directory = SHOWS / "demo"
    show = load_show(show_directory)
    input_adapter = SimInput.from_file(show_directory / "sim_events.jsonl")
    output_adapter = RecordingOutput()
    log_path = tmp_path / "show.jsonl"

    with JsonlLog(log_path) as show_log:
        runner = ShowRunner(show, input_adapter, output_adapter, show_log)
        asyncio.run(runner.run())

    records = list(read_log(log_path))
    assert runner.state.finished
    default_lines = [
        (cue.by, cue.speak) for beat in show.beats for cue in beat.default_cues
    ]
    assert output_adapter.beats == [beat.id for beat in show.beats]
    assert len(default_lines) == 12
    assert all(by in show.actors for by, _ in default_lines)
    assert output_adapter.spoken == default_lines
    assert [record["kind"] for record in records].count("event") == 3
    assert [record["kind"] for record in records].count("default_cue") == 12
    assert [record["kind"] for record in records].count("beat_change") == 5


def test_runner_sleeps_in_step_with_show_time(tmp_path: Path, monkeypatch) -> None:
    show_directory = SHOWS / "demo"
    show = load_show(show_directory)
    sleeps: list[float] = []
    clock = [0.0]

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr("pithos.runner.asyncio.sleep", fake_sleep)
    monkeypatch.setattr("pithos.runner.monotonic", lambda: clock[0])
    with JsonlLog(tmp_path / "show.jsonl") as show_log:
        runner = ShowRunner(
            show,
            SimInput.from_file(show_directory / "sim_events.jsonl"),
            RecordingOutput(),
            show_log,
            speed=2.0,
        )
        asyncio.run(runner.run())

    # cues at 0, 15, 35, 55, 75, 95 | 480 | 495, 520 | 525, 540, 550;
    # events at 30, 505, 590; deadlines at 480, 495, 525, 555, 600
    assert sum(sleeps) == 300.0
    assert sleeps == [
        7.5, 7.5, 2.5, 10.0, 10.0, 10.0, 192.5,
        7.5, 5.0, 7.5, 2.5, 7.5, 5.0, 2.5, 17.5, 5.0,
    ]


def test_slow_speech_does_not_delay_later_cues(tmp_path: Path, monkeypatch) -> None:
    show_directory = SHOWS / "demo"
    clock = [0.0]
    spoken_at: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        clock[0] += seconds

    class SlowOutput(RecordingOutput):
        async def speak(self, text: str, by: str | None = None) -> None:
            spoken_at.append(clock[0])
            clock[0] += 4.0  # each line takes 4 real seconds to say

    monkeypatch.setattr("pithos.runner.asyncio.sleep", fake_sleep)
    monkeypatch.setattr("pithos.runner.monotonic", lambda: clock[0])
    with JsonlLog(tmp_path / "show.jsonl") as show_log:
        runner = ShowRunner(
            load_show(show_directory),
            SimInput.from_file(show_directory / "sim_events.jsonl"),
            SlowOutput(),
            show_log,
            speed=1.0,
        )
        asyncio.run(runner.run())

    assert spoken_at == [0, 15, 35, 55, 75, 95, 480, 495, 520, 525, 540, 550]
    assert clock[0] == 600
