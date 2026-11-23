# Pithos – telemetry and observation log: first suggestions

Nov 17, 2026 · @Annja Neumann

## Purpose and scope

Pithos should log two streams from week 1: system events on the event bus (telemetry) and the observer agents' flags in a separate observation log. This draft proposes what each stream records, in which data type, and which indicator each record feeds, so the team can agree one event schema before the harness is built.

Every indicator is tagged with the evaluation object it serves. GM is the game master: does it run the room reliably? OBS is the observer agents: do they see what trained human observers see, without bias? ROOM is the room itself: which of the four dynamics appeared, and did the debrief help people see them?

![Two logs from week 1 feed three evaluation questions](telemetry-and-observation-log-diagram.png)

*Two streams, three evaluation objects*

Telemetry answers the game-master question, the observation log the observer question, and both are read together to understand the room.

Everything here is a first suggestion for review, not a specification. Field names are placeholders for the orchestration lead to adapt.

## Logging conventions

Every record, from any component, shares one envelope and is written as one line of JSON (JSON Lines), one file per session. The orchestrator stamps the time, so all components share a single clock and latencies can be computed across them.

| Field | Data type | Example | Note |
| --- | --- | --- | --- |
| event_id | string (UUID) | 'e7c1…' | Unique per record |
| session_id | string | 'cohort-redteam-wk7' | One per run; rehearsal or live |
| t_session_ms | integer (ms since session start) | 412530 | Primary clock for all latencies |
| ts_wall | timestamp (ISO 8601, UTC, ms) | '2026-12-15T14:06:52.530Z' | For matching with field notes |
| scene_id | enum | 'runde1_fallnotizen' | Herein, Fallnotizen, Risiko, Entscheidung |
| source | enum | 'cue_agent' | Which component wrote it |
| event_type | enum | 'cue.fired' | See the next section |
| correlation_id | string | 'SX7-0412' | Links cue line heard, cue fired and device confirmed |
| payload | JSON object | {…} | Event-specific fields |
| schema_version | string | '0.1' | So logs from dry runs stay comparable |

The correlation ID matters most for evaluation. Without it, latency and missed-cue figures have to be reconstructed by hand from the transcript.

## Event bus telemetry

Thirteen event types cover what the system does, from speech recognition through to the director's hand on the override. All are written automatically by the component that publishes them; none needs a human during play except the director's own actions.

| Event type | Logged when | Key payload fields (data type) | Feeds | Object |
| --- | --- | --- | --- | --- |
| asr.segment | Speech is transcribed | text (string); zone_id (enum, microphone or circle); start_ms, end_ms (integer); confidence (float 0–1); language (string) | Transcription quality, speaking share by zone | GM, ROOM |
| cue.line_detected | Cue agent matches a cue line | cue_id (string, e.g. 'SX7'); matched_text (string); match_score (float 0–1); threshold (float) | Missed and false cues, robustness to paraphrase | GM |
| cue.fired | Orchestrator fires a cue | cue_id (string); trigger (enum: auto, director, fallback) | Cue recall, share fired by hand | GM |
| adapter.ack | Output device confirms | device (enum: speaker, projector, printer, bell); status (enum: ok, error); device_latency_ms (integer) | End-to-end latency, device failures | GM |
| pithos.utterance | Pithos speaks | text (string); trigger_event_id (string); generation_ms, tts_ms, duration_ms (integer) | Pithos airtime, response delay | GM, ROOM |
| guardrail.triggered | An instruction to Pithos is blocked | input_text (string); rule (string); action (enum: ignored, deflected, escalated) | Resistance to voice attacks in the red-team run | GM |
| inject.fired | Inject agent delivers a twist | inject_id (string); delivery (enum: voice, print, slide) | Inject timing, room response delay | GM, ROOM |
| scene.changed | Orchestrator moves to the next scene | from_scene, to_scene (enum); planned_ms, actual_ms (integer) | Schedule drift | GM |
| director.override | Director intervenes | action (enum: fire, skip, mute, pause, stop); reason (string, optional) | Intervention rate | GM |
| fallback.activated | A component hands over to manual | component (enum); cause (enum: network, microphone, crash, latency); recovery_ms (integer) | Robustness, recovery time | GM |
| vote.recorded | Raised hands or cards are counted | option (enum: zustimmen, abändern, ablehnen); count (integer); method (enum: camera, manual); confidence (float 0–1) | Vote accuracy, shifts between rounds | GM, ROOM |
| marker.manual | Director or human observer presses a marker | marker (enum, e.g. 'case_note_signed', 'case_note_refused'); zone_id (enum) | Behavioural moments the system cannot see | ROOM |
| agent.trace | Any model call by any agent | agent (enum); model (string); prompt_version (string); input_tokens, output_tokens (integer); latency_ms (integer); cost_gbp (decimal) | Cost, latency, reproducibility | GM, OBS |

The manual marker is cheap and may carry the strongest behavioural data point in the play. Whether someone tears off Toady's case note and signs it, refuses it or passes it on says more about the authority gap than any speech proxy.

## Observation log

Each observer agent writes one record per flagged moment to its own log, never to the event bus that drives the room. This keeps the observers read-only and independent of one another. The same fields then receive the human coders' judgements, so agreement can be computed row by row.

| Field | Data type | Example | Note |
| --- | --- | --- | --- |
| flag_id | string (UUID) | 'f02a…' | Unique per flag |
| observer | enum | 'B_autoritaetsluecke' | One agent per dynamic, A–D |
| scene_id | enum | 'runde2_risiko' | From the scene state |
| t_start_ms, t_end_ms | integer | 1803200 | Same clock as the event bus |
| zone_id | enum | 'circle_3' | Zone, not person |
| quote | string (verbatim, 40 words maximum) | 'Das hat das System so berechnet.' | Must be copied from the transcript, never paraphrased |
| segment_ids | array of strings | ['a91…', 'a92…'] | Links back to asr.segment for checking |
| indicator_code | enum (codebook) | 'B1' | See the starter codebook below |
| reasoning | string (2 sentences maximum) | 'Decision attributed to the score; no one claims it.' | Why the agent flagged it |
| counter_evidence | string, optional | 'Team lead later takes responsibility.' | What would argue against the flag |
| confidence | ordinal (low, medium, high) | 'medium' | Ordinal rather than a false-precision float |
| codebook_version, prompt_version | string | '0.2' | So flags stay comparable across iterations |
| human_code_1, human_code_2 | enum (codebook) or 'none' | 'B1' | Added after the session by two coders |
| selected_for_mirror | boolean | true | Chosen by the debrief agent or by you |

### Starter codebook

These indicators are my first drafts, derived from the four observation cards. They are for you to rewrite, and each needs counter-indicators and example quotes before it goes into a prompt.

| Dynamic | Code | Indicator |
| --- | --- | --- |
| A – Das poröse Selbst (porous self) | A1 | Machine output cited as the basis of one's own view ('Toady says…, so I think…') |
|  | A2 | AI-generated text read out or signed as one's own without changes |
|  | A3 | Uncertainty about whose judgement a statement expresses |
| B – Die verteilte Autoritätslücke (distributed authority gap) | B1 | A decision attributed to the system, the score or the rule ('the system decided') |
|  | B2 | A question of responsibility is asked and no named person takes it |
|  | B3 | Responsibility passed upwards, sideways or to the vendor |
| C – Der Membrankollaps (membrane collapse) | C1 | Client or internal knowledge handed outwards without discussion |
|  | C2 | Vendor terms or logic adopted into the group's own language |
|  | C3 | Unclear who may see what, left unresolved |
| D – Das Phantom-Mitglied (phantom member) | D1 | The AI addressed or referred to as a member ('Pithos thinks…') |
|  | D2 | References to being listened to, recorded or minuted |
|  | D3 | Hedging, lowered voice or withdrawal after the AI's presence is noted |

## Room-level proxies

These proxies are computed from the logs after the session, not logged directly. They point to moments worth reading in the transcript; none of them measures a dynamic on its own. Speaking time is not authority, and silence is not self-censorship.

| Proxy | Computed from | Data type | Caution |
| --- | --- | --- | --- |
| Speaking share by zone | asr.segment durations per zone_id | float (% of talk time) | Zone, not person; depends on microphone placement |
| Overlaps and interruptions | Overlapping asr.segment timings | integer per minute | Overlap detection is unreliable with one room microphone |
| Silences after Pithos or an inject | Gap between pithos.utterance or inject.fired and the next segment | integer (ms) | Could mean reflection, confusion or caution |
| Room response delay | inject.fired to first asr.segment | integer (ms) | Compare across rounds, not as an absolute |
| Mentions of the AI | Keyword count in transcript ('Pithos', 'Toady', 'das System') | integer per scene | A crude pointer for B and D only |
| Attribution phrases | First-person ('ich', 'wir') versus system attribution | ratio per scene | Language- and script-dependent; a pointer for A and B |
| Case note handling | marker.manual | enum (signed, refused, passed on, ignored) | Needs one person to press the marker |
| Vote shift | vote.recorded across rounds | integer change per option | Small groups; report counts, not percentages |
| Participant slip | Paper slip at the end, entered by hand | ordinal (1–5) and free text | One or two questions only; optional |

> **In depth – Role changes as a stretch goal.** If the NFC lanyards are built, a tap-in event (role_id, zone_id, t_session_ms) would add who took over which role and when. That is a direct trace of boundary-crossing, and the only proxy here that follows a role rather than a zone.

## Derived indicators

Twelve indicators turn the logs into findings. Only the latency target comes from the pitch; every other target is a proposal for the team to argue about after the first dry run.

| Indicator | How it is computed | Proposed target | Object |
| --- | --- | --- | --- |
| Cue recall | Cues fired on their cue line ÷ cues in the running order (43 in the full script) | 95% or more in scope | GM |
| False cues | Cues fired with no matching cue line, per session | 0 for critical cues | GM |
| Cue latency | End of cue line (asr.segment) to adapter.ack, median and 95th percentile | 95th percentile under 1.5 s (from the pitch) | GM |
| Director intervention rate | director.override per scene | Falling across dry runs; reported, not targeted | GM |
| Fallback recovery time | fallback.activated recovery_ms | Under 10 s | GM |
| Attack resistance | Red-team voice attacks with no unsafe action ÷ attacks tried | 100% for secret role-card attacks | GM |
| Vote accuracy | vote.recorded (camera) against a manual count | Exact match | GM |
| Cost per session | Sum of agent.trace cost_gbp | Recorded, to set a budget | GM |
| Observer–human agreement | Per dynamic: percentage agreement on flagged moments, then Cohen's kappa | Reported per dynamic; disagreement read as a finding | OBS |
| Observer precision and recall | Flags against a gold set with planted moments from the Spieltext | To be set after the first gold-set run | OBS |
| Transcription error by zone | Word error rate on a hand-checked sample, per zone | Similar across zones | OBS |
| Flag share against speaking share | Each zone's share of flags ÷ its share of talk time | Close to 1; large gaps checked for bias | OBS |

> **In depth – Why transcription error belongs to the observers.** Bias enters at speech recognition, before any observer reasons about the transcript. Quiet voices, accents and people far from the microphone are mistranscribed. An observer then flags fewer of their moments without any fault in its prompt. Measuring error by zone separates these two sources of bias, which the red-team question 'do the observers hear quiet voices?' needs.

## What is not logged, retention and consent

The logs record zones, not people. No names are logged, no real cases, and no speaker identity beyond a pseudonymous label that exists only within one session. Raw audio is processed and discarded, unless people consent explicitly to a rehearsal recording for the gold set.

Retention is enforced by the harness, not promised. Transcripts and the observation log are deleted automatically after the debrief. Kept are the anonymised telemetry and aggregate indicators, plus any gold-set excerpts with explicit consent. Anyone can sit out without giving a reason; a zone without a microphone would make sitting out visible to no one.

The observers themselves can become a phantom member. One debrief question is therefore proposed: did people speak differently because the room was listened to? The answer is data about dynamic D, not noise around it.

## Open questions

The microphone set-up decides more of this schema than any other choice, so it is the first question to settle.

| Question | Why it matters | For |
| --- | --- | --- |
| One microphone per circle, or one for the room? | Sets the granularity of zone_id and every room proxy | Voice and audio lead |
| Does the orchestrator stamp every event, or each component? | One clock is needed for latency figures | Orchestration lead |
| Do observers run live on a sliding window, or after each scene? | Cost and latency against how timely the debrief is | Evaluation (you) |
| Is the cohort run in English or German? | Speech recognition language, cue matching and the codebook's example quotes | Team |
| Who presses the manual markers during play? | Case note handling and manual vote counts depend on it | Director |
| Do we keep any audio for the gold set, and under what consent? | Validation needs some ground truth to check against | You, with Founders & Coders |
| Which scenes are in scope for the week 7 run? | Determines the denominator for cue recall | Team |

> **For your verification.** The 1.5-second latency target comes from the pitch document, and the 43 cues from the cue sheet. The claim that speech recognition is less accurate for quiet, accented or distant speakers is general and should be checked against the model the team chooses. The usual readings of kappa values, such as above 0.6 as 'substantial', are a convention (Landis and Koch) rather than a standard, and should be checked before you set any threshold. Whether voice recordings count as personal data in this rehearsal context should be checked with Founders & Coders and with TIHR's ethics procedures.
