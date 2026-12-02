from __future__ import annotations

import json
import sys
from pathlib import Path

from helpers import FIXTURES, SCRIPT, STARTED, of_type, orchestrator_at, read_jsonl

from cuemvp.events import Utterance
from cuemvp.feed import load_feed
from cuemvp.observer_export import OBSERVER_TRANSCRIPT, ScriptWording, latest_session, observer_lines
from cuemvp.paths import ROOT
from cuemvp.session import Session, run_offline

FIRST_ROW = SCRIPT.first_row("anchor_3")
ORIGIN = SCRIPT.rows[FIRST_ROW].planned_t
AD_LIB = "I really do not trust that machine with our families."


def record(t_ms: int, event_type: str, **payload) -> dict:
    return {"t_session_ms": t_ms, "event_type": event_type, "payload": payload}


def segment(t_ms: int, segment_id: str, text: str, is_final: bool = True, during_pithos: bool = False) -> dict:
    return record(t_ms, "asr.segment", segment_id=segment_id, text=text, zone_id="room",
                  is_final=is_final, during_pithos=during_pithos)


def replay(sessions: Path, extra: list[dict] | None = None) -> Path:
    feed = FIXTURES / "pact_subsection.jsonl"
    if extra:
        lines = feed.read_text(encoding="utf-8").splitlines() + [json.dumps(e) for e in extra]
        feed = sessions / "feed.jsonl"
        feed.write_text("\n".join(lines) + "\n", encoding="utf-8")
    events = sorted(load_feed(feed, ORIGIN), key=lambda e: e.t)
    return run_offline(SCRIPT, events, FIRST_ROW, sessions / "out", STARTED).directory


def test_each_kind_of_record_becomes_the_right_observer_line() -> None:
    records = [
        segment(1000, "a1", "Prompt,", is_final=False),
        segment(1500, "a2", "Prompt, prompt!"),
        record(1500, "script.line_matched", segment_id="a2", row_idx=190, match_score=0.9),
        segment(2000, "a3", AD_LIB),
        segment(3000, "a4", "Your movements.", during_pithos=True),
        record(4000, "pithos.utterance", row_idx=193, text="Logged.", interrupted=False),
        record(4500, "pithos.utterance", row_idx=249, text="Objections", interrupted=True),
        record(5000, "cue.fired", cue_id="PX12", kind="slide", slide=14, file=None, operator="pithos"),
        record(5000, "cue.fired", cue_id="SX1", kind="sound", slide=None, file="hand bell", operator="human"),
        record(6000, "scene.changed", from_scene="anchor_3", to_scene="round_3"),
        record(7000, "marker.manual", marker="laugh"),
        record(8000, "director.override", command="pause", accepted=True),
        record(8100, "director.override", command="pause", accepted=False),
        record(8200, "director.override", command="fire", accepted=True),
        record(9000, "cue.dropped", cue_id="SX14"),
    ]

    assert observer_lines(records) == [
        {"t": 1.5, "source": "speech", "location": "room", "scripted": True, "text": "Prompt, prompt!"},
        {"t": 2.0, "source": "speech", "location": "room", "text": AD_LIB},
        {"t": 4.0, "source": "speech", "location": "room", "scripted": True, "text": "Logged."},
        {"t": 4.5, "source": "speech", "location": "room", "scripted": True, "text": "Objections (cut off)"},
        {"t": 5.0, "source": "sm", "location": "room", "text": "PX12: slide 14."},
        {"t": 5.0, "source": "sm", "location": "room", "text": "SX1: sound hand bell, played live."},
        {"t": 6.0, "source": "sm", "location": "room", "text": "Scene: round_3."},
        {"t": 7.0, "source": "sm", "location": "room", "text": "Marker: laugh."},
        {"t": 8.0, "source": "sm", "location": "room", "text": "Director: pause."},
    ]


def test_script_wording_catches_cast_lines_but_not_participants() -> None:
    wording = ScriptWording(SCRIPT)
    observer_tests = ROOT / "shows" / "insert_human_here" / "observer_tests" / "round1_case_notes.jsonl"
    speech = [e for e in read_jsonl(observer_tests) if e["source"] == "speech"]

    assert [wording.follows(e["text"]) for e in speech] == [bool(e.get("scripted")) for e in speech]
    assert not wording.follows(AD_LIB)
    assert not wording.follows("Done!")  # too short to call scripted by wording alone


def test_the_orchestrator_records_which_segment_matched_the_script() -> None:
    orch, records = orchestrator_at("anchor_3")
    orch.run([Utterance(ORIGIN + 20, "Prompt, prompt!", "u1")])

    matched = of_type(records, "script.line_matched")
    segment_ids = [r.payload["segment_id"] for r in of_type(records, "asr.segment")]
    assert len(matched) == 1
    assert matched[0].payload["segment_id"] in segment_ids


def test_a_replayed_session_writes_a_transcript_the_observers_can_read(tmp_path: Path) -> None:
    directory = replay(tmp_path, extra=[{"t": 100, "text": AD_LIB}])
    lines = read_jsonl(directory / OBSERVER_TRANSCRIPT)

    speech = [line for line in lines if line["source"] == "speech"]
    assert [line["text"] for line in speech if not line.get("scripted")] == [AD_LIB]
    assert "Your movements, the changes in your skin temperature." not in [line["text"] for line in speech]
    assert {"PX12: slide 14.", "PX18: slide 20."} <= {line["text"] for line in lines if line["source"] == "sm"}
    assert [line["t"] for line in lines] == sorted(line["t"] for line in lines)

    sys.path.insert(0, str(ROOT))
    try:
        from pithos.observer_window import build_window
    finally:
        sys.path.remove(str(ROOT))
    window = build_window(directory / OBSERVER_TRANSCRIPT)
    assert f"room: {AD_LIB}" in window
    assert "speech room (script): Prompt, prompt!" in window


def test_a_live_session_writes_the_transcript_when_it_closes(tmp_path: Path) -> None:
    session = Session(SCRIPT, "anchor_3", sessions_root=tmp_path)
    session.say("Prompt, prompt!")
    session.close()

    lines = read_jsonl(session.directory / OBSERVER_TRANSCRIPT)
    assert lines[0]["text"] == "Prompt, prompt!"
    assert latest_session(tmp_path) == session.directory


def test_an_empty_live_session_leaves_nothing_behind(tmp_path: Path) -> None:
    session = Session(SCRIPT, "anchor_3", sessions_root=tmp_path)
    session.close()

    assert list(tmp_path.iterdir()) == []
    assert latest_session(tmp_path) is None


def test_a_session_started_at_px12_shows_zero_on_the_director_clock(tmp_path: Path) -> None:
    session = Session(SCRIPT, "anchor_3", sessions_root=tmp_path)
    try:
        assert session.clock.t0 == 2700.0  # anchor_3 sits 45 minutes into the full show
        assert session.stamp(session.clock.t0) == "00:00:00"
        assert session.stamp(session.clock.t0 + 3725) == "01:02:05"
        assert session.stamp().startswith("00:00:0")
    finally:
        session.close()


def test_the_director_clock_and_the_observer_window_agree_to_the_second() -> None:
    from cuemvp.bus import EventBus
    from cuemvp.events import fmt_t
    from cuemvp.log import Entry, format_entry

    sys.path.insert(0, str(ROOT))
    try:
        from pithos.observer_window import format_time
    finally:
        sys.path.remove(str(ROOT))

    bus = EventBus("test", ORIGIN, STARTED)
    for elapsed in (0.0, 0.4996, 0.9996, 12.5, 59.9994, 3599.9996, 3725.25):
        t = ORIGIN + elapsed
        exported = observer_lines([record(bus.session_ms(t), "marker.manual", marker="m")])[0]["t"]
        assert fmt_t(t, ORIGIN) == format_time(exported), elapsed
    assert format_entry(Entry(ORIGIN + 65, "MARKER", detail="laugh"), ORIGIN).startswith("00:01:05")
