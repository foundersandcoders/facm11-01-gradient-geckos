# Pithos: build plan

This plan builds the system described in [design.md](design.md) in eleven steps (0 to 10). It assumes the plan in that document is confirmed.

Every step finishes with something you can run, and an earlier step never depends on a later one.

The order is deliberate. The show runner is built and tested **without the LLM** (step 3) before the game master is added (step 4). That proves "the show must go on" from the start, because the fallback path is the first thing that works.

## Code layout

```
pithos/
  pyproject.toml            dependencies and the `pithos` entry point
  pithos/
    __init__.py
    __main__.py             command line: `run <show> [--sim] [--approve]`, `replay <log>`
    show.py                 load and validate show.yaml and world.md
    events.py               the Event dataclass {t, source, location, text}
    log.py                  write the JSONL show log; read it back for replay
    state.py                current beat, canon log, provisional actor decisions
    runner.py               clock, beat deadlines, default cues, heartbeat, executes tool calls
    gm.py                   prompt building, Claude tool-use loop, tool schemas
    console.py              stage manager commands: pause, resume, veto, inject, say, skip
    actor_page.py           small web page where actors tap or type a decision
    io/
      base.py               Input and Output interfaces (Protocol classes)
      sim.py                scripted event feed in; output that only prints
      tts.py                speak through pyttsx3
      sound.py              play cue sound files
      mic_deepgram.py       laptop microphone to Deepgram streaming to speech events
  shows/
    demo/
      show.yaml             beats, deadlines, default cues, actors
      world.md              world bible, characters, the voice of Pithos
      sounds/               .wav cue files
      sim_events.jsonl      scripted audience and actor events for --sim
  tests/
    fake_gm.py              a scripted stand-in for the game master, so tests are deterministic
    test_show.py            the demo show loads; bad shows are rejected
    test_no_gm.py           the show completes with the game master switched off
    test_smoke.py           a simulated show with the fake game master, from start to finish
    test_replay.py          replaying a log reproduces the same decisions
```

That's about 15 source files. Anything not on this list (multiple laptops, vision, OSC) waits until it's needed.

## Dependencies

| Package | Why |
|---|---|
| `anthropic` | the game master's LLM calls |
| `pyyaml` | reads show.yaml |
| `pyttsx3` | the operating system's text-to-speech voice |
| `sounddevice`, `soundfile` | microphone capture and cue playback on any operating system |
| `deepgram-sdk` | streaming speech-to-text |
| `pytest` | tests (development only) |

The actor page uses the Python standard library (`http.server`), so it needs no web framework. Actors only *send* decisions; Pithos's cues come through the speaker, so the page doesn't need live push.

## Concurrency model

The runner is one `asyncio` loop. Anything that blocks runs in a thread, so the clock never stalls:

- the game master call (`AsyncAnthropic`, with a timeout)
- text-to-speech (`pyttsx3` blocks)
- microphone capture

## Tracing

The show log records *why* Pithos did something, not only *what* it did. There is no separate trace system. Every line in the log has a `kind` field:

| `kind` | What it records | Added in |
|---|---|---|
| `event` | every input event | step 2 |
| `beat_change` | from and to, and the reason: `deadline`, `gm` or `sm` | step 3 |
| `default_cue` | a cue fired because its deadline passed | step 3 |
| `gm_call` | trigger (`events` or `heartbeat`), model, the changing parts of the prompt, a hash of `world.md`, the raw tool calls returned, tokens, time taken, and `ok`, `timeout` or `error` | step 4 |
| `tool` | each tool call and its outcome: `executed`, `vetoed` or `dropped` | step 4 (vetoes from step 6) |
| `alert` | for example, the game master has been silent too long | step 4 |
| `sm` | each stage manager command | step 6 |
| `latency` | time from a final transcript to Pithos starting to speak | step 8 |

`world.md` is logged as a hash, not in full, so the log stays small. The full file is in the show folder.

The runner also prints one short line per log entry to the console, so the stage manager can watch it work live. Use `jq` or `grep` on the JSONL file to inspect it afterwards.

## Steps

### Step 0: Skeleton

- Add `pyproject.toml`, the package folder and `__main__.py`, with a `run` command that only prints "loaded".
- **Done when:** `python -m pithos run shows/demo` runs, and `pytest` runs (with no tests yet).

### Step 1: Show format

- Write `show.py` to load `show.yaml` into dataclasses (Show, Beat, Cue, Actor) and read `world.md` as text.
- Validate at load time:
  - each beat has an id and a deadline
  - default cues point to real sound files
  - deadlines are in increasing order
- Write the demo show: three or four beats, two actors, a handful of sounds.
- **Done when:** `test_show.py` passes, and a broken show.yaml produces a clear error message.

Example `show.yaml`:

```yaml
title: Demo
actors: [host, stranger]
beats:
  - id: arrival
    required: true
    deadline: 120          # seconds of show time; the runner forces the beat forward after this
    goal: Welcome the guests and establish the house.
    default_cues:
      - {speak: "Welcome. The house has been expecting you."}
      - {sound: door_creak.wav}
  - id: the_letter
    required: true
    deadline: 420
    goal: The stranger reveals the letter.
    default_cues:
      - {speak: "Someone here is carrying a letter that is not theirs."}
```

### Step 2: Events and the show log

- Write `events.py`, which holds the Event dataclass. Every input becomes one of these, with source `speech`, `actor`, `sm` (stage manager) or `clock`.
- Write `log.py`, which appends each event and each decision as one JSON line with a timestamp and a `kind` (see [Tracing](#tracing)). A `read_log()` function reads the file back for replay.
- **Done when:** a unit check shows that writing events and reading them back gives the same events.

### Step 3: The show runner, with no LLM

- Write `runner.py`: the show clock, the current beat, and a queue of incoming events.
- When a beat's deadline passes, the runner fires that beat's default cues and moves to the next beat.
- Write `io/base.py` and `io/sim.py`. The sim input reads `sim_events.jsonl` on the show clock; the sim output prints what it would say or play.
- Write `state.py`: current beat and canon log (actor decisions come in step 5).
- **Done when:** `python -m pithos run shows/demo --sim` plays the whole show on default cues alone, and `test_no_gm.py` passes. **This is the "show must go on" guarantee.**

### Step 4: The game master

- Write `gm.py`. On each turn the prompt contains:
  - `world.md`
  - the current beat's goal
  - the show clock and the time left in the beat
  - the canon log
  - the latest batch of events
- Tools:
  - `speak(text)`
  - `fire_cue(sound)`
  - `advance_beat()`
  - `record_canon(fact)`
- The game master returns tool calls, and the **runner** executes them. The game master never touches inputs or outputs directly.
- The runner calls the game master when a batch of events arrives, and on a heartbeat every 10 seconds of show time.
  - Each call has a hard timeout of about 8 seconds.
  - A call that times out or fails is logged and skipped, and default cues still fire on schedule.
  - If the game master is silent for longer than N seconds, an alert appears on the console.
- Put the model ID in configuration. The default is `claude-sonnet-5-5`, because the response has to be fast in a live show. Measure the delay here and switch models if needed.
- Write `tests/fake_gm.py`, which returns scripted tool calls, so tests don't call the API.
- **Done when:** `test_smoke.py` passes with the fake game master, and a manual `--sim` run with the real API makes sensible decisions.

### Step 5: Canon and actor decisions

- An event with `source: actor` becomes a *provisional* canon entry.
- New tool: `resolve_actor_decision(id, confirm | override, note)`. If the game master overrides a decision, it should also call `speak` to steer the story back.
- Anything still provisional when the beat ends is confirmed automatically. This is a placeholder rule (see Q20 in [design-decisions.md](design-decisions.md)).
- **Done when:** a smoke test covers one confirmed actor decision and one overridden one.

### Step 6: Stage manager console

- Write `console.py`. It reads commands typed into the terminal:

| Command | Effect |
|---|---|
| `pause`, `resume` | stop or restart game master calls (the clock keeps running) |
| `inject <text>` | add an event |
| `say <text>` | speak something manually |
| `skip` | move to the next beat |
| `veto` | cancel the pending action |

- `--approve` mode: each `speak` waits for the stage manager to press Enter (approve) or type `n` (veto). It times out to a veto.
- **Done when:** you can pause, inject and skip during a `--sim` run, and everything you do appears in the log.

### Step 7: Real outputs

- Write `io/tts.py` (pyttsx3) and `io/sound.py` (sounddevice and soundfile).
- `run` without `--sim` uses these real outputs.
- **Done when:** the demo show speaks and plays sounds through the laptop speaker, still using the sim event feed for input.

### Step 8: Real speech input

- Write `io/mic_deepgram.py`: the laptop microphone streams to Deepgram, and each final transcript becomes a `speech` event.
- The API keys come from the `ANTHROPIC_API_KEY` and `DEEPGRAM_API_KEY` environment variables and are never stored in the repo.
- **Done when:** someone talking to the laptop produces speech events and Pithos responds out loud.

### Step 9: Actor page

- Write `actor_page.py`: a standard-library web server on the local network that serves one page per actor. The page has a few decision buttons and a text box, and each submission becomes an `actor` event.
- **Done when:** an actor's phone on the same Wi-Fi can submit a decision and Pithos reacts to it.

### Step 10: Rehearsal and replay

- `python -m pithos replay <log>` feeds a recorded show back through the runner. Add `test_replay.py`.
- Run a full rehearsal on one laptop with real microphone, speaker, actor page and console, then review the log afterwards.
- **Done when:** a real rehearsal has been run, and its log can be replayed.

## Stretch goals, after step 10

1. **Several laptops:** split the system into one central laptop (runner and game master) and room nodes connected by websocket. Add a `room` argument to `speak` and `fire_cue`. The adapter interfaces in `io/base.py` are where this plugs in.
2. **Vision:** the webcam produces scene descriptions as `vision` events.
3. **Cloud voice:** a second `tts` adapter, for example ElevenLabs.
4. **OSC and lighting:** an `io/osc.py` adapter for QLab and lighting consoles.
5. **In-ear actor cues**, for private direction that the audience doesn't hear.

## Risks to check early

- **Latency:** the delay from speech to text to the game master to speech out may be 3 to 8 seconds. Measure it in step 8, because it decides how "live" Pithos can feel.
- **pyttsx3 on Windows:** it can hang when run from a thread. If that happens, use a separate process instead.
- **Talking to itself:** the microphone will pick up Pithos's own voice. The fix is to mute speech input while text-to-speech is playing, or to ignore transcripts that match recent output.
