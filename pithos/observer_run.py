"""Run one observer on a test transcript with a real model, then check it.

This replaces the fake observer in tests/test_observer.py with a call to
Claude. Each run costs money, so run it by hand, not as part of pytest.

It needs an API key in the ANTHROPIC_API_KEY environment variable. The key is
never written in the code or the repo. Run it from the project folder:

    python3.13 -m pithos.observer_run A \\
        shows/insert_human_here/observer_tests/round1_case_notes.jsonl \\
        shows/insert_human_here/observer_tests/round1_case_notes.expected.yaml

It prints the observer's answer, PASS or FAIL, and what the call cost in tokens.

The answer key is optional. Leave it out to run an observer on a real show,
for example the transcript the cue demo writes after each session:

    python3.13 -m pithos.observer_run A \
        pithos-cue-demo/sessions/<session>/observer_transcript.jsonl
"""

import json
import os
import sys
from pathlib import Path

import anthropic  # the official Python library for calling Claude

from pithos.observer_check import codes_for, run_check
from pithos.observer_prompt import CODEBOOK_PATH, build_prompt, load_codebook
from pithos.observer_window import build_window

MODEL = "claude-opus-5-5"
# Effort sets how long the model thinks before answering: low, medium, high,
# xhigh or max. More effort can be more careful, but is slower and costs more.
# This is the main setting to try once the test passes reliably.
EFFORT = "medium"


def answer_schema(codes: set[str]) -> dict:
    """Describe the exact JSON the observer must return (a JSON Schema).

    The API then guarantees the answer has this shape, so it can always be
    read. It cannot guarantee the content is right; that is the checker's job.
    """
    flag = {
        "type": "object",
        "properties": {
            "indicator_code": {"type": "string", "enum": sorted(codes)},
            "lines": {"type": "array", "items": {"type": "integer"}},
            "quote": {"type": "string"},
            "reasoning": {"type": "string"},
            "counter_evidence": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            "confidence": {"type": "string", "enum": ["high", "medium"]},
        },
        "required": ["indicator_code", "lines", "quote", "reasoning", "counter_evidence", "confidence"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"flags": {"type": "array", "items": flag}},
        "required": ["flags"],
        "additionalProperties": False,
    }


def ask_observer(prompt: str, window: str, codes: set[str]) -> tuple[str, object]:
    """Send the prompt and the transcript to Claude. Return its answer and usage."""
    client = anthropic.Anthropic()  # finds the key in ANTHROPIC_API_KEY by itself

    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=prompt,  # the observer prompt: role, codebook, rules
        messages=[{"role": "user", "content": window}],  # the transcript
        output_config={
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": answer_schema(codes)},
        },
        # If a safety check declines the request, the API retries it on
        # another model instead of failing.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )

    if response.stop_reason == "refusal":
        raise RuntimeError("the model declined the request")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("the answer was cut off: raise max_tokens")

    # The answer is the text block; other blocks hold the model's (hidden) thinking.
    text = next(block.text for block in response.content if block.type == "text")
    return text, response.usage


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: python3.13 -m pithos.observer_run <A-D> <transcript.jsonl> [answer_key.yaml]")
    if not os.environ.get("ANTHROPIC_API_KEY"):  # os.environ holds the environment variables
        sys.exit("No API key found. Set it first:  export ANTHROPIC_API_KEY=...")
    dynamic_id = sys.argv[1].upper()
    transcript = Path(sys.argv[2])
    answer_key = Path(sys.argv[3]) if len(sys.argv) == 4 else None  # None: no check

    codebook = load_codebook(CODEBOOK_PATH)
    observer = next(d["observer"] for d in codebook["dynamics"] if d["id"] == dynamic_id)
    codes = codes_for(observer, codebook)

    try:
        answer, usage = ask_observer(build_prompt(dynamic_id), build_window(transcript), codes)
    except anthropic.AuthenticationError:
        sys.exit("The API key was not accepted. Check the value of ANTHROPIC_API_KEY.")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the API. Check your internet connection.")
    except anthropic.APIStatusError as error:
        sys.exit(f"The API returned an error ({error.status_code}): {error.message}")

    print(json.dumps(json.loads(answer), indent=2))  # the observer's flags, readable
    if answer_key is not None:
        problems = run_check(transcript, answer_key, answer, codebook)
        print("\nFAIL" if problems else "\nPASS")
        for problem in problems:
            print(" -", problem)
    print(f"\ntokens: {usage.input_tokens} in, {usage.output_tokens} out  (model {MODEL}, effort {EFFORT})")
