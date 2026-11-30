# Pithos cue demo

A small demo of what Pithos can do with the script using plain, deterministic code. There is no LLM
and no external service. It reads `../assets/` and changes nothing else. Python 3.10+, standard
library only.

It follows the script from a transcript, moves a cursor through it, and fires the sound and slide
cues when the matching line is heard. Cues are printed and shown in the browser; nothing controls
real equipment.

```sh
cd pithos-cue-demo
python3 -m cuemvp web                       # browser demo at http://127.0.0.1:8765/
python3 -m cuemvp run --noise med --seed 3  # simulated show, printed cue by cue
python3 -m cuemvp build                     # rebuild data/script.json from assets/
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

## Browser demo

- Speech in: the microphone button uses the browser's speech recognition (Chrome or Edge), or type a
  line. The "Say this next" box shows what to read.
- Speech out: optionally Pithos reads its own scripted lines with the browser voice (nothing is
  generated). The microphone is muted only while it speaks.
- Projection and sound: the real slide PDFs and sound files from `assets/` appear and play on cues.
- Simulated show: plays a noisy version of the script at 1x to 30x so you can watch it run.

Chrome sends microphone audio to Google for transcription, so use rehearsal material only.

## Layout

```
cuemvp/
  model.py          script, rows, cues
  build_script.py   assets/ script -> data/script.json
  matcher.py        text normalising and fuzzy score
  cue_agent.py      proposes where we are in the script
  twin.py           cursor, fired and dropped cues, drift
  orchestrator.py   fires cues, applies skip rules and timers
  session.py        clock and one live run
  sim.py            noisy transcript generator
  server/           HTTP and event stream for the browser
  web/              index.html, style.css, app.js
```

## Known limits

- Very short cue lines ("Time is up.") are matched less reliably.
- The simulator replays the script with typos; real speech wanders more.
- If the speaker jumps ahead, skipped sound cues are dropped.
- Timer cues can fire before the director's line if the room runs long.
- English script only.
