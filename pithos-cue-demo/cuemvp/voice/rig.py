from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..model import Script
from ..paths import VOICE_CACHE
from . import DEFAULT_VOICE
from .devices import resolve
from .keys import deepgram_key
from .mixer import AudioOut
from .speaker import Line, PithosVoice
from .stt import AudioInput, DeepgramListener, FileInput, Heard, MicInput
from .tts import Aura, Cache

SHOW_TERMS = ("Pithos", "Toady", "FaustWorks", "Lindenhaus", "Annja", "Tavistock")
MAX_KEYTERMS = 50


@dataclass(frozen=True)
class VoiceOptions:
    mic: str | None = None
    speaker: str | None = None
    stt_file: Path | None = None
    tts_voice: str = DEFAULT_VOICE
    cache_root: Path = VOICE_CACHE


class VoiceSink(Protocol):
    def heard(self, heard: Heard) -> None: ...

    def stt_status(self, state: str, detail: str) -> None: ...

    def utterance_ended(self) -> None: ...

    def pithos_started(self, line: Line) -> None: ...

    def pithos_ended(self, line: Line, interrupted: bool) -> None: ...

    def voice_error(self, line: Line, reason: str) -> None: ...


def keyterms(script: Script) -> list[str]:
    names = {s for r in script.rows if r.speaker for s in re.split(r"\s*[/,&]\s*", r.speaker)}
    terms = list(SHOW_TERMS) + sorted(n for n in names if n and n not in SHOW_TERMS and len(n) > 2)
    return terms[:MAX_KEYTERMS]


class VoiceRig:
    def __init__(self, options: VoiceOptions, script: Script, sink: VoiceSink):
        key = deepgram_key()
        self.source: AudioInput = FileInput(options.stt_file) if options.stt_file else MicInput(resolve("input", options.mic))
        self.input_label = f"file {self.source.name}" if options.stt_file else self.source.name
        self.out = AudioOut(resolve("output", options.speaker))
        self.voice_name = options.tts_voice
        self.listener = DeepgramListener(key, self.source, sink.heard, sink.stt_status, sink.utterance_ended,
                                         keyterms(script))
        self.voice = PithosVoice(self.out, Aura(key, options.tts_voice), Cache(options.cache_root, options.tts_voice),
                                 sink.pithos_started, sink.pithos_ended, sink.voice_error)

    @property
    def output_label(self) -> str:
        return f"{self.out.name} ({self.out.latency_ms} ms)"

    @property
    def busy(self) -> bool:
        return self.voice.busy

    def listen(self, on: bool) -> None:
        if on:
            self.listener.start()
        else:
            self.listener.stop()

    def say(self, row_idx: int | None, row_text: str) -> bool:
        return self.voice.say(row_idx, row_text)

    def stop(self) -> None:
        self.voice.stop()

    def close(self) -> None:
        self.listener.stop()
        self.out.close()
