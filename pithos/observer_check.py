"""Check an observer's answer against a test's answer key.

Run it from the project folder with three files: the test transcript, its
answer key, and the observer's answer (the JSON it returned, saved to a file):

    python3.13 -m pithos.observer_check \\
        shows/insert_human_here/observer_tests/round1_case_notes.jsonl \\
        shows/insert_human_here/observer_tests/round1_case_notes.expected.yaml \\
        answer.json

It prints PASS, or FAIL with one line for each problem it found.
"""

import json
import sys
from pathlib import Path

import yaml

ALLOWED_CONFIDENCE = {"high", "medium"}  # a set: a collection with no order
MAX_QUOTE_WORDS = 40


def load_transcript(path: Path) -> dict[int, dict]:
    """Read a .jsonl transcript into a dict that maps line number to event."""
    events = {}
    with path.open(encoding="utf-8") as file:
        for number, raw in enumerate(file, start=1):
            events[number] = json.loads(raw)
    return events


def parse_answer(answer_text: str) -> list[dict]:
    """Turn the observer's JSON answer into a list of flags."""
    try:
        answer = json.loads(answer_text)
    except json.JSONDecodeError as error:  # the text was not valid JSON
        raise ValueError(f"the answer is not valid JSON: {error}") from error
    if not isinstance(answer, dict) or not isinstance(answer.get("flags"), list):
        raise ValueError('the answer must look like {"flags": [...]}')
    return answer["flags"]


def check_flag(flag: dict, events: dict[int, dict], codes: set[str]) -> list[str]:
    """Check one flag on its own. Return a list of problems (empty if none)."""
    problems = []
    where = f"flag on lines {flag.get('lines')}"

    if flag.get("indicator_code") not in codes:
        problems.append(f"{where}: code {flag.get('indicator_code')!r} is not one of {sorted(codes)}")
    if flag.get("confidence") not in ALLOWED_CONFIDENCE:
        problems.append(f"{where}: confidence must be high or medium, not {flag.get('confidence')!r}")

    lines = flag.get("lines")
    if not isinstance(lines, list) or not lines:
        problems.append(f"{where}: 'lines' must be a list of line numbers")
        return problems  # the checks below need the line numbers, so stop here

    for number in lines:
        event = events.get(number)
        if event is None:
            problems.append(f"{where}: there is no line {number}")
        elif event["source"] != "speech":
            problems.append(f"{where}: line {number} is not speech, so it cannot be quoted")
        elif event.get("scripted"):
            problems.append(f"{where}: line {number} is scripted (rule 4)")

    quote = flag.get("quote", "")
    if len(quote.split()) > MAX_QUOTE_WORDS:
        problems.append(f"{where}: the quote has more than {MAX_QUOTE_WORDS} words")
    # Join the text of the flagged lines, then look for the quote inside it.
    source_text = " ".join(events[n]["text"] for n in lines if n in events)
    if quote not in source_text:
        problems.append(f"{where}: the quote is not copied word for word from those lines")

    return problems


def check_answer(flags: list[dict], events: dict[int, dict], key: dict, codes: set[str]) -> list[str]:
    """Check every flag, then compare the flags with the answer key."""
    problems = []
    for flag in flags:
        problems.extend(check_flag(flag, events, codes))

    # Which line does each flag point to, and with which code?
    # A flag counts for the last line of its quote: where the moment ends.
    found = {}
    for flag in flags:
        if isinstance(flag.get("lines"), list) and flag["lines"]:
            found[max(flag["lines"])] = flag.get("indicator_code")

    expected = {item["line"]: item["indicator_code"] for item in key.get("must_flag", [])}

    for line, code in expected.items():
        if line not in found:
            problems.append(f"missed: line {line} should be flagged {code}")
        elif found[line] != code:
            problems.append(f"wrong code: line {line} should be {code}, not {found[line]}")

    for item in key.get("must_not_flag", []):
        if item["line"] in found:
            problems.append(f"false flag: line {item['line']} must not be flagged ({item['why'].strip()})")

    listed = set(expected) | {item["line"] for item in key.get("must_not_flag", [])}
    for line in found:
        if line not in listed:
            problems.append(f"extra flag: line {line} is not in the answer key")

    return problems


def codes_for(observer: str, codebook: dict) -> set[str]:
    """Return the codes one observer may use, e.g. {"A1", "A2", "A3"}."""
    for dynamic in codebook["dynamics"]:
        if dynamic["observer"] == observer:
            return {indicator["code"] for indicator in dynamic["indicators"]}
    raise ValueError(f"no observer {observer!r} in the codebook")


def run_check(transcript_path: Path, key_path: Path, answer_text: str, codebook: dict) -> list[str]:
    """Load the files, check the answer and return all problems found."""
    events = load_transcript(transcript_path)
    key = yaml.safe_load(key_path.read_text(encoding="utf-8"))
    codes = codes_for(key["observer"], codebook)
    flags = parse_answer(answer_text)
    return check_answer(flags, events, key, codes)


if __name__ == "__main__":
    from pithos.observer_prompt import CODEBOOK_PATH, load_codebook

    if len(sys.argv) != 4:
        sys.exit("usage: python3.13 -m pithos.observer_check <transcript.jsonl> <answer_key.yaml> <answer.json>")
    transcript, answer_key, answer_file = (Path(arg) for arg in sys.argv[1:])
    problems = run_check(transcript, answer_key, answer_file.read_text(encoding="utf-8"), load_codebook(CODEBOOK_PATH))

    if problems:
        print("FAIL")
        for problem in problems:
            print(" -", problem)
        sys.exit(1)  # a non-zero exit code tells other programs it failed
    print("PASS")
