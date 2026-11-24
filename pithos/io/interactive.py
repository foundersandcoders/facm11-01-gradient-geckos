import asyncio
from threading import Thread
from time import monotonic

from pithos.events import Event


class InteractiveInput:
    drain_after_finish = False

    def __init__(self, actors: tuple[str, ...], duration: float, speed: float):
        self.actors = actors
        self.duration = duration
        self.speed = speed
        self._lines: asyncio.Queue[tuple[str | None, float]] = asyncio.Queue()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._reader: Thread | None = None
        self._start_time: float | None = None
        self._closed = False
        self._instructions_printed = False

    async def next_event(self, timeout: float | None = None) -> Event | None:
        if self._closed:
            return None
        self._start_reader()
        if not self._instructions_printed:
            print(
                "Enter actor events as actor_id: text "
                "(type :help for help, :quit to stop entering events)."
            )
            self._instructions_printed = True
        try:
            if not self._lines.empty():
                line, captured_at = self._lines.get_nowait()
            elif timeout is None:
                line, captured_at = await self._lines.get()
            elif timeout <= 0:
                return None
            else:
                line, captured_at = await asyncio.wait_for(
                    self._lines.get(), timeout
                )
        except TimeoutError:
            return None

        if line is None:
            self._closed = True
            return None
        if line.strip() == ":help":
            print("Format: actor_id: text. Available actors: " + ", ".join(self.actors))
            return None
        if line.strip() == ":quit":
            self._closed = True
            return None
        elapsed = (captured_at - self._start_time) * self.speed
        if elapsed > self.duration:
            self._closed = True
            return None
        event = self.parse_line(line, max(0.0, elapsed))
        if event is None:
            print("Use actor_id: text, where actor_id is one of: " + ", ".join(self.actors))
        return event

    def parse_line(self, line: str, t: float) -> Event | None:
        actor_id, separator, text = line.partition(":")
        actor_id = actor_id.strip()
        text = text.strip()
        if not separator or actor_id not in self.actors or not text:
            return None
        return Event(t=t, source="actor", location=actor_id, text=text)

    def _start_reader(self) -> None:
        if self._reader is not None:
            return
        self._loop = asyncio.get_running_loop()
        self._start_time = monotonic()
        self._reader = Thread(target=self._read_lines, daemon=True)
        self._reader.start()

    def _read_lines(self) -> None:
        while True:
            try:
                line = input("actor_id: text > ")
            except EOFError:
                self._enqueue(None)
                return
            self._enqueue(line)

    def _enqueue(self, line: str | None) -> None:
        try:
            captured_at = monotonic()
            assert self._loop is not None
            self._loop.call_soon_threadsafe(
                self._lines.put_nowait, (line, captured_at)
            )
        except RuntimeError:
            return
