# pithos
A game master that runs the room, not the screen

## Run the simulated show

This first iteration runs without an LLM or audio hardware. From this directory,
install the project and its test dependencies, then run:

```sh
python -m pip install -e ".[test]"
python -m pithos run shows/demo --sim
```

The simulation advances through the event and beat-deadline timestamps without
waiting in real time. Default speech cues are printed, and each event and
deadline decision is written to `show.jsonl`. A run currently overwrites that
log file.

Run the tests with:

```sh
pytest
```
