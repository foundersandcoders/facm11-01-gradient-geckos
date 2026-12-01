"""Show a transcript the way an observer receives it.

Run it from the project folder, giving a transcript file:

    python3.13 -m pithos.observer_window shows/insert_human_here/observer_tests/round1_case_notes.jsonl

Each event becomes one numbered line, for example:

    [9] 00:32:32 speech circle_2: Toady says she's been drinking ...
"""

import json  # reads JSON, one event per line in a .jsonl file
import sys
from pathlib import Path


def format_time(seconds: float) -> str:
    """Turn seconds since the start into hours:minutes:seconds, e.g. 00:32:32."""
    total = int(seconds)
    hours = total // 3600  # // divides and drops the remainder
    minutes = (total % 3600) // 60  # % gives the remainder
    secs = total % 60
    return f"{hours:02}:{minutes:02}:{secs:02}"  # :02 pads to two digits


def format_line(number: int, event: dict) -> str:
    """Turn one event into one transcript line for the observer."""
    script_mark = " (script)" if event.get("scripted") else ""
    time = format_time(event["t"])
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
        sys.exit("usage: python3.13 -m pithos.observer_window <transcript.jsonl>")
    print(build_window(Path(sys.argv[1])))
