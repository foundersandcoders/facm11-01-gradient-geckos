"""Fake game masters for tests, so no test calls the API."""
from __future__ import annotations

from collections.abc import Callable

from cuemvp.gm import Action, Turn


class ScriptedGM:
    """Returns scripted tool calls: one list per turn, then nothing. Records every turn it sees."""

    def __init__(self, *turns: list[Action], when: Callable[[Turn], bool] | None = None):
        self.script = list(turns)
        self.when = when
        self.turns: list[Turn] = []

    def decide(self, turn: Turn) -> list[Action]:
        self.turns.append(turn)
        if self.when is not None and not self.when(turn):
            return []
        return self.script.pop(0) if self.script else []


class FailingGM:
    def __init__(self) -> None:
        self.calls = 0

    def decide(self, turn: Turn) -> list[Action]:
        self.calls += 1
        raise ConnectionError("network down")


class SlowGM:
    """Moves a fake wall clock forward by `seconds` on each call, as a slow API would."""

    def __init__(self, wall: list[float], seconds: float, actions: list[Action]):
        self.wall, self.seconds, self.actions = wall, seconds, actions

    def decide(self, turn: Turn) -> list[Action]:
        self.wall[0] += self.seconds
        return list(self.actions)


def speak(tool_text: str) -> Action:
    return Action("speak", {"text": tool_text})


def fire(cue_id: str) -> Action:
    return Action("fire_cue", {"cue_id": cue_id})


def canon(fact: str) -> Action:
    return Action("record_canon", {"fact": fact})


ADVANCE = Action("advance_beat", {})
