from __future__ import annotations

from dataclasses import dataclass

from .events import fmt_t


@dataclass
class Entry:
    t: float
    kind: str
    cue_id: str | None = None
    row_idx: int | None = None
    via: str = ""
    score: float | None = None
    detail: str = ""


def format_entry(e: Entry, origin: float = 0.0) -> str:
    stamp = fmt_t(e.t, origin)
    score = f" {e.score:.2f}" if e.score is not None else ""
    if e.kind == "CURSOR":
        return f"{stamp}  {'·':6} {e.detail}  [{e.via}{score}]"
    if e.kind == "SCENE":
        return f"{stamp}  --- {e.detail}"
    return f"{stamp}  {e.kind:6} {e.cue_id or '':5} {e.detail}  [{e.via}{score}]"
