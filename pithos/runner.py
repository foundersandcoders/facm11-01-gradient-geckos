import asyncio

import math
from time import monotonic

from pithos.events import Event
from pithos.io.base import EventInput, ShowOutput
from pithos.log import JsonlLog
from pithos.show import Beat, Cue, Show
from pithos.state import ShowState


class ShowRunner:
    def __init__(
        self,
        show: Show,
        event_input: EventInput,
        output: ShowOutput,
        show_log: JsonlLog,
        speed: float = 0.0,
    ):
        self.show = show
        self.event_input = event_input
        self.output = output
        self.show_log = show_log
        self.state = ShowState.for_show(show)
        self.speed = speed  # show seconds per wall-clock second; 0 = instant

    async def run(self) -> None:
        self._clock_start = monotonic()
        self._cue_index = 0
        if not self.state.finished:
            await self.output.begin_beat(self._current_beat())
        next_event = await self._next_event()
        while not self.state.finished:
            beat = self._current_beat()
            event_t = next_event.t if next_event is not None else math.inf
            cue_t = math.inf
            if self._cue_index < len(beat.default_cues):
                cue_t = self._beat_start() + beat.default_cues[self._cue_index].at
            if cue_t <= event_t:  # a cue and an event at the same moment: cue first
                if cue_t < beat.deadline:
                    await self._advance_to(cue_t)
                    await self._play_cue(beat, beat.default_cues[self._cue_index])
                    self._cue_index += 1
                    continue
            elif event_t < beat.deadline:
                await self._advance_to(event_t)
                self._record_event(next_event)
                next_event = await self._next_event()
                continue
            await self._finish_beat(beat)
        if getattr(self.event_input, "drain_after_finish", True):
            while next_event is not None:
                await self._advance_to(next_event.t)
                self._record_event(next_event)
                next_event = await self.event_input.next_event()

    async def _next_event(self) -> Event | None:
        timeout = None
        if self.speed > 0 and not self.state.finished:
            beat = self._current_beat()
            next_time = beat.deadline
            if self._cue_index < len(beat.default_cues):
                cue_time = self._beat_start() + beat.default_cues[self._cue_index].at
                next_time = min(next_time, cue_time)
            timeout = max(0.0, (next_time - self.state.show_time) / self.speed)
        return await self.event_input.next_event(timeout)

    async def _advance_to(self, t: float) -> None:
        # wait against a fixed start so time spent speaking doesn't push later cues late
        if self.speed > 0:
            delay = self._clock_start + t / self.speed - monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
        self.state.show_time = t

    def _record_event(self, event: Event) -> None:
        self.show_log.write(
            "event",
            event=event.to_dict(),
            beat=self.state.current_beat_id,
        )

    def _current_beat(self) -> Beat:
        return self.show.beats[self.state.beat_index]

    def _beat_start(self) -> float:
        index = self.state.beat_index
        return self.show.beats[index - 1].deadline if index > 0 else 0.0

    async def _play_cue(self, beat: Beat, cue: Cue) -> None:
        self.show_log.write("default_cue", beat=beat.id, cue=cue.__dict__)
        if cue.speak is not None:
            await self.output.speak(cue.speak, cue.by)
        elif cue.sound is not None:
            await self.output.fire_cue(cue.sound, self.show.directory)

    async def _finish_beat(self, beat: Beat) -> None:
        await self._advance_to(beat.deadline)
        next_beat_index = self.state.beat_index + 1
        next_beat = (
            self.show.beats[next_beat_index].id
            if next_beat_index < len(self.show.beats)
            else None
        )
        self.show_log.write(
            "beat_change",
            from_beat=beat.id,
            to_beat=next_beat,
            reason="deadline",
        )
        self.state.beat_index = next_beat_index
        self._cue_index = 0
        if not self.state.finished:
            await self.output.begin_beat(self._current_beat())
