from __future__ import annotations

from dataclasses import dataclass, field

from .model import Script


@dataclass
class Twin:
    script: Script
    cursor: int = -1
    fired: dict[str, float] = field(default_factory=dict)
    dropped: set[str] = field(default_factory=set)
    row_t: dict[int, float] = field(default_factory=dict)

    def is_pending(self, cue_id: str) -> bool:
        return cue_id not in self.fired and cue_id not in self.dropped

    def armed(self, k: int) -> list[tuple[int, int]]:
        out = []
        for row in self.script.rows[self.cursor + 1:]:
            if row.spoken:
                out.append((len(out) + 1, row.idx))
                if len(out) == k:
                    break
        return out

    def advance(self, idx: int, t: float) -> list[str]:
        skipped = [c for r in self.script.rows[self.cursor + 1:idx] for c in r.cues if self.is_pending(c)]
        self.cursor = idx
        self.row_t[idx] = t
        return skipped

    def drift(self, idx: int) -> float | None:
        if idx not in self.row_t:
            return None
        return self.row_t[idx] - self.script.rows[idx].planned_t
