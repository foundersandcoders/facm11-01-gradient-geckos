from __future__ import annotations

import random
from dataclasses import dataclass, field

from .events import DirectorEvent, PithosSpeech, Utterance
from .matcher import speech
from .model import Script

ADLIBS = [
    "I am not sure we can sign that off today", "who is actually responsible for this decision",
    "can we check those numbers again", "that does not sound right to me",
    "I would like to hear what the board thinks", "let us take a step back for a moment",
    "my team would never accept that", "who wrote that note anyway", "come in and sit down please",
    "I think we need more time", "thank you that is helpful", "logged where exactly",
    "the bell rings and we move on I suppose", "honestly I tell the machine more than my boss",
    "what happens to the data afterwards", "I disagree with that completely", "can someone explain the score",
]
SUBS = ["the", "a", "and", "so", "well", "then", "uh", "this", "that", "very"]

NOISE = {
    "clean": {"word_drop": 0.0, "word_sub": 0.0, "typo": 0.0, "line_drop": 0.0, "adlibs": 0},
    "low": {"word_drop": 0.03, "word_sub": 0.03, "typo": 0.02, "line_drop": 0.02, "adlibs": 1},
    "med": {"word_drop": 0.08, "word_sub": 0.08, "typo": 0.05, "line_drop": 0.05, "adlibs": 2},
    "high": {"word_drop": 0.15, "word_sub": 0.15, "typo": 0.10, "line_drop": 0.10, "adlibs": 3},
}


@dataclass
class SimResult:
    events: list
    row_t: dict[int, float]
    director_t: dict[str, float] = field(default_factory=dict)
    skipped: list = field(default_factory=list)


def _typo(w: str, rng: random.Random) -> str:
    if len(w) < 4:
        return w
    i = rng.randrange(1, len(w) - 1)
    return w[:i] + rng.choice("aeiou") + w[i + 1:]


def _degrade(text: str, cfg: dict, rng: random.Random) -> str:
    out = []
    for w in text.split():
        r = rng.random()
        if r < cfg["word_drop"]:
            continue
        if r < cfg["word_drop"] + cfg["word_sub"]:
            out.append(rng.choice(SUBS))
        elif rng.random() < cfg["typo"]:
            out.append(_typo(w, rng))
        else:
            out.append(w)
    return " ".join(out)


def simulate(script: Script, *, noise: str = "low", seed: int = 0, rows: range | None = None,
             asr_delay_s: float = 0.4, wps: float = 2.6, skip_speakers: frozenset = frozenset(),
             pithos_speaks: bool = False) -> SimResult:
    rng = random.Random(seed)
    cfg = NOISE[noise]
    rows = rows or range(len(script.rows))
    events: list = []
    row_t: dict[int, float] = {}
    director_t: dict[str, float] = {}
    skipped: list = []
    t, n = (script.rows[rows.start].planned_t if rows.start > 0 else 0.0), 0
    show_drift, scene = 0.0, None

    def emit(text: str, at: float) -> None:
        nonlocal n
        n += 1
        events.append(Utterance(round(at, 2), text, f"u{n}"))

    def adlibs(until: float) -> None:
        nonlocal t
        while t < until - 4:
            t += rng.uniform(5, 12)
            if t < until:
                emit(rng.choice(ADLIBS), t)

    for idx in rows:
        row = script.rows[idx]
        if row.scene_id != scene:
            scene = row.scene_id
            show_drift = max(-60.0, show_drift + rng.gauss(10, 35))
            if idx != rows.start:
                adlibs(script.scene(scene).start_t + show_drift)
        timer_cues = [script.cues[c] for c in row.cues if script.cues[c].trigger == "timer"]
        if timer_cues:
            c = timer_cues[0]
            ref = script.cues[c.after_cue].row_idx
            adlibs(row_t.get(ref, t) + c.seconds * rng.uniform(0.95, 1.1))
        if row.spoken:
            words = speech(row.text).split()
            end = t + len(words) / wps * rng.uniform(0.85, 1.2)
            if row.speaker in skip_speakers:
                skipped.append((round(t, 2), idx))
            elif pithos_speaks and row.speaker == "Pithos":
                events.append(PithosSpeech(round(t, 2), True, idx, row.text))
                emit(_degrade(" ".join(words), NOISE["med"], rng), (t + end) / 2)
                events.append(PithosSpeech(round(end, 2), False, idx, row.text))
                row_t[idx] = round(end, 2)
            elif rng.random() >= cfg["line_drop"]:
                chunks = [words] if len(words) < 24 or rng.random() > 0.3 else [words[: len(words) // 2], words[len(words) // 2:]]
                for k, ch in enumerate(chunks):
                    emit(_degrade(" ".join(ch), cfg, rng), t + (end - t) * (k + 1) / len(chunks) + asr_delay_s)
                row_t[idx] = round(end + asr_delay_s, 2)
            t = end
            t += rng.uniform(0.4, 2.0)
            if script.scene(row.scene_id).type in ("round", "board") and rng.random() < 0.12:
                for _ in range(cfg["adlibs"]):
                    t += rng.uniform(2, 6)
                    emit(rng.choice(ADLIBS), t)
        for cid in row.cues:
            if script.cues[cid].trigger == "director":
                director_t[cid] = round(max(t, row_t.get(idx, t)) + 1.0 if cid != "SL1" else 0.0, 2)
    for cid, dt in director_t.items():
        events.append(DirectorEvent(dt, cid, "fire"))
    events.sort(key=lambda e: e.t)
    return SimResult(events, row_t, director_t, skipped)
