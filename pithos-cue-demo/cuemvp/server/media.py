from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from ..model import Script
from ..paths import ASSETS

PROJECTIONS = ASSETS / "Insert_Human_Here_Projection_Cues_PX"


def index_media(script: Script) -> dict[str, str]:
    out = {}
    for cue in script.cues.values():
        hit = None
        if cue.kind == "sound" and cue.file and cue.operator != "human":
            hit = next(iter(ASSETS.glob(f"{cue.file}.*")), None)
        elif cue.kind == "slide":
            n = 0 if cue.id == "SL1" else int(cue.id[2:])
            hit = next(iter(sorted(PROJECTIONS.glob(f"PX{n:02d}_*"))), None)
        if hit:
            out[cue.id] = "/assets/" + quote(hit.relative_to(ASSETS).as_posix())
    return out


def cue_info(script: Script, media: dict[str, str], cue_id: str) -> dict:
    cue = script.cues[cue_id]
    url = media.get(cue_id)
    return {"id": cue.id, "kind": cue.kind, "file": cue.file, "slide": cue.slide, "operator": cue.operator,
            "trigger": cue.trigger, "media": url, "media_kind": Path(url).suffix.lower().lstrip(".") if url else None}
