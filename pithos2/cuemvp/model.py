from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .paths import DATA


@dataclass
class Row:
    idx: int
    scene_id: str
    speaker: str | None
    text: str
    spoken: bool
    planned_t: float
    cues: list[str] = field(default_factory=list)


@dataclass
class Cue:
    id: str
    kind: str
    trigger: str
    operator: str
    on_skip: str
    file: str | None = None
    slide: int | None = None
    after_cue: str | None = None
    seconds: float | None = None
    desc: str = ""
    row_idx: int = -1


@dataclass
class Scene:
    scene_id: str
    start_t: float
    minutes: float
    type: str


@dataclass
class Script:
    rows: list[Row]
    cues: dict[str, Cue]
    scenes: list[Scene]

    def scene(self, scene_id: str) -> Scene:
        return next(s for s in self.scenes if s.scene_id == scene_id)

    def first_row(self, scene_id: str) -> int:
        return next(r.idx for r in self.rows if r.scene_id == scene_id)

    def first_spoken(self, from_idx: int = 0) -> int:
        return next(r.idx for r in self.rows[from_idx:] if r.spoken)


def load_script(path: Path | None = None) -> Script:
    raw = json.loads((path or DATA / "script.json").read_text(encoding="utf-8"))
    return Script(
        [Row(**r) for r in raw["rows"]],
        {c["id"]: Cue(**c) for c in raw["cues"]},
        [Scene(**s) for s in raw["scenes"]],
    )
