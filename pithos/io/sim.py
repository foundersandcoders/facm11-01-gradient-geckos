import json
from pathlib import Path

from pithos.events import Event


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

    async def next_event(self) -> Event | None:
        return next(self._events, None)


class SimOutput:
    async def speak(self, text: str) -> None:
        print(f"[speak] {text}")

    async def fire_cue(self, sound: str, show_directory: Path) -> None:
        print(f"[sound] {show_directory / 'sounds' / sound}")
