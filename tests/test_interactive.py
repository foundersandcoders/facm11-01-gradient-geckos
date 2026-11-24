import asyncio
from pathlib import Path

from pithos.events import Event
from pithos.io.interactive import InteractiveInput
from pithos.log import JsonlLog, read_log
from pithos.runner import ShowRunner
from pithos.show import load_show


SHOWS = Path(__file__).parents[1] / "shows"


class RecordingOutput:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def begin_beat(self, beat) -> None:
        pass

    async def speak(self, text: str, by: str | None = None) -> None:
        self.spoken.append(text)

    async def fire_cue(self, sound: str, show_directory: Path) -> None:
        pass


class OneEventInput:
    drain_after_finish = False

    def __init__(self, event: Event):
        self.event = event

    async def next_event(self, timeout: float | None = None) -> Event | None:
        event, self.event = self.event, None
        return event


def test_interactive_event_uses_show_actor_id() -> None:
    input_adapter = InteractiveInput(("host", "stage_manager"), 60, 1)

    event = input_adapter.parse_line("stage_manager: Move the box", 12.5)

    assert event is not None
    assert event.t == 12.5
    assert event.source == "actor"
    assert event.location == "stage_manager"
    assert event.text == "Move the box"
    assert input_adapter.parse_line("unknown: Hello", 15) is None


def test_interactive_mode_keeps_deadlines_without_input(
    tmp_path: Path, monkeypatch
) -> None:
    def no_input(prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", no_input)
    show_directory = SHOWS / "demo"
    show = load_show(show_directory)
    output = RecordingOutput()
    log_path = tmp_path / "show.jsonl"

    with JsonlLog(log_path) as show_log:
        runner = ShowRunner(
            show,
            InteractiveInput(show.actors, show.beats[-1].deadline, 10_000),
            output,
            show_log,
            speed=10_000,
        )
        asyncio.run(runner.run())

    assert runner.state.finished
    assert len(output.spoken) == 12
    assert sum(record["kind"] == "beat_change" for record in read_log(log_path)) == 5


def test_interactive_actor_event_is_logged_under_active_beat(
    tmp_path: Path,
) -> None:
    show = load_show(SHOWS / "demo")
    event = Event(30, "actor", "sales_assistant_1", "The audience is ready.")
    log_path = tmp_path / "show.jsonl"

    with JsonlLog(log_path) as show_log:
        asyncio.run(
            ShowRunner(
                show,
                OneEventInput(event),
                RecordingOutput(),
                show_log,
                speed=10_000,
            ).run()
        )

    event_record = next(
        record for record in read_log(log_path) if record["kind"] == "event"
    )
    assert event_record["beat"] == "welcome"
    assert event_record["event"]["location"] == "sales_assistant_1"
