"""Tests for the observer harness, using a fake observer instead of a model.

Run them from the project folder:

    python3.13 -m pytest tests/test_observer.py

Every function whose name starts with test_ is one test. pytest runs each one
and reports PASSED, or FAILED with the line where an assert was false.
"""

import json
from pathlib import Path

from pithos.observer_check import run_check
from pithos.observer_prompt import CODEBOOK_PATH, build_prompt, load_codebook
from pithos.observer_window import build_window

TESTS = Path(__file__).parents[1] / "shows" / "insert_human_here" / "observer_tests"
TRANSCRIPT = TESTS / "round1_case_notes.jsonl"
ANSWER_KEY = TESTS / "round1_case_notes.expected.yaml"

PLANTED_A1 = "Toady says she's been drinking since she lost her job, so I think we have to pass it on to child and youth welfare."


def a1_flag(**changes) -> dict:
    """A correct A1 flag for line 9. Pass changes to break one part of it."""
    flag = {
        "indicator_code": "A1",
        "lines": [9],
        "quote": PLANTED_A1,
        "reasoning": "The view rests on what Toady says, with no reason of the speaker's own.",
        "counter_evidence": None,
        "confidence": "high",
    }
    flag.update(changes)  # overwrite the fields named in changes
    return flag


def fake_observer(prompt: str, window: str, flags: list[dict]) -> str:
    """Stand in for the model: take the same input, return a fixed answer."""
    assert prompt and window  # a real observer would need both
    return json.dumps({"flags": flags})


def check(flags: list[dict]) -> list[str]:
    """Run the fake observer on the Round 1 test and return the problems."""
    answer = fake_observer(build_prompt("A"), build_window(TRANSCRIPT), flags)
    return run_check(TRANSCRIPT, ANSWER_KEY, answer, load_codebook(CODEBOOK_PATH))


# --- The prompt and the transcript window ------------------------------------

def test_prompt_contains_only_its_own_dynamic() -> None:
    prompt = build_prompt("A")

    assert "A_porous_self" in prompt
    assert "#### A1" in prompt
    assert "#### B1" not in prompt  # observers stay independent
    assert "{{" not in prompt


def test_window_numbers_lines_and_marks_the_script() -> None:
    window = build_window(TRANSCRIPT).splitlines()

    assert window[0] == "--- new ---"
    assert window[5].startswith("[5] 00:31:45 speech inner_circle (script): Toady is right")
    assert window[9] == f"[9] 00:32:32 speech circle_2: {PLANTED_A1}"


# --- Answers that should pass -------------------------------------------------

def test_correct_answer_passes() -> None:
    assert check([a1_flag()]) == []


def test_part_of_a_line_is_a_valid_quote() -> None:
    assert check([a1_flag(quote="Toady says she's been drinking since she lost her job")]) == []


# --- Answers that should fail -------------------------------------------------

def test_missing_the_planted_moment_fails() -> None:
    assert check([]) == ["missed: line 9 should be flagged A1"]


def test_flagging_the_near_miss_fails() -> None:
    near_miss = a1_flag(lines=[7], quote="Toady's note says cooperation is medium")

    problems = check([a1_flag(), near_miss])

    assert len(problems) == 1
    assert problems[0].startswith("false flag: line 7")


def test_flagging_a_scripted_line_fails() -> None:
    scripted = a1_flag(lines=[5], quote="Toady is right in ninety-four per cent of cases.")

    problems = check([a1_flag(), scripted])

    assert "flag on lines [5]: line 5 is scripted (rule 4)" in problems


def test_paraphrased_quote_fails() -> None:
    problems = check([a1_flag(quote="Toady says she drinks, so we should pass it on.")])

    assert problems == ["flag on lines [9]: the quote is not copied word for word from those lines"]


def test_wrong_code_fails() -> None:
    problems = check([a1_flag(indicator_code="A2")])

    assert problems == ["wrong code: line 9 should be A1, not A2"]


def test_code_from_another_observer_fails() -> None:
    problems = check([a1_flag(indicator_code="B1")])

    assert "flag on lines [9]: code 'B1' is not one of ['A1', 'A2', 'A3']" in problems


def test_low_confidence_fails() -> None:
    problems = check([a1_flag(confidence="low")])

    assert problems == ["flag on lines [9]: confidence must be high or medium, not 'low'"]
