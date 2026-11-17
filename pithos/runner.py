from pithos.events import Event
from pithos.io.base import EventInput, ShowOutput
from pithos.log import JsonlLog
from pithos.show import Beat, Show
from pithos.state import ShowState


class ShowRunner:
    def __init__(
        self,
        show: Show,
        event_input: EventInput,
        output: ShowOutput,
        show_log: JsonlLog,
    ):
        self.show = show
        self.event_input = event_input
        self.output = output
        self.show_log = show_log
        self.state = ShowState.for_show(show)

    async def run(self) -> None:
        next_event = await self.event_input.next_event()
        while not self.state.finished:
            beat = self._current_beat()
            if next_event is not None and next_event.t < beat.deadline:
                self.state.show_time = next_event.t
                self._record_event(next_event)
                next_event = await self.event_input.next_event()
                continue
            await self._finish_beat(beat)
        while next_event is not None:
            self.state.show_time = next_event.t
            self._record_event(next_event)
            next_event = await self.event_input.next_event()

    def _record_event(self, event: Event) -> None:
        self.show_log.write("event", event=event.to_dict())

    def _current_beat(self) -> Beat:
        return self.show.beats[self.state.beat_index]

    async def _finish_beat(self, beat: Beat) -> None:
        self.state.show_time = beat.deadline
        for cue in beat.default_cues:
            self.show_log.write("default_cue", beat=beat.id, cue=cue.__dict__)
            if cue.speak is not None:
                await self.output.speak(cue.speak)
            elif cue.sound is not None:
                await self.output.fire_cue(cue.sound, self.show.directory)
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
