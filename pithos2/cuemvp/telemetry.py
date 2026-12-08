from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from .bus import Record


def new_session_id(kind: str, started: datetime, root: Path | None = None) -> str:
    base = f"{kind}-{started:%Y%m%d-%H%M%S}"
    if root is None or not (root / base).exists():
        return base
    suffix = 2
    while (root / f"{base}-{suffix}").exists():
        suffix += 1
    return f"{base}-{suffix}"


class SessionWriter:
    def __init__(self, root: Path, session_id: str):
        self.directory = root / session_id
        self.directory.mkdir(parents=True, exist_ok=False)
        self.telemetry_path = self.directory / "telemetry.jsonl"
        self.transcript_path = self.directory / "transcript.jsonl"
        self._telemetry = self.telemetry_path.open("x", encoding="utf-8")
        self._transcript = self.transcript_path.open("x", encoding="utf-8")
        self.written = 0

    def __call__(self, record: Record) -> None:
        if self._telemetry.closed:
            return
        self.written += 1
        self._write(self._telemetry, record.to_dict())
        payload = record.payload
        if record.event_type == "asr.segment" and payload.get("is_final"):
            self._write(
                self._transcript,
                {
                    "segment_id": payload["segment_id"],
                    "t_session_ms": record.t_session_ms,
                    "start_ms": payload.get("start_ms"),
                    "end_ms": payload.get("end_ms"),
                    "zone_id": payload.get("zone_id"),
                    "during_pithos": payload.get("during_pithos"),
                    "text": payload["text"],
                },
            )

    def close(self) -> None:
        self._telemetry.close()
        self._transcript.close()

    def discard_if_empty(self) -> bool:
        self.close()
        if self.written:
            return False
        self.telemetry_path.unlink()
        self.transcript_path.unlink()
        self.directory.rmdir()
        return True

    @staticmethod
    def _write(file: IO[str], data: dict[str, Any]) -> None:
        file.write(json.dumps(data, ensure_ascii=False) + "\n")
        file.flush()
