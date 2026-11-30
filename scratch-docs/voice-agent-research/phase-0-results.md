# Deepgram voice stack: phase 0 spike results

Measurements from three throwaway spikes, run on 23 November 2026.
They test the voice stack for Pithos: Deepgram nova-3 streaming speech to text, and Deepgram Aura-2 text to speech, in English.
The next plan decides how this stack connects to the cue engine in `pithos-cue-demo/`.

## The stack

| Part | Choice |
| --- | --- |
| Speech to text | Deepgram nova-3, streaming over a websocket, with interim results |
| Text to speech | Deepgram Aura-2, voice `aura-2-thalia-en`, over HTTP |
| Client | Direct calls with `websockets` and `httpx`, not `deepgram-sdk` |
| Audio on Windows | `sounddevice` with WASAPI |

Check the reconnect behaviour of the current `deepgram-sdk` before the live adapter is built.

## How to run the spikes

The scripts are in `scripts/spikes/`.

1. Put `DEEPGRAM_API_KEY=...` in `.env` in the repo root. The file is gitignored. `dgkey.py` also reads a file that has a UTF-8 byte order mark.
2. Install the dependencies: `python -m pip install -r scripts/spikes/requirements.txt`.
3. Run each spike from `scripts/spikes/`:

| Spike | Command | What it measures |
| --- | --- | --- |
| Aura-2 | `python tts_spike.py --play --out clips` | Time to first byte and full render time for 4 Pithos lines |
| Speech to text | `python stt_spike.py --seconds 60` | Delay from the end of speech to a cue line detection, for 6 cue lines |
| Echo | `python echo_spike.py clips/line1.wav clips/line2.wav` | Whether Deepgram transcribes Pithos's own voice from the speaker |

## Test setup

One Windows laptop.
The microphone was the built-in Intel Smart Sound array.
The output was the built-in Realtek speakers.
One person read the lines at close range.

## Results

| Measure | Result | Effect |
| --- | --- | --- |
| Aura-2 time to first byte | Median 138 ms, max 146 ms, 4 lines | A live Pithos line can start in about 150 ms if playback streams while Aura-2 renders |
| Aura-2 full render | 0.6 s for 1.7 s of audio, 4.2 s for 14.9 s of audio | Do not wait for the full render before playback |
| WASAPI output latency with an open stream | 22 ms | Cached lines and sounds start in under 50 ms |
| `sd.play()` with a new stream for each sound | 234 ms | Keep one output stream open for the whole show |
| WASAPI sample rate | 48 kHz only | Render Aura-2 at 48 kHz, or resample |
| End of speech to a full-line interim transcript | 146 to 490 ms, 3 lines | Inside the 1.5 s cue target from the telemetry doc |
| Cue lines detected | 6 of 6 | |
| Echo: Pithos lines transcribed with the microphone open | 0 words, 4 lines | The laptop microphone cancels echo in hardware. This does not apply to a room microphone with a PA speaker. |

## Findings for the next plan

- **Score the whole tail of the cue line.** The spike matcher used `partial_ratio` and fired on "You bring your", before "own material". The cue agent in `pithos-cue-demo` scores the whole tail, and a test checks that "Time is" does not fire SX18.
- **Accept small transcription errors.** Deepgram heard "You're fired" as "You're fine" in one interim result.
- **Keep one open output stream.** Mix sound cues and Pithos speech into it, so that Mute stops all audio at once.
- **Keep the speaking gate.** The cue engine now ignores speech that it hears while Pithos speaks and for 0.5 s after. Repeat the echo test with the show microphone and PA speaker before the first rehearsal.
- **Use the harness clock for timing.** Do not use Deepgram's `start` and `duration`. They run on the audio clock of the stream, which started about 1.4 s after the local clock.
