from pathlib import Path
from typing import Protocol

from pithos.events import Event


class EventInput(Protocol):
    async def next_event(self) -> Event | None: ...


class ShowOutput(Protocol):
    async def speak(self, text: str) -> None: ...

    async def fire_cue(self, sound: str, show_directory: Path) -> None: ...
