from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Cue:
    speak: str | None = None
    sound: str | None = None
    by: str | None = None  # actor who speaks the line; None means Pithos itself
    at: float = 0.0  # seconds after the beat starts


@dataclass(frozen=True)
class Beat:
    id: str
    deadline: float
    required: bool
    goal: str
    default_cues: tuple[Cue, ...]

@dataclass(frozen=True)
class Show:
    title: str
    actors: tuple[str, ...]
    beats: tuple[Beat, ...]
    world: str
    directory: Path

def load_show(path: Path) -> Show:
    directory = path if path.is_dir() else path.parent
    yaml_path = directory / "show.yaml" if path.is_dir() else path
    world_path = directory / "world.md"
    try:
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"cannot read show file {yaml_path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {yaml_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError("show.yaml must contain a mapping")
    title = _required_string(raw, "title", "show")
    actors_value = raw.get("actors", [])
    if not isinstance(actors_value, list) or not all(
        isinstance(actor, str) and actor for actor in actors_value
    ):
        raise ValueError("show.actors must be a list of non-empty strings")
    beats_value = raw.get("beats")
    if not isinstance(beats_value, list) or not beats_value:
        raise ValueError("show.beats must be a non-empty list")

    beats: list[Beat] = []
    previous_deadline = 0.0
    for index, value in enumerate(beats_value):
        label = f"beat {index + 1}"
        if not isinstance(value, dict):
            raise ValueError(f"{label} must be a mapping")
        beat_id = _required_string(value, "id", label)
        deadline = value.get("deadline")
        if (
            not isinstance(deadline, (int, float))
            or isinstance(deadline, bool)
            or not math.isfinite(deadline)
        ):
            raise ValueError(f"{label} deadline must be a number")
        if deadline <= previous_deadline:
            raise ValueError("beat deadlines must be positive and strictly increasing")
        required = value.get("required", True)
        if not isinstance(required, bool):
            raise ValueError(f"{label} required must be a boolean")
        goal = _required_string(value, "goal", label)
        cues_value = value.get("default_cues", [])
        if not isinstance(cues_value, list):
            raise ValueError(f"{label} default_cues must be a list")
        cues = tuple(
            _parse_cue(
                cue, directory, f"{label} default cue {cue_index + 1}", actors_value
            )
            for cue_index, cue in enumerate(cues_value)
        )
        duration = float(deadline) - previous_deadline
        if any(cue.at >= duration for cue in cues):
            raise ValueError(f"{label} cue 'at' must be less than the beat length")
        if any(left.at > right.at for left, right in zip(cues, cues[1:])):
            raise ValueError(f"{label} cue 'at' values must be non-decreasing")
        beats.append(Beat(beat_id, float(deadline), required, goal, cues))
        previous_deadline = float(deadline)

    try:
        world = world_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot read world file {world_path}: {exc}") from exc
    return Show(title, tuple(actors_value), tuple(beats), world, directory)


def _required_string(data: dict[str, Any], key: str, label: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} {key} must be a non-empty string")
    return value


def _parse_cue(
    value: Any, show_directory: Path, label: str, actors: list[str]
) -> Cue:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain exactly one of 'speak' or 'sound'")
    value = dict(value)
    at = value.pop("at", 0)
    if (
        not isinstance(at, (int, float))
        or isinstance(at, bool)
        or not math.isfinite(at)
        or at < 0
    ):
        raise ValueError(f"{label} at must be a non-negative number")
    if "speak" in value and set(value) <= {"speak", "by"}:
        text = value["speak"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{label} speak must be a non-empty string")
        by = value.get("by")
        if by is not None and by not in actors:
            raise ValueError(f"{label} by must be one of show.actors, got {by!r}")
        return Cue(speak=text, by=by, at=float(at))
    if len(value) != 1:
        raise ValueError(f"{label} must contain exactly one of 'speak' or 'sound'")
    if "sound" in value:
        filename = value["sound"]
        if not isinstance(filename, str) or not filename:
            raise ValueError(f"{label} sound must be a filename")
        sound_path = (show_directory / "sounds" / filename).resolve()
        sounds_directory = (show_directory / "sounds").resolve()
        if sounds_directory not in sound_path.parents or not sound_path.is_file():
            raise ValueError(f"{label} sound file does not exist: {filename}")
        return Cue(sound=filename, at=float(at))
    raise ValueError(f"{label} must contain exactly one of 'speak' or 'sound'")
