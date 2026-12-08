# pithos
A game master that runs the room, not the screen

## Pithos: cue demo and observers (`pithos2/`)

The cue demo follows the show script from speech, fires the sound and slide cues, and speaks Pithos's lines.
The four observer agents read a finished session's transcript and flag one human-AI dynamic each.
Both live in `pithos2/`, together with the show's assets and your `.env`.
See [`pithos2/README.md`](pithos2/README.md) for the setup and run steps.

Quick start, without setup:

```sh
cd pithos2
python -m cuemvp web
```

`pithos2/` is the working codebase. It becomes `pithos/` in a later rename; see Q26 in
[`scratch-docs/design-and-planning/design-decisions.md`](scratch-docs/design-and-planning/design-decisions.md).

## The first runner (frozen)

The `pithos/` package in this folder is where the project started: a show runner without an LLM.
It is kept as it was and no longer developed; the observers moved to `pithos2/`.

### Run the simulated show

This iteration runs without an LLM. From this directory, install the project
and its test dependencies, then run:

```sh
python -m pip install -e ".[test]"
python -m pithos run shows/demo --sim --speed 0
```

`--speed` sets show seconds per real second: `1` (the default) runs in real
time, `0` skips all waiting, and `10` runs ten times faster. Add `--voice` to
read spoken lines aloud with the system text-to-speech voice.

Each beat's goal and every default cue is printed with its speaker, and each
event and deadline decision is written to `show.jsonl`. A run currently
overwrites that log file.

### Enter actor events interactively

Run the show with a text prompt instead of the scripted simulation input:

```sh
python -m pithos run shows/demo --interactive
```

Enter one event per line as `actor_id: text`, using an actor ID from
`show.yaml`, for example:

```text
sales_assistant_1: The audience is ready to begin.
stage_manager: Place the workshop box in the circle.
```

Pasted lines use the same format. Events are timestamped, associated with the
active beat in `show.jsonl`, and processed alongside the beat deadlines and
default cues. Use `--speed` to change the show clock; interactive mode requires
a positive speed. This mode does not use a microphone or speech recognition.

Run the tests with:

```sh
pytest
```
