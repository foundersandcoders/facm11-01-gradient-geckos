import asyncio
from pathlib import Path

from pithos.io.sim import SimInput
from pithos.log import JsonlLog, read_log
from pithos.runner import ShowRunner
from pithos.show import load_show


SHOWS = Path(__file__).parents[1] / "shows"


class RecordingOutput:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.sounds: list[str] = []

    async def speak(self, text: str) -> None:
        self.spoken.append(text)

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
    assert output_adapter.spoken == [
        "Welcome. The house has been expecting you.",
        "Someone here is carrying a letter that is not theirs.",
        "The house releases you. Take only what you brought.",
    ]
    assert [record["kind"] for record in records].count("event") == 3
    assert [record["kind"] for record in records].count("default_cue") == 3
    assert [record["kind"] for record in records].count("beat_change") == 3
