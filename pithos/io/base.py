from pathlib import Path
from typing import Protocol

from pithos.events import Event
from pithos.show import Beat


class EventInput(Protocol):
    async def next_event(self, timeout: float | None = None) -> Event | None: ...


class ShowOutput(Protocol):
    async def begin_beat(self, beat: Beat) -> None: ...

    async def speak(self, text: str, by: str | None = None) -> None: ...

    async def fire_cue(self, sound: str, show_directory: Path) -> None: ...
