from dataclasses import dataclass

from pithos.show import Beat, Show


@dataclass
class ShowState:
    beats: tuple[Beat, ...]
    beat_index: int = 0
    show_time: float = 0.0

    @property
    def finished(self) -> bool:
        return self.beat_index >= len(self.beats)

    @classmethod
    def for_show(cls, show: Show) -> "ShowState":
        return cls(show.beats)

    @property
    def current_beat_id(self) -> str | None:
        if self.finished:
            return None
        return self.beats[self.beat_index].id
