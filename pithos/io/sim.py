import json
from pathlib import Path

from pithos.events import Event
from pithos.show import Beat


class SimInput:
    def __init__(self, events: list[Event]):
        self._events = iter(events)

    @classmethod
    def from_file(cls, path: Path) -> "SimInput":
        events: list[Event] = []
        with path.open(encoding="utf-8") as file:
            for line_number, line in enumerate(file, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"invalid simulation event at line {line_number}: {exc}"
                    ) from exc
                if not isinstance(value, dict):
                    raise ValueError(
                        f"simulation event at line {line_number} must be an object"
                    )
                try:
                    events.append(Event.from_dict(value))
                except ValueError as exc:
                    raise ValueError(f"line {line_number}: {exc}") from exc
        if any(left.t > right.t for left, right in zip(events, events[1:])):
            raise ValueError("simulation events must be ordered by non-decreasing t")
        return cls(events)

    async def next_event(self, timeout: float | None = None) -> Event | None:
        return next(self._events, None)


class SimOutput:
    def __init__(self, voice: bool = False):
        self._tts = None
        if voice:
            import pyttsx3  # imported only when reading aloud

            self._tts = pyttsx3

    async def begin_beat(self, beat: Beat) -> None:
        print(f"[beat:{beat.id}] deadline {beat.deadline:g}s")
        print(f"[goal] {beat.goal}")

    async def speak(self, text: str, by: str | None = None) -> None:
        print(f"[speak:{by or 'pithos'}] {text}", flush=True)
        if self._tts is not None:
            # shortcut: blocks the event loop while talking; fine for scripted sim input,
            # move to a worker thread once live input has to be read during speech
            # pyttsx3 2.99 on Windows goes silent after the first runAndWait, so use
            # a fresh engine per line
            engine = self._tts.init()
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            del engine

    async def fire_cue(self, sound: str, show_directory: Path) -> None:
        print(f"[sound] {show_directory / 'sounds' / sound}")
