from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

SCHEMA_VERSION = "0.1"


@dataclass(frozen=True)
class Record:
    event_id: str
    session_id: str
    t_session_ms: int
    ts_wall: str
    scene_id: str | None
    source: str
    event_type: str
    correlation_id: str | None
    payload: dict[str, Any]
    schema_version: str = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


Subscriber = Callable[[Record], None]


def new_event_id() -> str:
    return str(uuid4())


class EventBus:
    def __init__(
        self,
        session_id: str,
        origin_t: float,
        wall_start: datetime,
        new_id: Callable[[], str] = new_event_id,
    ):
        if wall_start.tzinfo is None:
            raise ValueError("wall_start must be timezone-aware")
        self.session_id = session_id
        self.origin_t = origin_t
        self.scene_id: str | None = None
        self._wall_start = wall_start.astimezone(timezone.utc)
        self._new_id = new_id
        self._subscribers: list[Subscriber] = []

    def subscribe(self, subscriber: Subscriber) -> None:
        self._subscribers.append(subscriber)

    def session_ms(self, t: float) -> int:
        return round((t - self.origin_t) * 1000)

    def publish(
        self,
        t: float,
        source: str,
        event_type: str,
        payload: dict[str, Any],
        correlation_id: str | None = None,
    ) -> Record:
        t_session_ms = self.session_ms(t)
        wall = self._wall_start + timedelta(milliseconds=t_session_ms)
        record = Record(
            event_id=self._new_id(),
            session_id=self.session_id,
            t_session_ms=t_session_ms,
            ts_wall=wall.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            scene_id=self.scene_id,
            source=source,
            event_type=event_type,
            correlation_id=correlation_id,
            payload=payload,
        )
        for subscriber in self._subscribers:
            subscriber(record)
        return record
