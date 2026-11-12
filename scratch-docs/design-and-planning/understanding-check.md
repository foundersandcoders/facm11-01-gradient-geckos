# Pithos: understanding check

A self-test on the Pithos plan. It covers [design.md](design.md), [design-decisions.md](design-decisions.md) and [build-plan.md](build-plan.md).

**Why we're building Pithos:** it's a 6-week group project in the Founders and Coders AI/ML apprenticeship, and the point is to learn how **agent harnesses** work. The theatre show is the setting, not the goal. A live show is a hard test for a harness: it runs in real time, takes messy input, has real consequences, and can't stop when the model fails. Most questions below ask how a part of Pithos maps to a general idea about harnesses.

**How to use it:** answer each question out loud or on paper, then click **Answer** to check. Questions marked 💬 are for group discussion and have no single right answer.

**Who's who:**

| Name | What it is | Job |
|---|---|---|
| **Game master** (Pithos) | AI: Claude, called from `gm.py` | The only agent. It reads the context and *decides*, by returning tool calls. It's also the in-world voice the room hears. |
| **Show runner** | Software (deterministic Python, no AI) | The harness's core. It owns the clock, beat deadlines and event queue, calls the game master, and *carries out* its tool calls. |
| **Output adapters** | Software | Play sound, light cues and speech, or just print them in `--sim` mode. |
| **Stage manager** | Person, at the stage manager console | The human in the loop. Can pause, inject, speak, skip a beat, veto actions, and take over if the game master fails. |
| **Actors** | People, using the actor page | Improvise in the room. Their decisions become provisional canon until the game master confirms or overrides them. |
| **Audience** | People | Hear Pithos. The microphone picks up what they say as speech events. |

"Pithos" is also the name of the whole project. In these questions it means the game master's voice.

---

## 1. What a harness is

**Q1.1** What is an "agent harness"? Say what the model does and what the harness does, then name which parts of Pithos are each.

<details><summary>Answer</summary>

The harness is all the code around the model. It decides when to call the model, builds the context it sees, gives it tools, carries out (or refuses) the tool calls, stores state, and handles failure. The model only reads context and proposes actions. In Pithos, the harness is the show runner plus `gm.py`, and Claude is the model.

</details>
</br>

**Q1.2** Pithos makes the LLM "only decide". What does that mean in practice? Which component actually changes the world?

<details><summary>Answer</summary>

The game master returns tool calls such as `speak` or `fire_cue`. The **runner** carries them out, and the game master never touches inputs or outputs directly (build plan, step 4). Keeping decisions apart from execution is a core harness pattern: it gives one place to log, veto, approve or replace every action.

</details>
</br>

**Q1.3** Name the five tools the game master has in the finished scaffold.

<details><summary>Answer</summary>

`speak`, `fire_cue`, `advance_beat`, `record_canon`, `resolve_actor_decision`. The first four arrive in step 4, and `resolve_actor_decision` arrives in step 5.

</details>
</br>

**Q1.4** Why did we choose to write **our own thin loop** on the Messages API instead of using the Claude Agent SDK (Q4)? What would we gain or lose by switching?

<details><summary>Answer</summary>

Our own loop teaches us what a harness does, because we write every part of it: the tool-use loop, the context building, the timeouts. It also gives us full control over timing, which matters in a live show. The SDK would give us ready-made features (built-in tools, context management, subagents) but would hide the mechanics we're here to learn, and it's designed for open-ended tasks rather than calls driven by a clock. The decision is marked "to start, can be revisited".

</details>
</br>

---

## 2. The loop: when the model is called

**Q2.1** What are the two things that trigger a call to the game master?

<details><summary>Answer</summary>

1. A batch of incoming events (speech, actor decisions, stage manager injections).
2. A heartbeat about every 10 seconds of show time, so Pithos can act even when the room is quiet.

</details>

**Q2.2** Many agent loops run "until the model stops calling tools". Pithos doesn't work that way. Why not?

<details><summary>Answer</summary>

In a live show, **time** is in charge, not the model. A deterministic runner owns the clock, the beat deadlines and the event queue (Q11). The model is called at moments the runner chooses, with a hard timeout of about 8 seconds. A loop that waits for the model to finish could stall the show.

</details>

**Q2.3** Why does the runner batch events instead of calling the model once per event?

<details><summary>Answer</summary>

Speech produces many small events. One call per event would multiply cost and delay, and would let calls overlap. Batching gives the model a coherent view of "what just happened" and keeps the number of calls predictable.

</details>

**Q2.4** 💬 How would you choose the heartbeat interval? What goes wrong if it's 1 second? 60 seconds?

<details><summary>Answer</summary>

At 1 second, calls overlap (each one can take several seconds), cost rises, and Pithos may talk too much. At 60 seconds, Pithos goes silent during quiet stretches and may miss a beat's goal before the deadline. 10 seconds is a starting guess, to be measured against real delays in step 8.

</details>

---

## 3. Context: what the model sees

**Q3.1** List what goes into the game master's prompt on every turn.

<details><summary>Answer</summary>

- `world.md` (the world bible)
- the current beat's goal
- the show clock and the time left in the beat
- the canon log
- the latest batch of events

</details>

**Q3.2** Why is the show split into `show.yaml` and `world.md` rather than one file?

<details><summary>Answer</summary>

They have different readers. `show.yaml` is strict data the **runner** parses (beats, deadlines, cues, actors). `world.md` is prose for the **model's prompt** (world, characters, tone). It's the same split as the harness itself: deterministic code reads structure, and the model reads natural language.

</details>

**Q3.3** The canon log is a form of agent **memory**. How does it work, and why do we need it?

<details><summary>Answer</summary>

It's an append-only record of improvised decisions. The game master writes to it with `record_canon` and reads it on every turn. Each call is separate, so without it the model would forget what it had made up and contradict itself, for example by giving a character a different name. The harness decides what survives between calls; the model doesn't remember anything on its own.

</details>

**Q3.4** 💬 A two-hour show will produce a long canon log and a long event history. What happens to the context window, and what could the harness do about it?

<details><summary>Answer</summary>

The prompt grows, so calls get slower and more expensive, and the model may lose track of older facts. Options include sending only recent events, summarising older canon, sending only the canon relevant to the current beat, or using prompt caching for the parts that don't change (`world.md`). This is context management, one of the main jobs of any harness. The plan doesn't solve it yet.

</details>

---

## 4. Tools and execution

**Q4.1** Why can't the game master play a sound file directly?

<details><summary>Answer</summary>

It can only *ask* for one with `fire_cue`. The runner checks and carries out the request through an output adapter. That means the stage manager can veto it, the log records it, and the same tool call works in `--sim` (it prints) and in a real show (it plays).

</details>

**Q4.2** What are the adapter interfaces in `io/base.py` for? Give two things they make possible.

<details><summary>Answer</summary>

They put every input and output behind a common interface. That makes it possible to:

- swap the simulated feed and printed output for real hardware (`--sim` compared with a real run)
- swap Deepgram for local faster-whisper, or pyttsx3 for a cloud voice
- add networked room nodes later (several laptops) without a rewrite

</details>

**Q4.3** When the game master overrides an actor's decision, what *two* tool calls should it make?

<details><summary>Answer</summary>

`resolve_actor_decision(id, override, note)`, and then `speak` to steer the story back in the fiction.

</details>

---

## 5. Failure: the show must go on

**Q5.1** What happens if a game master call times out or returns an error?

<details><summary>Answer</summary>

The failure is logged and the call is skipped. Default cues still fire at each beat's deadline. If the game master is silent for longer than N seconds, an alert appears on the stage manager's console, and the stage manager can take manual control.

</details>

**Q5.2** Why is the runner built and tested **without the LLM** (step 3) before the game master is added (step 4)?

<details><summary>Answer</summary>

So the fallback path is the first thing that works. `test_no_gm.py` proves the show can finish on default cues alone. The model then becomes an improvement on top of a system that already works, rather than a single point of failure.

</details>

**Q5.3** 💬 Is graceful degradation special to theatre? Think of an agent product where the "default cue" equivalent matters.

<details><summary>Answer</summary>

No. A customer support agent that hands over to a human, a coding agent that leaves the repository unchanged when tests fail, a voice assistant with a scripted reply. Any harness doing real work needs to answer "what happens when the model is slow, down or wrong?"

</details>

---

## 6. Humans in the loop

**Q6.1** What can the stage manager do from the console?

<details><summary>Answer</summary>

`pause` and `resume` game master calls (the clock keeps running), `inject <text>` an event, `say <text>` manually, `skip` to the next beat, and `veto` the pending action.

</details>

**Q6.2** What does `--approve` mode do, and what happens if nobody responds?

<details><summary>Answer</summary>

Each `speak` waits for the stage manager to press Enter (approve) or type `n` (veto). If nobody responds in time, it counts as a veto. It's an approval gate on a tool call, the same idea as permission prompts in coding agents.

</details>

**Q6.3** Why does an actor's decision become *provisional* canon instead of canon?

<details><summary>Answer</summary>

So the game master stays the single authority on the story. It confirms or overrides each decision, and anything still provisional at the end of a beat is confirmed automatically. This rule is a **placeholder** (Q20) and may change.

</details>

---

## 7. Observability and testing

**Q7.1** What does the JSONL show log record, and what two uses does it have?

<details><summary>Answer</summary>

Every input and every decision, with a timestamp. It's used for **replay** in tests (`test_replay.py`) and for **post-show review**. This is the harness's trace: without it you can't debug why the agent did something.

</details>

**Q7.2** What is `tests/fake_gm.py`, and why do we need it?

<details><summary>Answer</summary>

It's a scripted stand-in for the game master that returns fixed tool calls. Tests become deterministic, free and fast, and they test the **harness** (the runner, tool execution, logging) separately from the model's judgement.

</details>

**Q7.3** 💬 The fake game master tests the harness. How would you test whether the *real* model makes good decisions?

<details><summary>Answer</summary>

There are several approaches: replay recorded show logs against the real model and review the decisions by hand, write evaluation cases ("given this canon and these events, did it contradict canon? did it move toward the beat goal?"), use a second model as a judge, or run rehearsals. The plan currently only has "a manual `--sim` run with the real API makes sensible decisions", so this is a gap the group could fill.

</details>

---

## 8. Design trade-offs

**Q8.1** Why one game master agent instead of one agent per character (Q12)?

<details><summary>Answer</summary>

A single agent keeps one consistent view of the story and canon, and it's simpler to build, debug and keep within time limits. Several agents would need coordination and shared memory, and they could contradict each other. Multi-agent systems are a harness topic in their own right, but not one this scaffold needs.

</details>

**Q8.2** Why is the default model `claude-sonnet-5-5` rather than the most capable model?

<details><summary>Answer</summary>

A live show needs fast responses. The model ID is in configuration so we can measure the delay and switch. Choosing a model is a harness decision that trades quality against speed and cost.

</details>

**Q8.3** What is the "talking to itself" risk, and how could the harness handle it?

<details><summary>Answer</summary>

The microphone picks up Pithos's own voice, and those transcripts come back in as speech events, creating a feedback loop. Fixes: mute speech input while text-to-speech is playing, or ignore transcripts that match recent output. The harness has to stop the agent from reacting to its own actions.

</details>

**Q8.4** The delay from speech to Pithos replying could be 3 to 8 seconds. Which parts of the pipeline add to it, and where do you measure it?

<details><summary>Answer</summary>

Speech-to-text (Deepgram), waiting for the batch or heartbeat, the model call, and text-to-speech. Measure it in step 8, because it decides how live Pithos can feel.

</details>

**Q8.5** 💬 Which decisions in the log are still open or placeholders? Who in the group owns closing each one?

<details><summary>Answer</summary>

- The full plan in design.md hasn't been explicitly confirmed.
- The actor override rule (Q20) is a placeholder.
- Deepgram (Q16b) was accepted by default and never directly chosen.
- Q7's final wording hasn't been signed off.

Who owns each one is for the group to decide.

</details>

---

## 9. Build order

**Q9.1** Put these steps in build order: real speech input, game master, show format, stage manager console, runner with no LLM, actor page.

<details><summary>Answer</summary>

Show format (1), runner with no LLM (3), game master (4), stage manager console (6), real speech input (8), actor page (9).

</details>

**Q9.2** What command proves the "show must go on" guarantee, and which test checks it?

<details><summary>Answer</summary>

`python -m pithos run shows/demo --sim` with no game master, checked by `test_no_gm.py`.

</details>

**Q9.3** 💬 Six weeks, eleven steps (0 to 10). Which steps are on the critical path for learning about harnesses, and which could be cut if time runs short?

<details><summary>Answer</summary>

There's no single answer. A reasonable split: steps 2 to 6 (log, runner, game master, canon, console) are the harness itself and teach the most. Steps 7 to 9 (real voice, microphone, actor page) make it real but are mostly integration work. Step 10 (replay and rehearsal) is where you learn whether the harness holds up. Discuss it as a group and agree the cut line early.

</details>
