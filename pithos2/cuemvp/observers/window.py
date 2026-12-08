"""Show a transcript the way an observer receives it.

Run it from the pithos2 folder, giving a transcript file:

    python -m cuemvp.observers.window cuemvp/data/observers/observer_tests/round1_case_notes.jsonl

Each event becomes one numbered line, for example:

    [9] 00:32:32 speech circle_2: Toady says she's been drinking ...
"""

import json  # reads JSON, one event per line in a .jsonl file
import sys
from pathlib import Path

from ..events import fmt_t  # the same clock the director sees, so times agree


def format_line(number: int, event: dict) -> str:
    """Turn one event into one transcript line for the observer."""
    script_mark = " (script)" if event.get("scripted") else ""
    time = fmt_t(event["t"])  # t is seconds since the session started
    return f"[{number}] {time} {event['source']} {event['location']}{script_mark}: {event['text']}"


def build_window(path: Path, first_new_line: int = 1) -> str:
    """Number every event in the file and mark where the new lines start."""
    lines = []
    with path.open(encoding="utf-8") as file:  # "with" closes the file afterwards
        for number, raw in enumerate(file, start=1):  # enumerate counts the lines
            if number == first_new_line:
                lines.append("--- new ---")
            lines.append(format_line(number, json.loads(raw)))
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m cuemvp.observers.window <transcript.jsonl>")
    print(build_window(Path(sys.argv[1])))
