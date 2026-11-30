import argparse
import statistics
import time
from pathlib import Path

import httpx
import numpy as np
import sounddevice as sd
from dgkey import deepgram_key

LINES = [
    "Integration in progress. Forty-nine per cent.",
    "Too late. Again.",
    "Update. From today, Toady writes all case notes for the family counselling service. Practitioners only sign them off. The first note is ready. Approval within ninety seconds, otherwise it goes into the system automatically.",
    "Logged. Twelve follow the score. Seven deviate. Deviations documented. Primary task updated: managing risk.",
]
SAMPLE_RATE = 24000


def render(client: httpx.Client, key: str, voice: str, text: str) -> tuple[float, float, bytes]:
    started = time.perf_counter()
    first = None
    chunks = []
    with client.stream(
        "POST",
        "https://api.deepgram.com/v1/speak",
        params={"model": voice, "encoding": "linear16", "sample_rate": SAMPLE_RATE, "container": "none"},
        headers={"Authorization": f"Token {key}"},
        json={"text": text},
    ) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            if first is None:
                first = time.perf_counter() - started
            chunks.append(chunk)
    return first or 0.0, time.perf_counter() - started, b"".join(chunks)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", default="aura-2-thalia-en")
    parser.add_argument("--play", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    key = deepgram_key()
    firsts, totals = [], []
    with httpx.Client(timeout=30) as client:
        render(client, key, args.voice, "Warm up.")
        for index, text in enumerate(LINES):
            first, total, pcm = render(client, key, args.voice, text)
            audio = np.frombuffer(pcm, dtype=np.int16)
            duration = len(audio) / SAMPLE_RATE
            firsts.append(first)
            totals.append(total)
            print(f"line {index + 1}: chars={len(text)} first_byte={first * 1000:.0f}ms full={total * 1000:.0f}ms audio={duration:.1f}s")
            if args.out:
                args.out.mkdir(parents=True, exist_ok=True)
                import soundfile
                soundfile.write(args.out / f"line{index + 1}.wav", audio, SAMPLE_RATE)
            if args.play:
                start = time.perf_counter()
                sd.play(audio, SAMPLE_RATE)
                print(f"  play() returned after {(time.perf_counter() - start) * 1000:.1f}ms")
                sd.wait()
    print(f"first_byte median={statistics.median(firsts) * 1000:.0f}ms max={max(firsts) * 1000:.0f}ms")
    print(f"full median={statistics.median(totals) * 1000:.0f}ms max={max(totals) * 1000:.0f}ms")


if __name__ == "__main__":
    main()
