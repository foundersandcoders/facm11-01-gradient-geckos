from pathlib import Path

from pithos.events import Event
from pithos.log import JsonlLog, read_log


def test_event_round_trips_through_jsonl_log(tmp_path: Path) -> None:
    path = tmp_path / "show.jsonl"
    event = Event(t=2.5, source="speech", location="room", text="Hello")

    with JsonlLog(path) as show_log:
        show_log.write("event", event=event.to_dict())

    record = next(read_log(path))
    assert Event.from_dict(record["event"]) == event
