from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from helpers import FIXTURES, SCRIPT, STARTED, read_jsonl

from cuemvp.feed import load_feed
from cuemvp.session import run_offline

PACKAGE_ROOT = Path(__file__).parents[1]
FIRST_ROW = SCRIPT.first_row("anchor_3")
ORIGIN = SCRIPT.rows[FIRST_ROW].planned_t
DIRECTOR_CUES = {"SX11", "PX12", "SX16", "PX17"}
AUTO_CUES = {"SX12", "SX13", "PX13", "PX14", "PX15", "PX16", "PX18", "SX17"}


def replay(name: str, sessions: Path):
    events = load_feed(FIXTURES / f"{name}.jsonl", ORIGIN)
    return run_offline(SCRIPT, events, FIRST_ROW, sessions, STARTED)


def telemetry(run) -> list[dict]:
    return read_jsonl(run.directory / "telemetry.jsonl")


def fired_by_cue(records: list[dict]) -> dict[str, dict]:
    return {r["payload"]["cue_id"]: r for r in records if r["event_type"] == "cue.fired"}


def test_the_subsection_fires_every_cue_from_px12_to_px18(tmp_path: Path) -> None:
    run = replay("pact_subsection", tmp_path)

    fired = fired_by_cue(telemetry(run))
    assert set(fired) == DIRECTOR_CUES | AUTO_CUES | {"SX18"}
    assert {c for c, r in fired.items() if r["payload"]["trigger"] == "director"} == DIRECTOR_CUES
    assert fired["SX18"]["payload"]["via"] == "fuzzy"
    assert run.dropped == {"SX14", "SX15"}


def test_the_subsection_ignores_the_echo_of_pithos(tmp_path: Path) -> None:
    run = replay("pact_subsection", tmp_path)

    records = telemetry(run)
    gated = [r["payload"]["text"] for r in records
             if r["event_type"] == "asr.segment" and r["payload"]["during_pithos"]]
    spoken = [r["payload"]["row_idx"] for r in records if r["event_type"] == "pithos.utterance"]
    assert gated == ["Your movements, the changes in your skin temperature."]
    assert spoken == [193, 249, 258]


def test_a_missed_time_is_up_is_recovered_by_the_director(tmp_path: Path) -> None:
    run = replay("pact_missed_time_is_up", tmp_path)

    sx18 = fired_by_cue(telemetry(run))["SX18"]
    assert sx18["payload"]["trigger"] == "director"
    assert sx18["t_session_ms"] == 380500
    assert "SX18" not in run.dropped


def test_the_cli_replays_a_feed_into_a_new_session(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "cuemvp", "run", "--from", "anchor_3", "--to", "tagging_in",
         "--feed", str(FIXTURES / "pact_missed_time_is_up.jsonl"), "--sessions", str(tmp_path)],
        cwd=PACKAGE_ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
    )

    assert "FIRE   SX18  sound SX01_Glocke  [director]" in completed.stdout
    assert len(list(tmp_path.iterdir())) == 1


def test_the_cli_rejects_a_missing_feed(tmp_path: Path) -> None:
    completed = subprocess.run(
        [sys.executable, "-m", "cuemvp", "run", "--feed", str(tmp_path / "nope.jsonl"), "--sessions", str(tmp_path)],
        cwd=PACKAGE_ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
    )

    assert completed.returncode == 2
    assert "feed file not found" in completed.stderr
