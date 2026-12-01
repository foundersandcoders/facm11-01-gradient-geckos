# Pithos cue demo

A small demo of what Pithos can do with the script using plain, deterministic code. There is no LLM.
It reads `../assets/` and writes telemetry to `sessions/` only. Python 3.10+. The core uses the
standard library only. The tests need `pytest`. The optional voice mode (see "Voice demo") uses
Deepgram and the packages in `requirements-voice.txt`.

It follows the script from a transcript, moves a cursor through it, and fires the sound and slide
cues when the matching line is heard. Cues are printed and shown in the browser; nothing controls
real equipment.

```sh
cd pithos-cue-demo
python3 -m cuemvp web                       # browser demo at http://127.0.0.1:8765/
python3 -m cuemvp run --noise med --seed 3  # simulated show, printed cue by cue
python3 -m cuemvp run --pithos-speaks       # the system speaks Pithos's lines; its echo is ignored
python3 -m cuemvp run --from anchor_3 --to tagging_in --feed tests/fixtures/pact_missed_time_is_up.jsonl
python3 -m cuemvp build                     # rebuild data/script.json from assets/
python3 -m pytest                           # run the tests
```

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
  `cue.line_detected` and `cue.fired` records. `cue.dropped` is an addition to that schema.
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

Set up once, from `pithos-cue-demo/`:

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-voice.txt   # .venv/bin/python on macOS and Linux
```

Put `DEEPGRAM_API_KEY=...` in `.env` in the repo root. The file is gitignored. The key stays on the server.

```sh
.venv/Scripts/python -m cuemvp devices                          # list WASAPI devices
.venv/Scripts/python -m cuemvp prepare                          # render the 18 fixed Pithos lines into voice-cache/
.venv/Scripts/python -m cuemvp web --voice --mic "Microphone Array"
.venv/Scripts/python -m cuemvp web --voice --stt-file rehearsal.wav   # stream a 16-bit WAV instead of the mic
```

In the browser:

1. Pick the start scene.
2. Tick "Pithos speaks its own lines".
3. Click "Start Deepgram" and read the "Say this next" lines.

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
