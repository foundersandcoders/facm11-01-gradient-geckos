# Pithos: design decision log

Every question from the design interview on 2026-11-10, with the options offered, the recommendation, and what was decided. The resulting plan is in [design.md](design.md).

Status labels:

- **Decided:** the user chose an answer.
- **Accepted by default:** the user didn't answer, so the recommendation stands until someone objects.
- **Placeholder:** a temporary rule that can be changed later.
- **Changed:** a later answer replaced this decision.

## Round 1: foundations

### Q1. What "the room" means

Options:

- (a) A physical venue with a real audience and real equipment
- (b) A physical venue, with a simulated room in the scaffold and real hardware later
- (c) A virtual or text-based experience

Recommended: (b)

Decision: **(b)**. Status: Decided.

### Q2. What the game master controls

Options:

- (a) Cueing human actors
- (b) Speaking to the audience with a text-to-speech voice
- (c) Technical cues (lights, sound, doors, props)
- (d) A mix of these

Recommended: (a) and (c), with voice later

Decision: **(d), all three**. Status: Changed. Q18 later merged cueing actors and speaking into one audible voice.

### Q3. How the game master perceives the room

Options:

- (a) An operator logs events
- (b) Sensors and triggers
- (c) Live audio transcription and camera vision
- (d) Actors report back

Recommended: (a) and (b)

Decision: **(c), audio and vision**. Status: Decided. Q9 later deferred vision.

### Q4. Build our own harness, or use an existing one

Options:

- (a) Our own thin loop on the Claude Messages API using tool use
- (b) The Claude Agent SDK

Recommended: (a)

Decision: **(a) to start**. The user wasn't sure, so this can be revisited. Status: Decided.

### Q5. Language

Options: Python or TypeScript

Recommended: Python

Decision: **Python**. Status: Decided.

### Q6. How scripted the show is

Options:

- (a) A fixed script with branches
- (b) A world bible plus goals, with improvisation
- (c) A hybrid: required beats with improvisation between them

Recommended: (c)

Decision: **(c)**. Status: Decided.

### Q7. What a finished scaffold is

The recommendation was one command that runs a simulated show with tool stubs, logging and a smoke test.

Decision: **it must be able to run in the real world**, not only in simulation. The final definition is in [design.md](design.md). Status: Decided, but the user hasn't explicitly signed off the final wording.

## Round 2: inputs, timing and structure

### Q8. What a speech input looks like

The recommendation was transcript events `{t, speaker, location, text}`, with real speech-to-text plugged in later.

Decision: the user asked which speech-to-text library to use, which led to Q16 and Q16b. **Text transcript events**. Status: Accepted by default.

### Q9. Vision in the scaffold

Options: build it now, or define the event type and stub it

Recommended: define and stub it

Decision: **vision is later**. Status: Decided.

### Q10. What "decisions made during improv" means

The recommendation was an append-only canon log of the game master's improvised choices.

Decision: **actors may also make decisions, and the game master can override them**. This led to Q19 and Q20. Status: Decided.

### Q11. Timing

The recommendation was a deterministic runner that owns time, with the LLM called per batch of events plus a heartbeat.

Decision: **a deterministic program owns the clock**. Status: Decided.

### Q12. One game master agent or many

Options:

- (a) One game master
- (b) A game master plus one agent per character

Recommended: (a)

Decision: **(a)**. Status: Decided.

### Q13. Human override

The recommendation was a stage manager console that can pause, veto, inject events and take manual control.

Decision: **yes, this is likely needed**. Status: Decided.

### Q14. Logging and replay

The recommendation was one timestamped JSONL log that can be replayed.

Decision: **yes**. Status: Decided.

### Q15. How a show is written

The recommendation was `show.yaml` plus `world.md`.

Decision: the user asked "why YAML and Markdown?" The answer: YAML is strict structure the runner parses, and Markdown is prose for the prompt. This was settled in Q22.

## Round 3: real-world concerns

### Q16. Where audience audio may go

Options:

- (a) It stays at the venue (local speech-to-text)
- (b) Cloud speech-to-text, with consent

Recommended: (a)

Decision: **we will get consent**, so cloud is allowed. Status: Decided.

### Q16b. Which speech-to-text engine first

Options:

- Deepgram streaming (cloud): low latency, identifies speakers, paid
- RealtimeSTT with faster-whisper (local): free, needs a GPU

Recommended: Deepgram first, one microphone channel per actor, behind a swappable interface

Decision: not answered. **Deepgram**. Status: Accepted by default.

### Q17. The venue's equipment

The recommendation was adapter interfaces plus one OSC adapter, which covers QLab.

Decision: the first answer was blank. The user then chose **laptops, using their microphones and webcams**, and confirmed it. OSC is deferred. Status: Decided.

### Q18. How actors receive cues

Options:

- (a) A text cue on a phone web page
- (b) Text-to-speech into an in-ear monitor
- (c) Both

Recommended: (a)

Decision: **a speaker everyone can hear**. The game master is an audible in-world character called **Pithos** and uses one `speak` tool. Status: Decided.

### Q19. How actors report their own decisions

Options:

- (a) Tap or text on an actor page
- (b) Inferred from their speech
- (c) Both

Recommended: (c), building (a) first

Decision: **(c)**. Status: Decided.

### Q20. What an override means

Options:

- (a) A corrective cue that steers the story back
- (b) The decision is ignored and not recorded as canon

Recommended: provisional canon, which the game master confirms or overrides with a correction

Decision: first "not sure yet", then **yes to the recommendation as a placeholder**. Status: Placeholder.

### Q21. When the game master fails

The recommendation was that the runner fires required beats with default cues, the stage manager takes over, and the show can always be finished without the LLM.

Decision: **the show runner takes over and the show must go on**. Status: Decided.

### Q22. Show file format

Options:

- (a) `show.yaml` plus `world.md`
- (b) One Markdown file per beat, with YAML frontmatter

Recommended: (a)

Decision: **(a) is possible**. Status: Decided.

## Round 4: voice and laptops

### Q23. The game master's voice

Options:

- (a) Operating system voices (pyttsx3)
- (b) A cloud voice (ElevenLabs or OpenAI)
- (c) A local neural voice (Piper)

Recommended: (a) now, (b) later

Decision: **(a)**. Status: Decided.

### Q24. How many laptops

Options: one laptop, or several

Recommended: one

Decision: **it can be more than one laptop**. Status: Changed. Q24b replaced this with one laptop first.

## Round 5: multiple laptops

### Q24b. How several laptops connect

The recommendation was to build a central laptop plus room nodes over websocket from day one.

Decision: **start with one laptop. Several laptops are a stretch goal.** Status: Decided.

### Q24c. Which room hears what

The recommendation was for `speak` and `fire_cue` to take a target room.

Decision: deferred along with the multi-laptop stretch goal. Status: Deferred.

## Round 6: two codebases

Decided on 2026-12-01 in issue #27, after a review of both projects.

### Q25. What happens to `pithos/` and `pithos-cue-demo/`

There were two Python projects: the `pithos/` show runner (build plan steps 0–3, plus the observers) and `pithos-cue-demo/` (the cue engine, voice and browser app). Each had its own `pyproject.toml`, event format and logs.

Options:

- (a) Merge them into a new "pithos V2" folder
- (b) Make one depend on the other
- (c) Use the cue demo as the show runner, keep the observers in `pithos/`, and connect them with a small exporter

Recommended: (c). Starting a third folder two weeks before the show was too risky, and the observers only need a transcript file, not the show runner.

Decision: **(c)**. Status: Decided, then partly reversed on 2026-12-08 by Q26: the observers moved into the cue demo.

- The cue demo is the show runner for the 15 Dec demo. It already runs the full English script and has the director controls and replay.
- The `pithos/` runner (`runner.py`, `show.py`, `io/`, `shows/demo`) is frozen but not deleted. It stays useful in the talk as "where we started".
- `pithos/` keeps the observers.
- The bridge is an exporter, built in PR #30: every cue-demo session writes `sessions/<id>/observer_transcript.jsonl` in the format the observers read, with the cast's lines marked `scripted`.
- Time is shown as `00:00:00`, counting from the start of the session, in the cue demo's log, the director clock and the observer window. This way, line references on the observer cards match what the audience saw.
- Keys: both projects read their keys from the repo-root `.env` (`DEEPGRAM_API_KEY` for the cue demo, `ANTHROPIC_API_KEY` for the observers). `.env.demo` is the empty template.
- Packaging is deferred. We keep two `pyproject.toml` files and two `tests/` folders. Whether the cue demo imports the observers or runs them as a subprocess is still open (see #7).
- On-stage timing and cost of the observers are not a priority. They stay on Opus 5.5.
- A live LLM goes into the live cue path: the game master (#20) runs during the show, inside the cue demo, not in `pithos/runner.py`. So the canon log (#21) and the actor page (#23) stay in scope, and the console (#22) keeps `--approve`.

## Round 7: one codebase for the observers

Decided on 2026-12-08 by the whole team, in a grilling session while mobbing. This reverses part of Q25.

### Q26. Do the observers move into the cue demo?

Q25 kept the observers in `pithos/` and only connected them to the cue demo through a transcript file, mainly because a big move was too risky two weeks before the 15 Dec show. The demo is now being rescheduled, and the team puts completeness and correctness before the date. Keeping the observers in a second package meant two copies of the key loading and the time format, two dependency sets, and a test that had to reach into the other folder.

Decision: **move the observers into the cue demo, in one folder.** Status: Decided.

- `pithos-cue-demo/` is renamed `pithos2/`. That is its name for now; it becomes `pithos/` in a later rename.
- The package stays `cuemvp`, so imports and `python -m cuemvp …` do not change. It is installable: `pithos2/pyproject.toml` names it `cuemvp` (not `pithos`, which the frozen runner's `pyproject.toml` already uses), needs Python 3.10+, and depends on `PyYAML` and `anthropic`, with `voice` and `test` extras in place of `requirements-voice.txt` and `requirements-gm.txt`.
- The observers are `cuemvp/observers/` (`window`, `prompt`, `check`, `run`); their codebook, prompt template and test cases are `cuemvp/data/observers/`. `cuemvp/observer_export.py` stays where it is. The old `pithos/observer_*.py` and their tests are deleted, with no shim.
- One copy of each shared helper: `cuemvp/env.py` reads keys for the voice mode, the game master and the observers, and the observer window formats time with `cuemvp.events.fmt_t`.
- `pithos2/` holds everything the demo needs: `assets/`, `.env.demo` and `.env` moved into it. Everyone moves their local `.env` from the repo root to `pithos2/.env`.
- The first runner (`pithos/` without the observers, `shows/demo/`, the root `tests/` and the root `pyproject.toml`) stays frozen and unchanged. Renaming `cuemvp` and the folder to `pithos` waits until it is retired.
- This settles import versus subprocess for #7: the cue demo can import the observers.
- The move changes no behaviour. Saving observer results per session is a separate issue.

## Still open

- The user hasn't explicitly confirmed the full plan in [design.md](design.md).
- The actor-override rule (Q20) is a placeholder.
- The choice of Deepgram (Q16b) was never directly answered.
- How the game master (#20) connects to the cue demo, and whether Q21 ("the show runner takes over") still holds now that the cue demo is the show runner. The open questions are on #20.
