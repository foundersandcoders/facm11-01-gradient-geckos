import argparse
import asyncio
import json
import re
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import websockets
from dgkey import deepgram_key

MIC_RATE = 16000
BLOCK = MIC_RATE * 40 // 1000


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).split()


def wasapi_output() -> int:
    for index, device in enumerate(sd.query_devices()):
        if device["max_output_channels"] > 0 and sd.query_hostapis(device["hostapi"])["name"] == "Windows WASAPI":
            return index
    raise SystemExit("no WASAPI output device")


async def run(clips: list[Path], gap: float) -> None:
    key = deepgram_key()
    loop = asyncio.get_running_loop()
    started = time.perf_counter()
    now_ms = lambda: (time.perf_counter() - started) * 1000
    blocks: asyncio.Queue[bytes] = asyncio.Queue()
    playing: list[tuple[float, float, Path]] = []
    heard: list[tuple[float, str]] = []

    def on_audio(indata, frames, time_info, status) -> None:
        loop.call_soon_threadsafe(blocks.put_nowait, indata[:, 0].tobytes())

    url = (
        "wss://api.deepgram.com/v1/listen?model=nova-3&language=en&encoding=linear16"
        f"&sample_rate={MIC_RATE}&channels=1&interim_results=false&endpointing=300&punctuate=true"
    )
    output = wasapi_output()
    async with websockets.connect(url, additional_headers={"Authorization": f"Token {key}"}) as socket:
        done = asyncio.Event()

        async def send() -> None:
            while not done.is_set() or not blocks.empty():
                try:
                    await socket.send(await asyncio.wait_for(blocks.get(), timeout=0.5))
                except TimeoutError:
                    continue
            await socket.send(json.dumps({"type": "CloseStream"}))

        async def receive() -> None:
            async for raw in socket:
                message = json.loads(raw)
                if message.get("type") == "Results" and message.get("is_final"):
                    text = message["channel"]["alternatives"][0].get("transcript", "")
                    if text:
                        heard.append((now_ms(), text))
                        print(f"[{now_ms():7.0f}] heard: {text}")

        async def play() -> None:
            await asyncio.sleep(1.5)
            for clip in clips:
                audio, rate = sf.read(clip, dtype="int16")
                if rate != 48000:
                    audio = np.repeat(audio, 48000 // rate)
                start = now_ms()
                print(f"[{start:7.0f}] playing {clip.name}")
                await asyncio.to_thread(sd.play, audio, 48000, device=output)
                await asyncio.to_thread(sd.wait)
                playing.append((start, now_ms(), clip))
                await asyncio.sleep(gap)
            await asyncio.sleep(2)
            done.set()

        with sd.InputStream(samplerate=MIC_RATE, channels=1, dtype="int16", blocksize=BLOCK, callback=on_audio):
            await asyncio.gather(send(), receive(), play())

    heard_words = [word for _, text in heard for word in words(text)]
    print(f"\nPlayed {len(playing)} clips. Transcribed {len(heard)} segments, {len(heard_words)} words while the room was otherwise silent.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("clips", type=Path, nargs="+")
    parser.add_argument("--gap", type=float, default=1.5)
    args = parser.parse_args()
    asyncio.run(run(args.clips, args.gap))


if __name__ == "__main__":
    main()
