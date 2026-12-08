# Pithos (cue demo and observers)

A small demo of what Pithos can do with the script using plain, deterministic code, plus the four
observer agents that read a finished session (see "Run the observers on a session"). The other LLM is
the optional game master (see "Game master (LLM)").

This folder holds everything the demo needs: the code (`cuemvp/`), the show's `assets/`, the observer
codebook and tests (`cuemvp/data/observers/`) and your `.env`. It was `pithos-cue-demo/`; it is called
`pithos2/` for now and becomes `pithos/` in a later rename (see Q26 in
`scratch-docs/design-and-planning/design-decisions.md`).

It writes telemetry to `sessions/` only. Python 3.10+. The browser demo uses the standard library only.
The observers and the game master need `anthropic` and `PyYAML`, the voice mode (see "Voice demo") needs
Deepgram and the `voice` extra, and the tests need `pytest`. See "Install".

It follows the script from a transcript, moves a cursor through it, and fires the sound and slide
cues when the matching line is heard. Cues are printed and shown in the browser; nothing controls
real equipment.

## Run it

There are two ways to run the demo.
The browser demo needs only Python.
The voice demo uses Deepgram for speech to text and Aura-2 for Pithos's voice.

Run every command from the `pithos2/` folder.
On Windows the Python command is `python`.
On macOS and Linux it is `python3`.

The commands use your normal Python. To use a virtual environment instead, create it once in
`pithos2/` and activate it in each new terminal. The commands below then work unchanged:

| Shell | Create once | Activate |
| --- | --- | --- |
| Windows PowerShell | `python -m venv .venv` | `.venv\Scripts\Activate.ps1` |
| Git Bash on Windows | `python -m venv .venv` | `source .venv/Scripts/activate` |
| macOS and Linux | `python3 -m venv .venv` | `source .venv/bin/activate` |

Without activating, write the venv's Python in place of `python`: `.venv\Scripts\python`
(`.venv/Scripts/python` in Git Bash, `.venv/bin/python` on macOS and Linux).

### Install

Install the package once (in your venv, if you use one). The extras add the voice mode and the tests:

```sh
python -m pip install -e ".[voice,test]"   # everything
python -m pip install -e .                 # observers and game master only
```

The browser demo also runs without installing anything.

### Browser demo (no setup)

```sh
cd pithos2
python -m cuemvp web
```

The demo opens in your browser at http://127.0.0.1:8765/.
Use Chrome or Edge, because the microphone button uses the browser's speech recognition.

1. Pick a start scene.
2. Click "Start microphone" and read the performers' lines in "Say this next", or type them and press Enter.
3. To hear Pithos, tick "Pithos speaks its own lines". It uses the browser's voice.
   While the box is unticked, the "Say this next" panel shows a warning on each Pithos line.

Press Ctrl+C in the terminal to stop the server.

### Voice demo (Deepgram)

This mode uses your laptop microphone and speaker.
The server listens and speaks, not the browser.

1. Install the voice packages. You do this once (in your venv, if you use one; see "Install").

   ```powershell
   cd pithos2
   python -m pip install -e ".[voice]"
   ```

2. Add your Deepgram key.
   In the `pithos2/` folder, copy `.env.demo` to `.env`:

   ```sh
   cp .env.demo .env        # Windows PowerShell: Copy-Item .env.demo .env
   ```

   Then fill in `DEEPGRAM_API_KEY=` in `.env`. Add `ANTHROPIC_API_KEY=` too if you will run the observers.
   `.env` is gitignored; `.env.demo` is the template and must never hold real keys.
   The key stays on the server and is never sent to the browser.

3. Render Pithos's fixed lines into the voice cache. You do this once, and again after a script change.

   ```powershell
   python -m cuemvp prepare
   ```

   This renders 18 lines into `voice-cache/` and takes about a minute.
   The 5 templated lines are rendered live during the show.

4. Find your microphone name.

   ```powershell
   python -m cuemvp devices
   ```

   On a laptop the built-in microphone is usually "Microphone Array".
   Without `--mic`, the demo uses the Windows default input, which can be a webcam microphone.

5. Start the demo.

   ```powershell
   python -m cuemvp web --voice --mic "Microphone Array"
   ```

   The terminal prints the microphone and speaker it uses.

6. In the browser:
   1. Pick a start scene.
   2. Click "Start Deepgram".
   3. Read the performers' lines in "Say this next".
      Lines marked "🔊 Pithos speaks this. Do not read it." are spoken by the laptop.
      "Pithos speaks its own lines" is ticked from the start.
      Untick it if you want to read Pithos's lines yourself.

7. Press Ctrl+C in the terminal to stop the server.

To test without speaking, stream a 16-bit WAV file instead of the microphone:

```powershell
python -m cuemvp web --voice --stt-file rehearsal.wav
```

### Game master (LLM)

The game master (`cuemvp/gm.py`, issue #20) is an LLM that runs alongside the deterministic cue engine.
It reads the events on the session's event bus and proposes four actions: `speak` (Pithos says a short
unscripted line), `fire_cue`, `advance_beat` and `record_canon` (remember a story fact for later turns).
The cue engine carries out each proposal or refuses it, and the director always wins: nothing it does
works while the show is paused or stopped, it cannot fire a cue that has fired or been skipped, and it
cannot fire the director's own cues. The script runs by itself whatever the game master does.
Every proposal shows in the log as a `GM` line and in the telemetry as a `gm.*` event.

It is called on each batch of new events and every 10 seconds of show time, from the first line heard.
A call has 8 seconds; a slow or failed call is logged and skipped. After 30 seconds without a good
answer the director gets a note on the console.

1. Install the package once (in your venv, if you use one; see "Install"):

   ```sh
   python -m pip install -e .
   ```

2. Put `ANTHROPIC_API_KEY=` in `.env` in `pithos2/` (see "Voice demo", step 2), or set it in the environment.

3. Add `--gm` to `web` or `run`:

   ```sh
   python -m cuemvp web --gm                                    # browser demo with the game master
   python -m cuemvp web --voice --mic "Microphone Array" --gm   # voice demo with the game master
   python -m cuemvp run --from anchor_3 --to tagging_in --feed tests/fixtures/pact_subsection.jsonl --gm
   ```

The model is `claude-opus-5-5`. Use `--gm-model claude-sonnet-5-5` or set `PITHOS_GM_MODEL` to try another.
Every call costs money. The world description and the goal of each beat (scene) are in
`cuemvp/data/gm_world.md` and `cuemvp/data/gm_beats.json`. The tests use a fake game master
(`tests/fake_gm.py`) and never call the API.

#### Run without the game master

The game master is off unless you add `--gm`. Leave it out and the demo runs with the deterministic cue
engine only, as described in the rest of this README: there are no API calls, and you need neither
`ANTHROPIC_API_KEY` nor the `anthropic` package. `PITHOS_GM_MODEL` does not turn it on; it only picks the
model when `--gm` is given. If the game master misbehaves in a rehearsal or a show, restart without `--gm`.

#### Check that the game master is being used

A `GM` line in the log appears only when the game master proposes something, or when a call fails. Most
calls decide to do nothing, so a quiet log does not mean it is off. The session telemetry records every call:

1. Find the session folder. `run` prints it at the end (`Session written to .../sessions/sim-...`).
   For `web`, it is the newest `live-...` folder in `sessions/`, complete once you stop the server or start
   a new session. To print the newest folder's name:

   ```sh
   ls -t sessions | head -1                                   # macOS, Linux and Git Bash
   (Get-ChildItem sessions | Sort-Object LastWriteTime)[-1].Name  # Windows PowerShell
   ```

2. Print the game master's events from that folder's `telemetry.jsonl`. Each line shows the seconds since
   the session start, the event type and its details:

   ```sh
   python -c "import json,sys; [print(r['t_session_ms']//1000, r['event_type'], r['payload']) for r in map(json.loads, open(sys.argv[1], encoding='utf-8')) if r['event_type'].startswith('gm.')]" sessions/<session>/telemetry.jsonl
   ```

   ```text
   2 gm.decision {'turn': 1, 'reason': 'events', 'model': 'claude-opus-5-5', 'latency_ms': 2140, 'actions': ['record_canon'], 'input_tokens': 1450, 'output_tokens': 96, 'cache_read_input_tokens': 0, 'cache_creation_input_tokens': 1210}
   2 gm.canon_recorded {'fact': 'Techno has fired Junior Techno.', 'index': 1}
   2 gm.action {'tool': 'record_canon', 'args': {...}, 'accepted': True, 'reason': None}
   12 gm.decision {'turn': 2, 'reason': 'events', 'model': 'claude-opus-5-5', 'latency_ms': 1830, 'actions': [], 'input_tokens': 310, 'output_tokens': 41, 'cache_read_input_tokens': 1210, 'cache_creation_input_tokens': 0}
   ```

3. The LLM is in use if there is a `gm.decision` line for each call, with the model's name, token counts
   above zero (`input_tokens`, `output_tokens`) and a `latency_ms` of roughly 1000 to 5000: a real round
   trip to the API. From the second call on, `cache_read_input_tokens` above zero means the prompt cache
   is working. Each `gm.call_failed` line says why
   a call failed in its `detail`, for example `AuthenticationError` for a wrong key or `APIConnectionError`
   for no network. No `gm.` lines at all means the game master was not running: check for `--gm`.

To watch the API requests as they happen, set `ANTHROPIC_LOG=info` before the command
(`$env:ANTHROPIC_LOG="info"` in PowerShell). Requests and tokens also show on the usage page of the
Anthropic Console.

### Other commands

```sh
python -m cuemvp run --noise med --seed 3  # simulated show, printed cue by cue
python -m cuemvp run --pithos-speaks       # the system speaks Pithos's lines; its echo is ignored
python -m cuemvp run --from anchor_3 --to tagging_in --feed tests/fixtures/pact_missed_time_is_up.jsonl
python -m cuemvp build                     # rebuild data/script.json from assets/
python -m cuemvp web --port 8800           # use another port if 8765 is busy
python -m cuemvp observer-transcript       # rewrite the latest session's observer transcript
```

### Run the observers on a session

Every session that recorded something also gets `sessions/<session_id>/observer_transcript.jsonl`
when it ends: the transcript in the form the observer agents (`cuemvp/observers/`) read.
`python -m cuemvp observer-transcript` prints the path of the latest one.
The observers read `ANTHROPIC_API_KEY` from the environment or from `.env` in `pithos2/` (see step 2 above).
Install the package once (see "Install"), then run them. The observers are `A` to `D`:

```sh
python -m cuemvp.observers.window sessions/<session_id>/observer_transcript.jsonl  # what the observer sees
python -m cuemvp.observers.run A sessions/<session_id>/observer_transcript.jsonl   # observer A, real model
```

`cuemvp.observers.run` costs money on every call. Without an answer key it prints the flags and skips the
PASS/FAIL check. Each observer's prompt is built from `cuemvp/data/observers/codebook.yaml` and
`observer_prompt.md` (`python -m cuemvp.observers.prompt A` prints it). To test an observer against a
written case with an answer key:

```sh
python -m cuemvp.observers.run A \
    cuemvp/data/observers/observer_tests/round1_case_notes.jsonl \
    cuemvp/data/observers/observer_tests/round1_case_notes.expected.yaml
```

The director clock, the log and the observer transcript all count from 00:00:00 at the moment the session
starts, so a line's time on an observer card is the time the director saw. A session started at PX12 begins
at 00:00:00, not at the scene's place in the full show.

### Run the tests

```powershell
python -m pytest
```

The voice tests need the `voice` extra: `python -m pip install -e ".[voice,test]"`.
Without them, pytest skips the voice tests and runs the rest.
The unit tests never call Deepgram or open an audio device.

### Troubleshooting

| What you see | What to do |
| --- | --- |
| `could not start: DEEPGRAM_API_KEY is not set` | Add the key to `.env` in `pithos2/` (step 2). |
| `could not start: no input device matches '...'` | The message lists the input devices. Use part of one name with `--mic`. |
| The app asks you to read Pithos's lines | Tick "Pithos speaks its own lines". |
| Pithos does not speak after the line before it | Pithos waits until the room is quiet: 1 s after the last word on Deepgram, or 1.5 s without any text. Check that the cursor reached the row before the Pithos line. If not, read that line again or press Go. |
| "Speech to text" chip shows `reconnecting` | The network to Deepgram dropped. Audio is buffered for up to 20 s while it reconnects. |
| `could not start: port 8765 is in use` | Another demo server is running. Stop it with Ctrl+C in its terminal, or add `--port 8800`. |
| No sound from cue sounds | Cue sounds play in the browser. Check that "play cue sounds" is ticked and the browser tab is not muted. |

## How it works

- **Script as rows.** Every line has an `idx`. Position in the script decides order, never time.
  Time is only used to report drift against the plan.
- **Cue agent** (`cue_agent.py`) fuzzy-matches what was just heard against the next few unspoken
  lines and returns the best match. It never fires anything.
- **Orchestrator** (`orchestrator.py`) moves the cursor, fires each cue at most once, and applies the
  skip rule: slides catch up, sounds are dropped. Timer cues (such as SX15, 180 s after PX15) are
  relative to another cue.
- **Director cues** (such as SX1/SX7 hand bells, or "hall is quiet") are not in the transcript. Click
  a cue badge in the script to fire it by hand.
- **Lost cursor.** After three unmatched utterances it searches further ahead, but only accepts a
  very clean match.
- **Speaking gate.** While Pithos speaks, and for 0.5 s after, heard speech is logged but never
  matched, so Pithos cannot cue itself. When Pithos finishes a line, the cursor moves to that row.
- **Director commands.** Go fires the next pending cue. Skip drops it. Mute stops all sound and
  speech. Pause stops automatic firing; timers that come due wait for Resume. End show stops
  everything. Mark records a behavioural moment, such as `case_note_signed`.
- **Telemetry.** Every run writes `sessions/<session_id>/telemetry.jsonl` in the envelope from
  `assets/telemetry-and-observation-log.md` (schema 0.1), and `transcript.jsonl` with the final
  speech segments. A run never overwrites an earlier session. One `correlation_id` links a cue's
  `cue.line_detected` and `cue.fired` records. `cue.dropped` is an addition to that schema, and so is
  `script.line_matched`, which says which speech segment the cue agent matched to which script row.
- **Observer transcript.** `observer_export.py` turns the telemetry into
  `observer_transcript.jsonl` (`{"t", "source", "location", "scripted", "text"}`). It writes
  final speech as `speech` lines, Pithos's lines as scripted speech, and cues, scene changes,
  markers and pause/resume/mute/stop as `sm` lines. It leaves out speech heard while Pithos was
  speaking, because that is its echo. A segment is marked `scripted` when the cue agent matched it,
  or when at least 80% of its words (and at least 3 words) appear in order in one script line.
  Observers never flag scripted lines. `t` counts from the start of the session.
- **Feeds.** `run --feed` replays a JSONL file of `{"t", "text", "final"}`, `{"t", "director",
  "cue", "marker", "reason"}` and `{"t", "pithos": "start" | "end", "row"}` items. `t` is in
  seconds from the start of the `--from` scene.

## Browser demo

- Speech in: the microphone button uses the browser's speech recognition (Chrome or Edge), or type a
  line. The "Say this next" box shows what to read.
- Speech out: optionally Pithos reads its own scripted lines with the browser voice (nothing is
  generated). Speech heard while it speaks is shown greyed out and ignored by the speaking gate.
- Director: Go, Skip, Mute, Pause/Resume, End show and Mark buttons, next to the cue badges.
- Projection and sound: the real slide PDFs and sound files from `assets/` appear and play on cues.
- Simulated show: plays a noisy version of the script at 1x to 30x so you can watch it run.

Chrome sends microphone audio to Google for transcription, so use rehearsal material only.

## Voice demo

The server listens and speaks.
The laptop microphone goes to Deepgram nova-3 speech to text.
Pithos's lines come out of the laptop speaker in an Aura-2 voice.

```mermaid
flowchart LR
    MIC[Laptop mic] --> DG[Deepgram nova-3] -- "text, lag" --> HUB[Hub] --> ENG[Cue engine]
    HUB -- "next row is Pithos and the room is quiet" --> V[Pithos voice]
    V -- cached line --> OUT[One 48 kHz output stream] --> SPK[Laptop speaker]
    V -- templated line --> AURA[Aura-2 stream] --> OUT
    OUT -- "real start and end" --> ENG
    MUTE[Mute / End show] --> OUT
```

To set it up and run it, see "Voice demo (Deepgram)" under "Run it".

The header shows two chips.
"Speech to text" shows the connection state and the delay of the last final result.
"Pithos voice" shows when Pithos speaks and how fast the line started.

How it behaves:

- Pithos speaks a line when the cursor reaches the row before it, and the room is quiet.
  Quiet means a Deepgram `UtteranceEnd` (1 s without words) or 1.5 s without any text.
- The 18 fixed lines play from `voice-cache/`. They start in under 10 ms.
- The 5 templated lines (rows 69, 128, 185, 225 and 277) stream live from Aura-2. They start in about 150 to 350 ms.
  Their slots use demo values: Name "Pithos", role "practitioner", numbers "Twelve, Seven, Three, Two".
  An "(Or:)" line plays the first option.
- The speaking gate opens and closes with the real audio.
  Speech heard while Pithos speaks is shown as ignored.
- Mute and End show stop the audio on the next 10 ms block.
- If Deepgram drops, the listener buffers up to 20 s of audio and reconnects.
  The director sees a note.
- Cue sounds and slides still play in the browser.
- `asr.segment` records `source` and `stt_lag_ms`.
  `pithos.utterance` records `tts_ms` and `cache_hit`.

The unit tests use fakes for Deepgram, the websocket and the audio devices.
`tests/conftest.py` fails any test that opens a connection outside localhost.

## Layout

```
cuemvp/
  model.py          script, rows, cues
  build_script.py   assets/ script -> data/script.json
  matcher.py        text normalising and fuzzy score
  cue_agent.py      proposes where we are in the script
  twin.py           cursor, fired and dropped cues, drift
  orchestrator.py   fires cues, applies skip rules, timers, the speaking gate and director commands
  bus.py            telemetry envelope on every record
  telemetry.py      session folder with telemetry.jsonl and transcript.jsonl
  observer_export.py  telemetry.jsonl -> observer_transcript.jsonl for the observer agents
  session.py        clock, one live run and offline runs
  feed.py           JSONL feed of speech, director commands and Pithos speech
  sim.py            noisy transcript generator
  server/           HTTP and event stream for the browser
  web/              index.html, style.css, app.js
  voice/            Deepgram listener, Aura-2 client and cache, mixer, Pithos voice, devices
tests/              pytest suite; fixtures/ replays PX12, PX17 and PX18
```

## Known limits

- Very short cue lines ("Time is up.") are matched less reliably. The director's Go recovers them.
- One room microphone: every speech segment has `zone_id` `room`.
- The simulator replays the script with typos; real speech wanders more.
- If the speaker jumps ahead, skipped sound cues are dropped.
- Timer cues can fire before the director's line if the room runs long.
- English script only.
