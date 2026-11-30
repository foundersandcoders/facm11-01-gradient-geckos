from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from helpers import STARTED, read_jsonl, recording_bus

from cuemvp.bus import EventBus
from cuemvp.telemetry import SessionWriter, new_session_id


def test_the_bus_stamps_the_envelope_relative_to_the_session_origin() -> None:
    bus, records = recording_bus(origin=2700.0)
    bus.scene_id = "anchor_3"

    record = bus.publish(2712.345, "orchestrator", "cue.fired", {"cue_id": "SX12"}, "SX12-0001")

    assert records == [record]
    assert record.to_dict() == {
        "event_id": "e1",
        "session_id": "test",
        "t_session_ms": 12345,
        "ts_wall": "2026-12-01T14:00:12.345Z",
        "scene_id": "anchor_3",
        "source": "orchestrator",
        "event_type": "cue.fired",
        "correlation_id": "SX12-0001",
        "payload": {"cue_id": "SX12"},
        "schema_version": "0.1",
    }


def test_the_bus_rejects_a_naive_wall_clock() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        EventBus("test", 0.0, datetime(2026, 12, 1, 14, 0, 0))


def test_session_ids_never_reuse_a_folder(tmp_path: Path) -> None:
    first = new_session_id("sim", STARTED, tmp_path)
    (tmp_path / first).mkdir()
    second = new_session_id("sim", STARTED, tmp_path)
    (tmp_path / second).mkdir()

    assert first == "sim-20261201-140000"
    assert second == "sim-20261201-140000-2"
    assert new_session_id("sim", STARTED, tmp_path) == "sim-20261201-140000-3"


def test_the_writer_refuses_to_overwrite_a_session(tmp_path: Path) -> None:
    SessionWriter(tmp_path, "s1").close()

    with pytest.raises(FileExistsError):
        SessionWriter(tmp_path, "s1")


def test_the_writer_logs_everything_and_transcribes_only_final_segments(tmp_path: Path) -> None:
    bus, _ = recording_bus()
    writer = SessionWriter(tmp_path, "s1")
    bus.subscribe(writer)
    bus.publish(1.0, "stt", "asr.segment", {"segment_id": "a00001", "text": "Time is", "zone_id": "room",
                                            "is_final": False, "during_pithos": False})
    bus.publish(1.5, "stt", "asr.segment", {"segment_id": "a00002", "text": "Time is up.", "zone_id": "room",
                                            "is_final": True, "during_pithos": False})
    bus.publish(1.6, "orchestrator", "cue.fired", {"cue_id": "SX18"})
    writer.close()

    assert [r["event_type"] for r in read_jsonl(writer.telemetry_path)] == ["asr.segment", "asr.segment", "cue.fired"]
    assert read_jsonl(writer.transcript_path) == [{
        "segment_id": "a00002", "t_session_ms": 1500, "start_ms": None, "end_ms": None,
        "zone_id": "room", "during_pithos": False, "text": "Time is up.",
    }]


def test_a_closed_writer_ignores_late_records(tmp_path: Path) -> None:
    bus, _ = recording_bus()
    writer = SessionWriter(tmp_path, "s1")
    bus.subscribe(writer)
    writer.close()

    bus.publish(1.0, "orchestrator", "cue.fired", {"cue_id": "SX18"})

    assert writer.telemetry_path.read_text(encoding="utf-8") == ""


def test_an_empty_session_can_be_discarded_but_a_used_one_is_kept(tmp_path: Path) -> None:
    bus, _ = recording_bus()
    empty = SessionWriter(tmp_path, "empty")
    used = SessionWriter(tmp_path, "used")
    bus.subscribe(used)
    bus.publish(1.0, "director", "marker.manual", {"marker": "case_note_signed", "zone_id": "room"})

    assert empty.discard_if_empty() is True
    assert used.discard_if_empty() is False
    assert [d.name for d in tmp_path.iterdir()] == ["used"]
