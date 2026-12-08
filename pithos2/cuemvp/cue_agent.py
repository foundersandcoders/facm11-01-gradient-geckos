from __future__ import annotations

from dataclasses import dataclass

from .events import Utterance
from .matcher import norm, row_pattern, similarity
from .model import Script
from .twin import Twin


@dataclass(frozen=True)
class Match:
    idx: int
    score: float
    threshold: float = 0.0
    matched_text: str = ""


class CueAgent:
    def __init__(self, script: Script, *, high: float = 0.80, margin_floor: float = 0.76, margin: float = 0.12,
                 window: int = 6, dist_penalty: float = 0.02, lost_after: int = 3, wide_window: int = 60,
                 wide_floor: float = 0.85):
        self.script = script
        self.high, self.margin_floor, self.margin = high, margin_floor, margin
        self.window, self.dist_penalty = window, dist_penalty
        self.lost_after, self.wide_window, self.wide_floor = lost_after, wide_window, wide_floor
        self.last_note = ""
        self.committed: list[str] = []
        self.interim: list[str] = []
        self.misses = 0
        self.patterns: dict[int, str] = {}

    def pattern(self, idx: int) -> str:
        if idx not in self.patterns:
            self.patterns[idx] = row_pattern(self.script.rows[idx])
        return self.patterns[idx]

    def reset_stream(self) -> None:
        self.committed, self.interim = [], []
        self.misses = 0

    def observe(self, utt: Utterance, twin: Twin) -> Match | None:
        words = norm(utt.text).split()
        if utt.final:
            self.committed, self.interim = (self.committed + words)[-60:], []
        else:
            self.interim = words
        stream = " ".join(self.committed + self.interim)

        lost = self.misses >= self.lost_after
        scored = []
        for dist, idx in twin.armed(self.wide_window if lost else self.window):
            raw = similarity(self.pattern(idx), stream)
            if dist > self.window:
                eff = raw if raw >= self.wide_floor else 0.0
            else:
                eff = raw - self.dist_penalty * (dist - 1)
            scored.append((eff, -dist, idx))
        if not scored:
            self.misses += 1
            self.last_note = "end of script"
            return None

        scored.sort(reverse=True)
        score, _, idx = scored[0]
        runner_up = scored[1][0] if len(scored) > 1 else 0.0
        if score >= self.high or (score >= self.margin_floor and score - runner_up >= self.margin):
            self.misses = 0
            self.last_note = ""
            threshold = self.high if score >= self.high else self.margin_floor
            heard = " ".join(stream.split()[-len(self.pattern(idx).split()):])
            return Match(idx, round(score, 3), threshold, heard)

        self.misses += 1
        self.last_note = f"no match: best candidate idx {idx} scored {score:.2f}"
        if lost:
            self.last_note += " (searching wider)"
        return None
