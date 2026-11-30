from __future__ import annotations

import pytest
from helpers import SCRIPT, of_type, orchestrator_at

from cuemvp.events import DirectorEvent, PithosSpeech, Utterance
from cuemvp.orchestrator import GATE_TAIL_S

TAGGING_IN = SCRIPT.scene("tagging_in").start_t
ROUND_3 = SCRIPT.scene("round_3").start_t
ONE_MORE_MINUTE = "One more minute, Annja. The customers are waiting, and so is the signing of the contract."
OBJECTIONS_ROW = 249


def said(t: float, text: str, final: bool = True) -> Utterance:
    return Utterance(t, text, f"u{t}", final)


def test_a_cue_line_links_detection_and_firing_with_one_correlation_id() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([said(TAGGING_IN + 1, ONE_MORE_MINUTE), said(TAGGING_IN + 5, "Time is up.")])

    detected = of_type(records, "cue.line_detected")
    fired = of_type(records, "cue.fired")
    assert [r.payload["cue_id"] for r in detected] == ["SX18"]
    assert [r.payload["cue_id"] for r in fired] == ["SX18"]
    assert detected[0].correlation_id == fired[0].correlation_id == "SX18-0001"
    assert detected[0].payload["match_score"] >= detected[0].payload["threshold"]
    assert detected[0].payload["matched_text"] == "time is up"
    assert fired[0].payload["trigger"] == "auto"
    assert fired[0].payload["via"] == "fuzzy"
    assert fired[0].t_session_ms == 5000


def test_part_of_a_cue_line_does_not_fire_early() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([said(TAGGING_IN + 1, ONE_MORE_MINUTE), said(TAGGING_IN + 4, "Time is", final=False)])

    assert not of_type(records, "cue.fired")


def test_the_first_scene_change_reports_planned_and_actual_times() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([said(TAGGING_IN + 7, ONE_MORE_MINUTE)])

    [scene] = of_type(records, "scene.changed")
    assert scene.payload == {"from_scene": None, "to_scene": "tagging_in", "planned_ms": 0, "actual_ms": 7000}
    assert scene.scene_id == "tagging_in"


def test_speech_heard_while_pithos_speaks_is_logged_but_never_matched() -> None:
    orch, records = orchestrator_at("tagging_in")
    start, end = TAGGING_IN + 10, TAGGING_IN + 14

    orch.run([
        PithosSpeech(start, True),
        said(start + 1, ONE_MORE_MINUTE),
        said(start + 2, "Time is up."),
        PithosSpeech(end, False),
        said(end + GATE_TAIL_S / 2, "Time is up."),
        said(end + 2, "Time is up."),
    ])

    segments = of_type(records, "asr.segment")
    assert [s.payload["during_pithos"] for s in segments] == [True, True, True, False]
    [fired] = of_type(records, "cue.fired")
    assert fired.payload["cue_id"] == "SX18"
    assert fired.t_session_ms == 16000


def test_pithos_finishing_a_line_moves_the_cursor_to_that_row() -> None:
    orch, records = orchestrator_at("tagging_in")
    start = TAGGING_IN + 20

    orch.run([PithosSpeech(start, True, OBJECTIONS_ROW), PithosSpeech(start + 3, False, OBJECTIONS_ROW)])

    assert orch.twin.cursor == OBJECTIONS_ROW
    [utterance] = of_type(records, "pithos.utterance")
    assert utterance.payload["row_idx"] == OBJECTIONS_ROW
    assert utterance.payload["text"] == SCRIPT.rows[OBJECTIONS_ROW].text
    assert utterance.payload["duration_ms"] == 3000
    assert utterance.payload["interrupted"] is False
    assert [r.payload["cue_id"] for r in of_type(records, "cue.dropped")] == ["SX18"]


def test_mute_interrupts_pithos_without_moving_the_cursor() -> None:
    orch, records = orchestrator_at("tagging_in")
    start = TAGGING_IN + 20
    cursor = orch.twin.cursor

    orch.run([
        PithosSpeech(start, True, OBJECTIONS_ROW),
        DirectorEvent(start + 1, action="mute"),
        PithosSpeech(start + 1.2, False, OBJECTIONS_ROW),
    ])

    assert orch.twin.cursor == cursor
    [utterance] = of_type(records, "pithos.utterance")
    assert utterance.payload["interrupted"] is True
    assert of_type(records, "director.override")[0].payload["action"] == "mute"
    assert not orch.speaking(start + 1 + GATE_TAIL_S)


def test_go_fires_the_next_pending_cue_as_a_director_trigger() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([said(TAGGING_IN + 1, "Times are up there."), DirectorEvent(TAGGING_IN + 3, action="go")])

    [override] = of_type(records, "director.override")
    [fired] = of_type(records, "cue.fired")
    assert override.payload == {"action": "fire", "command": "go", "cue_id": "SX18", "accepted": True, "reason": None}
    assert fired.payload["trigger"] == "director"
    assert fired.correlation_id == override.correlation_id
    assert orch.twin.cursor == SCRIPT.cues["SX18"].row_idx


@pytest.mark.parametrize(
    ("event", "reason"),
    [
        (DirectorEvent(0, "NOPE", "fire"), "unknown cue"),
        (DirectorEvent(0, "SX11", "fire"), "cue already fired or dropped"),
    ],
)
def test_the_director_is_told_why_a_command_was_refused(event: DirectorEvent, reason: str) -> None:
    orch, records = orchestrator_at("tagging_in")
    orch.twin.fired["SX11"] = 0.0

    orch.run([event])

    [override] = of_type(records, "director.override")
    assert override.payload["accepted"] is False
    assert override.payload["reason"] == reason
    assert orch.log[-1].kind == "REJECT"
    assert not of_type(records, "cue.fired")


def test_go_with_nothing_left_is_refused() -> None:
    orch, records = orchestrator_at("deroling")
    for cue_id in SCRIPT.cues:
        orch.twin.fired[cue_id] = 0.0

    orch.run([DirectorEvent(SCRIPT.scene("deroling").start_t, action="go")])

    assert of_type(records, "director.override")[0].payload["reason"] == "no pending cue"


def test_skip_drops_the_next_cue_so_its_line_no_longer_fires_it() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([DirectorEvent(TAGGING_IN + 1, action="skip"), said(TAGGING_IN + 5, "Time is up.")])

    assert "SX18" in orch.twin.dropped
    assert of_type(records, "director.override")[0].payload["action"] == "skip"
    assert not of_type(records, "cue.fired")


def test_pause_holds_lines_and_timers_until_resume() -> None:
    orch, records = orchestrator_at("round_3")
    t0 = ROUND_3 + 10

    orch.run([
        DirectorEvent(t0, "PX15", "fire"),
        DirectorEvent(t0 + 10, action="pause"),
        said(t0 + 20, "Where do we take what we feel? Where?"),
        DirectorEvent(t0 + 250, action="resume"),
    ])

    fired = {r.payload["cue_id"]: r for r in of_type(records, "cue.fired")}
    assert set(fired) == {"PX14", "PX15", "SX15", "PX16"}
    assert fired["PX14"].payload["via"] == "catch_up"
    assert fired["SX15"].t_session_ms == fired["PX16"].t_session_ms == 260000
    assert fired["SX15"].payload["via"] == "timer"
    assert not orch.paused


def test_resume_forgets_speech_heard_during_the_pause() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([
        DirectorEvent(TAGGING_IN + 1, action="pause"),
        said(TAGGING_IN + 2, "Time is", final=False),
        DirectorEvent(TAGGING_IN + 3, action="resume"),
        said(TAGGING_IN + 4, "up."),
    ])

    assert not of_type(records, "cue.fired")


def test_stop_ends_the_show() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([
        DirectorEvent(TAGGING_IN + 1, action="stop"),
        said(TAGGING_IN + 2, "Time is up."),
        DirectorEvent(TAGGING_IN + 3, action="go"),
    ])

    assert orch.stopped
    assert not of_type(records, "cue.fired")
    assert of_type(records, "director.override")[-1].payload["reason"] == "show stopped"
    assert len(of_type(records, "asr.segment")) == 1


def test_a_marker_is_recorded_for_the_room() -> None:
    orch, records = orchestrator_at("tagging_in")

    orch.run([DirectorEvent(TAGGING_IN + 1, action="marker", marker="case_note_signed")])

    [marker] = of_type(records, "marker.manual")
    assert marker.payload == {"marker": "case_note_signed", "zone_id": "room"}
    assert orch.log[-1].kind == "MARKER"


def test_an_unknown_director_action_is_a_programming_error() -> None:
    orch, _ = orchestrator_at("tagging_in")

    with pytest.raises(ValueError, match="unknown director action"):
        orch.run([DirectorEvent(TAGGING_IN, action="dance")])
