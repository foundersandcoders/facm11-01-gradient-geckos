# Pithos: design plan

An LLM game master called **Pithos** runs an immersive theatre show in a physical room. Pithos is an **audible in-world character**: actors and audience hear the same voice, and it directs the show through the fiction.

Status: agreed in a design interview on 2026-11-10. Nothing has been built yet.

## Architecture

```mermaid
flowchart LR
    subgraph Inputs
        MIC[Laptop mic] --> STT[Speech-to-text<br/>Deepgram / faster-whisper]
        AP[Actor page]
        SM[Stage manager console]
        CLK[Clock / heartbeat ~10s]
    end

    STT --> EV
    AP --> EV
    SM --> EV
    CLK --> EV
    EV["Events<br/>{t, source, location, text}"] --> RUN

    RUN[Show runner<br/>clock, beat deadlines,<br/>event queue, cue execution]
    RUN -- "batched events + heartbeat" --> GM[Game master LLM<br/>decides only]
    GM -- "tool calls: speak, fire_cue, advance_beat,<br/>record_canon, resolve_actor_decision" --> RUN

    SHOW[(show.yaml<br/>world.md)] --> RUN
    CANON[(Canon log)] <--> GM

    RUN --> TTS[speak: pyttsx3<br/>laptop speaker]
    RUN --> SFX[fire_cue: local<br/>sound files]
    RUN --> LOG[(JSONL show log)]

    RUN -. "GM slow, down or wrong:<br/>fire scripted default cues at deadlines" .-> SFX
    SM -. "pause GM, veto cue,<br/>manual control" .-> RUN
```

- **Python**, with **our own thin agent loop** on the Claude Messages API using tool use. We can switch to the Claude Agent SDK later if needed.
- A **deterministic show runner** owns the clock, the beat deadlines, the event queue and cue execution.
- **The LLM game master only decides.** The runner calls it when events arrive (in batches) and on a heartbeat about every 10 seconds of show time.
- **One game master agent.** There are no per-character agents.
- **The show must go on.** If the game master is slow, unavailable or wrong, the runner fires the required beats at their deadlines using scripted default cues, and the stage manager takes over.

## The show

```mermaid
flowchart LR
    S([Show start]) --> B1[Required beat 1<br/>deadline]
    B1 --> I1{{Improvisation<br/>GM + actors}}
    I1 --> B2[Required beat 2<br/>deadline]
    B2 --> I2{{Improvisation<br/>GM + actors}}
    I2 --> B3[Required beat N<br/>deadline]
    B3 --> E([Show end])
    I1 -. "beat deadline reached:<br/>runner fires it anyway" .-> B2
    I2 -. "beat deadline reached:<br/>runner fires it anyway" .-> B3
```

- **Hybrid structure:** required beats, with improvisation between them.
- **Show files:**
  - `show.yaml` holds the structure: beats, deadlines, cues and actors. The runner parses it, so it must be strict data.
  - `world.md` holds the world bible: prose about the world, characters and tone that goes into the prompt.
- **Canon log:** an append-only record of improvised decisions. The game master reads it every turn and writes to it with the `record_canon` tool.
- **Actor decisions** become *provisional* canon:
  - Actors enter them by tapping a button or typing on an actor page. The speech feed picks up the rest.
  - The game master confirms each one, or overrides it and steers the story back by voice.
  - This rule is a placeholder and can be revised later.

## Inputs

- **Speech:** the laptop microphone feeds a speech-to-text engine that can be swapped. **Deepgram streaming** is the first choice and local faster-whisper (RealtimeSTT) is the alternative. Audience consent is obtained at ticketing.
- **Events:** every input reaches the runner as `{t, source, location, text}`. Sources are speech, actor decisions, stage manager injections and the clock.
- **Vision:** later, through the webcam, as a text-description event.

## Outputs

- `speak` uses **operating system text-to-speech (pyttsx3)** on the laptop speaker. A cloud voice can replace it later.
- `fire_cue` plays local sound files.
- Show control over OSC (for example QLab) and lighting are deferred.

## Operations

- A **stage manager console** can:
  - pause the game master
  - veto a cue
  - inject an event
  - take manual control
- An optional "approve before speaking" mode for the game master's voice.
- One **timestamped JSONL show log** records every input and every decision. It can be replayed for tests and post-show review.

## Scope

- **One laptop.**
- **Stretch goal:** several laptops. One laptop runs the runner and the game master, and the others are room nodes connected over websocket. `speak` would then take a target room.
- For now there is no `room` parameter and no networking. Inputs and outputs sit behind adapter interfaces, so a network node can be added later without a rewrite.

## What a finished scaffold is

- `python -m pithos run shows/demo` runs a real show on the laptop, with microphone input and voice output.
- `--sim` swaps in a scripted event feed and outputs that only print.
- Tools available to the game master:
  - `speak`
  - `fire_cue`
  - `advance_beat`
  - `record_canon`
  - `resolve_actor_decision`
- The show log is written and can be replayed.
- A smoke test runs the simulated show from start to finish.
- A second test stops the game master partway through the show and checks that the show still completes.

## Deliberately deferred

- Vision
- The final policy for overriding actor decisions
- A cloud text-to-speech voice
- OSC and lighting control
- Several laptops

## Needed before building

- A Claude API key
- A Deepgram API key
- A check that pyttsx3 and microphone capture work on the target laptop
