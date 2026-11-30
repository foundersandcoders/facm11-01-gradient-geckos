import argparse
import asyncio
import json
import re
import time
from dataclasses import dataclass, field

import numpy as np
import sounddevice as sd
import websockets
from dgkey import deepgram_key
from rapidfuzz import fuzz

SAMPLE_RATE = 16000
BLOCK_MS = 40
SILENCE_TO_END_MS = 300
CUE_LINES = [
    "You bring your own material.",
    "We say: integration. Prompt, prompt!",
    "Who wrote that? Who was listening?",
    "I am still the human at the wheel.",
    "A number. A number. And who is looking?",
    "Shut your gob, Junior. You're fired.",
]
TAIL_WORDS = 6
THRESHOLD = 85


def normalise(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


@dataclass
class Timeline:
    started: float = field(default_factory=time.perf_counter)
    speech: list[list[float]] = field(default_factory=list)
    detections: list[tuple[str, float, str, int]] = field(default_factory=list)

    def now_ms(self) -> float:
        return (time.perf_counter() - self.started) * 1000


class EnergyGate:
    def __init__(self, timeline: Timeline):
        self.timeline = timeline
        self.noise: list[float] = []
        self.threshold: float | None = None
        self.in_speech = False
        self.silent_ms = 0.0

    def feed(self, block: np.ndarray, at_ms: float) -> None:
        rms = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
        if self.threshold is None:
            self.noise.append(rms)
            if len(self.noise) * BLOCK_MS >= 1000:
                self.threshold = max(np.median(self.noise) * 4, 200.0)
                print(f"[{at_ms:7.0f}] noise floor {np.median(self.noise):.0f}, speech threshold {self.threshold:.0f}. Speak now.")
            return
        if rms > self.threshold:
            if not self.in_speech:
                self.in_speech = True
                self.timeline.speech.append([at_ms - BLOCK_MS, at_ms])
            self.timeline.speech[-1][1] = at_ms
            self.silent_ms = 0.0
        elif self.in_speech:
            self.silent_ms += BLOCK_MS
            if self.silent_ms >= SILENCE_TO_END_MS:
                self.in_speech = False


class Matcher:
    def __init__(self, timeline: Timeline):
        self.timeline = timeline
        self.committed: list[str] = []
        self.fired: set[int] = set()
        self.tails = [normalise(line)[-TAIL_WORDS:] for line in CUE_LINES]

    def on_transcript(self, text: str, is_final: bool, at_ms: float) -> None:
        words = self.committed + normalise(text)
        if is_final:
            self.committed = words[-60:]
        for index, tail in enumerate(self.tails):
            if index in self.fired:
                continue
            window = " ".join(words[-(len(tail) + 4):])
            score = fuzz.partial_ratio(" ".join(tail), window)
            if score >= THRESHOLD:
                self.fired.add(index)
                kind = "final" if is_final else "interim"
                self.timeline.detections.append((CUE_LINES[index], at_ms, kind, int(score)))
                print(f"[{at_ms:7.0f}] DETECTED cue {index + 1} on {kind} (score {score:.0f}): {CUE_LINES[index]}")


async def run(seconds: float, endpointing: int) -> Timeline:
    key = deepgram_key()
    timeline = Timeline()
    gate = EnergyGate(timeline)
    matcher = Matcher(timeline)
    loop = asyncio.get_running_loop()
    blocks: asyncio.Queue[tuple[bytes, float]] = asyncio.Queue()

    def on_audio(indata, frames, time_info, status) -> None:
        at_ms = timeline.now_ms()
        data = indata[:, 0].copy()
        loop.call_soon_threadsafe(blocks.put_nowait, (data.tobytes(), at_ms))
        loop.call_soon_threadsafe(gate.feed, data, at_ms)

    url = (
        "wss://api.deepgram.com/v1/listen?model=nova-3&language=en&encoding=linear16"
        f"&sample_rate={SAMPLE_RATE}&channels=1&interim_results=true&endpointing={endpointing}"
        "&punctuate=true&vad_events=true"
    )
    async with websockets.connect(url, additional_headers={"Authorization": f"Token {key}"}) as socket:
        async def send() -> None:
            deadline = time.perf_counter() + seconds
            while time.perf_counter() < deadline:
                try:
                    data, _ = await asyncio.wait_for(blocks.get(), timeout=0.5)
                except TimeoutError:
                    continue
                await socket.send(data)
            await socket.send(json.dumps({"type": "CloseStream"}))

        async def receive() -> None:
            async for raw in socket:
                at_ms = timeline.now_ms()
                message = json.loads(raw)
                if message.get("type") != "Results":
                    continue
                alternative = message["channel"]["alternatives"][0]
                text = alternative.get("transcript", "")
                if not text:
                    continue
                is_final = bool(message.get("is_final"))
                audio_end_ms = (message["start"] + message["duration"]) * 1000
                label = "FINAL  " if is_final else "interim"
                print(f"[{at_ms:7.0f}] {label} audio_end={audio_end_ms:7.0f} {text}")
                matcher.on_transcript(text, is_final, at_ms)

        with sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=SAMPLE_RATE * BLOCK_MS // 1000,
            callback=on_audio,
        ):
            await asyncio.gather(send(), receive())
    return timeline


def report(timeline: Timeline) -> None:
    print("\nSpeech segments (local energy gate, ms):")
    for start, end in timeline.speech:
        print(f"  {start:7.0f} to {end:7.0f}")
    print("\nCue detection latency, from the local end of speech:")
    latencies = []
    for line, at_ms, kind, score in timeline.detections:
        segment = next((s for s in reversed(timeline.speech) if s[0] <= at_ms), None)
        if segment is None:
            continue
        latency = at_ms - segment[1]
        latencies.append(latency)
        print(f"  {latency:6.0f} ms  ({kind}, score {score})  {line}")
    missed = [line for index, line in enumerate(CUE_LINES) if line not in {d[0] for d in timeline.detections}]
    if latencies:
        ordered = sorted(latencies)
        print(f"\n  median {ordered[len(ordered) // 2]:.0f} ms, max {ordered[-1]:.0f} ms, detected {len(latencies)} of {len(CUE_LINES)}")
    for line in missed:
        print(f"  MISSED: {line}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--endpointing", type=int, default=300)
    args = parser.parse_args()
    print("Stay silent for 1 second, then read these lines with a pause between them:")
    for index, line in enumerate(CUE_LINES, start=1):
        print(f"  {index}. {line}")
    timeline = asyncio.run(run(args.seconds, args.endpointing))
    report(timeline)


if __name__ == "__main__":
    main()
