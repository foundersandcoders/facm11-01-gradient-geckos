from __future__ import annotations

import json
import re
from pathlib import Path

from .paths import ASSETS, DATA

SCRIPT_MD = ASSETS / "script-insert-human-here-english.md"

MARKER = re.compile(r"\*\*\*((?:[SP]X\d+\s*)+)\*\*\*")
CUE_ID = re.compile(r"[SP]X\d+")
SPEAKER = re.compile(r"^\*\*(?P<name>[^*]+?)\*\*\s*(?P<dir>\([^)]*\))?\s*(?P<colon>:)?\s*(?P<text>.*)$")
HEADING_PX = re.compile(r"^##\s+(PX\d+)\b")


def _clean(text: str) -> str:
    text = re.sub(r"[*_]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def build(script_md: Path = SCRIPT_MD) -> dict:
    order = json.loads((DATA / "running_order.json").read_text(encoding="utf-8"))
    scenes = order["scenes"]
    meta = json.loads((DATA / "cue_meta.json").read_text(encoding="utf-8"))

    lines = script_md.read_text(encoding="utf-8").splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("## Before the start"))
    rows: list[dict] = []
    scene = None
    pending_markers: list[str] = []

    def prev_spoken() -> dict | None:
        return next((r for r in reversed(rows) if r["spoken"]), None)

    def attach(ids: list[str], row: dict | None) -> None:
        if row is None:
            pending_markers.extend(ids)
        else:
            row["cues"].extend(i for i in ids if i not in row["cues"])

    for line in lines[start:]:
        s = line.strip()
        if not s:
            continue
        if s.startswith("## "):
            scene = next((sc for sc in scenes if s[3:].startswith(sc["heading_prefix"])), scene)
            m = HEADING_PX.match(s)
            if m:
                attach([m.group(1)], prev_spoken())
            continue
        if s.startswith(("#", "|")):
            continue
        assert scene is not None

        first = MARKER.search(s)
        before = _clean(s[: first.start()]) if first else ""
        ids = [i for m in MARKER.finditer(s) for i in CUE_ID.findall(m.group(1))]
        rest = MARKER.sub(" ", s)

        m = SPEAKER.match(rest.strip())
        is_italic = rest.strip().startswith("*") and not rest.strip().startswith("**")
        if m and m["name"].strip(": ").isupper() and (m["colon"] or m["dir"] or _clean(m["text"])):
            speaker = _clean(m["name"]).rstrip(":").title()
            text = _clean(m["text"])
            words_before = 0
            if first:
                left = SPEAKER.match(s[: first.start()].strip())
                words_before = _words(_clean(left["text"])) if left else _words(before)
            spoken = bool(text) and not (first and words_before == 0)
            after = ""
            if first and words_before > 0:
                left = SPEAKER.match(s[: first.start()].strip())
                text = _clean(left["text"]) if left else before
                after = _clean(MARKER.sub(" ", s[first.end():]))
            row = {"idx": len(rows), "scene_id": scene["scene_id"], "speaker": speaker, "text": text,
                   "spoken": spoken, "planned_t": 0.0, "cues": []}
            rows.append(row)
            if after:
                rows.append({"idx": len(rows), "scene_id": scene["scene_id"], "speaker": None, "text": after,
                             "spoken": False, "planned_t": 0.0, "cues": []})
            if ids:
                attach(ids, row if (spoken and words_before >= 3) else prev_spoken_excluding(rows, row))
            continue
        if re.fullmatch(r"\*\*[^*]+\*\*", rest.strip()):
            if ids:
                attach(ids, prev_spoken())
            continue
        if is_italic or ids:
            if ids:
                attach(ids, prev_spoken())
            text = _clean(rest)
            if text:
                rows.append({"idx": len(rows), "scene_id": scene["scene_id"], "speaker": None, "text": text,
                             "spoken": False, "planned_t": 0.0, "cues": []})
            continue
        text = _clean(rest)
        last = rows[-1] if rows else None
        if last is not None and last["speaker"] and last["scene_id"] == scene["scene_id"]:
            last["text"] = (last["text"] + " " + text).strip()
            last["spoken"] = True
        elif text:
            rows.append({"idx": len(rows), "scene_id": scene["scene_id"], "speaker": None, "text": text,
                         "spoken": False, "planned_t": 0.0, "cues": []})

    def hm(t: str) -> float:
        h, m = t.split(":")
        return (int(h) * 60 + int(m) - 15 * 60 - 50) * 60.0

    scene_out = []
    for sc in scenes:
        t0, dur = hm(sc["start"]), sc["minutes"] * 60.0
        scene_out.append({"scene_id": sc["scene_id"], "start_t": t0, "minutes": sc["minutes"], "type": sc["type"]})
        srows = [r for r in rows if r["scene_id"] == sc["scene_id"]]
        total = sum(_words(r["text"]) for r in srows) or 1
        acc = 0
        for r in srows:
            r["planned_t"] = round(t0 + dur * acc / total, 1)
            acc += _words(r["text"])

    cue_rows: dict[str, int] = {}
    for r in rows:
        for c in r["cues"]:
            cue_rows.setdefault(c, r["idx"])
    spoken_rows = [r for r in rows if r["spoken"]]
    cues = []
    for m in meta:
        c = dict(m)
        c.pop("attach", None)
        if m.get("attach") == "start":
            first_row = spoken_rows[0]
            first_row["cues"].insert(0, m["id"])
            c["row_idx"] = first_row["idx"]
        else:
            c["row_idx"] = cue_rows.get(m["id"], -1)
        cues.append(c)

    return {"rows": rows, "cues": cues, "scenes": scene_out}


def prev_spoken_excluding(rows: list[dict], current: dict) -> dict | None:
    return next((r for r in reversed(rows) if r["spoken"] and r is not current), None)


def main() -> None:
    data = build()
    out = DATA / "script.json"
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    n_cued = sum(1 for c in data["cues"] if c["row_idx"] >= 0)
    print(f"wrote {out.name}: {len(data['rows'])} rows, {len(data['cues'])} cues ({n_cued} attached)")
    for c in data["cues"]:
        if c["row_idx"] < 0:
            print("  UNATTACHED:", c["id"])


if __name__ == "__main__":
    main()
