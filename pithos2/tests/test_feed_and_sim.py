from __future__ import annotations

from pathlib import Path

import pytest
from helpers import SCRIPT, STARTED

from cuemvp.events import DirectorEvent, PithosSpeech, Utterance
from cuemvp.feed import load_feed
from cuemvp.session import run_offline
from cuemvp.sim import simulate


def write_feed(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "feed.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_a_feed_holds_speech_director_commands_and_pithos_speech(tmp_path: Path) -> None:
    path = write_feed(
        tmp_path,
        '{"t": 1, "text": "Time is", "final": false}',
        "",
        '{"t": 2, "director": "go", "reason": "not heard"}',
        '{"t": 3, "director": "marker", "marker": "case_note_signed"}',
        '{"t": 4, "pithos": "start", "row": 249, "text": "Objections logged."}',
        '{"t": 5, "pithos": "end"}',
    )

    assert load_feed(path, origin=100.0) == [
        Utterance(101.0, "Time is", "f1", final=False),
        DirectorEvent(102.0, None, "go", None, "not heard"),
        DirectorEvent(103.0, None, "marker", "case_note_signed", None),
        PithosSpeech(104.0, True, 249, "Objections logged."),
        PithosSpeech(105.0, False, None, ""),
    ]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ('{"t": -1, "text": "x"}', "t must be a non-negative number"),
        ('{"t": 1, "director": "dance"}', "unknown director action 'dance'"),
        ('{"t": 1, "pithos": "maybe"}', "pithos must be 'start' or 'end'"),
        ('{"t": 1, "pithos": "start", "row": "249"}', "row must be an integer"),
        ('{"t": 1}', "feed item needs 'text', 'director' or 'pithos'"),
        ('[1]', "feed item must be an object"),
    ],
)
def test_a_bad_feed_line_is_reported_with_its_number(tmp_path: Path, line: str, message: str) -> None:
    path = write_feed(tmp_path, '{"t": 0, "text": "fine"}', line)

    with pytest.raises(ValueError, match=f"feed.jsonl line 2: {message}"):
        load_feed(path)


def test_a_clean_simulated_show_fires_every_cue_and_drops_none() -> None:
    events = simulate(SCRIPT, noise="clean").events

    run = run_offline(SCRIPT, events, 0, None, STARTED)

    assert set(run.fired) == set(SCRIPT.cues)
    assert not run.dropped


def test_when_the_system_speaks_pithos_the_echo_changes_nothing() -> None:
    plain = run_offline(SCRIPT, simulate(SCRIPT, noise="clean").events, 0, None, STARTED)
    spoken = run_offline(SCRIPT, simulate(SCRIPT, noise="clean", pithos_speaks=True).events, 0, None, STARTED)

    assert set(spoken.fired) == set(plain.fired)
    assert spoken.dropped == plain.dropped
    pithos_rows = sum(1 for row in SCRIPT.rows if row.spoken and row.speaker == "Pithos")
    assert sum(1 for e in spoken.log if e.kind == "PITHOS") == pithos_rows
