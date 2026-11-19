# pithos
A game master that runs the room, not the screen

## Run the simulated show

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

Run the tests with:

```sh
pytest
```
