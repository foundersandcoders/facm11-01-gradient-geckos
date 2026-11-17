from dataclasses import asdict, dataclass
import math
from typing import Literal


EventSource = Literal["speech", "actor", "sm", "clock"]


@dataclass(frozen=True)
class Event:
    t: float
    source: EventSource
    location: str | None
    text: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "Event":
        t = data.get("t")
        source = data.get("source")
        location = data.get("location")
        text = data.get("text")
        if (
            not isinstance(t, (int, float))
            or isinstance(t, bool)
            or not math.isfinite(t)
            or t < 0
        ):
            raise ValueError("event t must be a non-negative number")
        if source not in ("speech", "actor", "sm", "clock"):
            raise ValueError(f"unsupported event source: {source!r}")
        if location is not None and not isinstance(location, str):
            raise ValueError("event location must be a string or null")
        if not isinstance(text, str):
            raise ValueError("event text must be a string")
        return cls(float(t), source, location, text)
