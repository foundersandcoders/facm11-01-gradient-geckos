from __future__ import annotations

import itertools
import json
from datetime import datetime, timezone
from pathlib import Path

from cuemvp.bus import EventBus, Record
from cuemvp.cue_agent import CueAgent
from cuemvp.model import Script, load_script
from cuemvp.orchestrator import Orchestrator

STARTED = datetime(2026, 12, 1, 14, 0, 0, tzinfo=timezone.utc)
FIXTURES = Path(__file__).parent / "fixtures"
SCRIPT = load_script()


def counting_ids():
    counter = itertools.count(1)
    return lambda: f"e{next(counter)}"


def recording_bus(origin: float = 0.0) -> tuple[EventBus, list[Record]]:
    records: list[Record] = []
    bus = EventBus("test", origin, STARTED, counting_ids())
    bus.subscribe(records.append)
    return bus, records


def orchestrator_at(scene: str, script: Script = SCRIPT) -> tuple[Orchestrator, list[Record]]:
    first_row = script.first_row(scene)
    bus, records = recording_bus(script.rows[first_row].planned_t)
    orch = Orchestrator(script, CueAgent(script), start_idx=script.first_spoken(first_row), bus=bus)
    return orch, records


def of_type(records: list[Record], event_type: str) -> list[Record]:
    return [r for r in records if r.event_type == event_type]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
