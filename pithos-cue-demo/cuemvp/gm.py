"""The LLM game master (issue #20, build plan step 4).

The game master only decides. It reads the latest events from the cue demo's event bus and
proposes tool calls: speak, fire_cue, advance_beat and record_canon. The GMDriver checks each
proposal and carries it out through the Orchestrator, so the game master never touches inputs
or outputs. The deterministic cue engine keeps running whatever the game master does: a call
that fails or times out is logged and skipped, and the show goes on.

Decisions are recorded on issue #20: the director always wins, duplicate cues are ignored,
the model is claude-opus-5-5 by default (set PITHOS_GM_MODEL or --gm-model to change it), calls
happen on each event batch and on a 10 s show-time heartbeat with an 8 s hard timeout, and the
console gets an alert when the game master has been silent for 30 s.

The core stays standard library only: `anthropic` is imported only when ClaudeGameMaster is used.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .bus import Record
from .events import PithosSpeech, fmt_t
from .log import Entry
from .orchestrator import Orchestrator
from .paths import DATA, ROOT

DEFAULT_MODEL = "claude-opus-5-5"
MODEL_ENV = "PITHOS_GM_MODEL"
KEY_NAME = "ANTHROPIC_API_KEY"
SOURCE = "gm"
# Events that are worth a game master call on their own. Everything else (for example the
# game master's own gm.* events) only goes into the next turn as context.
TRIGGERS = {"asr.segment", "pithos.utterance", "cue.fired", "cue.dropped", "scene.changed",
            "director.override", "marker.manual"}


@dataclass(frozen=True)
class GMConfig:
    model: str = DEFAULT_MODEL
    # Opus 5.5 always thinks; effort is the only control. "low" keeps live turns short.
    effort: str = "low"
    heartbeat_s: float = 10.0  # show time between calls when nothing happens
    timeout_s: float = 8.0  # hard limit on one call, wall time
    silence_alert_s: float = 30.0  # alert the console when no call has succeeded for this long
    max_events: int = 40  # events per turn, newest kept
    max_tokens: int = 4000

    @classmethod
    def from_env(cls, model: str | None = None, **kw: Any) -> GMConfig:
        return cls(model=model or os.environ.get(MODEL_ENV) or DEFAULT_MODEL, **kw)


@dataclass(frozen=True)
class Action:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GMUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass(frozen=True)
class Turn:
    """Everything the game master sees on one call. Immutable, so a worker thread can read it."""
    reason: str  # "events" or "heartbeat"
    clock: str  # 00:00:00 from the session start
    beat: str
    goal: str
    time_left_s: int
    canon: tuple[str, ...]
    events: tuple[dict[str, Any], ...]
    upcoming: tuple[dict[str, Any], ...]
    cues: tuple[dict[str, Any], ...]
    next_beat: str | None

    def prompt(self) -> str:
        canon = "\n".join(f"- {fact}" for fact in self.canon) or "(nothing recorded yet)"
        lines = "\n".join(f"- [{u['idx']}] {u['speaker'] or 'stage direction'}: {u['text']}"
                          + (f"  (cues: {', '.join(u['cues'])})" if u["cues"] else "")
                          for u in self.upcoming) or "(end of script)"
        cues = "\n".join(f"- {c['id']} ({c['kind']}, row {c['row_idx']}): {c['desc']}" for c in self.cues) \
            or "(none)"
        events = "\n".join(json.dumps(e, ensure_ascii=False) for e in self.events) or "(no new events)"
        return (
            f"Show clock: {self.clock}. Called because: {self.reason}.\n"
            f"Current beat: {self.beat}. Time left in this beat: {self.time_left_s} s.\n"
            f"Beat goal: {self.goal}\n"
            f"Next beat: {self.next_beat or '(none: this is the last beat)'}\n\n"
            f"Canon so far:\n{canon}\n\n"
            f"Next lines in the script:\n{lines}\n\n"
            f"Cues you may fire (pending, this beat or the next):\n{cues}\n\n"
            f"New events since your last turn (oldest first):\n{events}\n\n"
            "Decide what to do now. Call any tools you need, or none. Usually the right answer is none."
        )


class GameMaster(Protocol):
    def decide(self, turn: Turn) -> list[Action]: ...


def _tool(name: str, description: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {"type": "object", "properties": props, "required": list(props),
                         "additionalProperties": False},
    }


TOOLS = [
    _tool("speak", "Say one or two short sentences aloud as Pithos, through the room speaker. "
          "Refused while Pithos is already speaking or the director has paused or stopped the show.",
          {"text": {"type": "string", "description": "What Pithos says, in Pithos's voice."}}),
    _tool("fire_cue", "Fire a sound or slide cue from the list of pending cues. Refused if the cue has "
          "already fired, is not pending, belongs to the director, or is beyond the next beat.",
          {"cue_id": {"type": "string", "description": "Cue id, for example SX18."}}),
    _tool("advance_beat", "Move the show to the start of the next beat, when the current beat has "
          "clearly finished or run out of time.", {}),
    _tool("record_canon", "Record one fact that has just become true in the story, so you remember it "
          "on later turns: a name, a promise, a condition, a decision.",
          {"fact": {"type": "string", "description": "One short sentence."}}),
]
TOOL_NAMES = {t["name"] for t in TOOLS}

SYSTEM = """You are the game master of a live theatre show. You decide; a show runner carries out \
your decisions. You act only by calling the tools speak, fire_cue, advance_beat and record_canon. \
Any text you write outside a tool call is ignored.

You are called whenever something happens in the room and every few seconds otherwise. A \
deterministic cue engine already follows the script: it plays Pithos's scripted lines and fires \
cues when it hears their cue lines. The human director can override anything, and always wins. \
Your job is to fill the gaps: react to unscripted moments, keep the beat on time, and remember \
what has become true. Most turns need no action at all.

Rules:
- Never repeat a scripted line or fire a cue the engine has just fired.
- Keep speech short and in character. Never speak over Pithos.
- Record canon only for new facts, one fact per call, and don't record a fact twice.
- If the director has paused or stopped the show, do nothing.

The world of the show:

"""


def parse_actions(content: list[Any]) -> list[Action]:
    """Turn the model's tool_use blocks into actions. Unknown tools are kept, so the runner rejects
    them visibly in the log instead of dropping them silently."""
    actions = []
    for block in content:
        if getattr(block, "type", None) == "tool_use":
            args = block.input if isinstance(block.input, dict) else {}
            actions.append(Action(block.name, dict(args)))
    return actions


def anthropic_key(env_file: Path = ROOT / ".env") -> str:
    from .voice.keys import MissingKeyError, read_env_file

    key = os.environ.get(KEY_NAME) or read_env_file(env_file).get(KEY_NAME, "")
    if not key:
        raise MissingKeyError(f"{KEY_NAME} is not set. Put it in {env_file} or in the environment.")
    return key


class ClaudeGameMaster:
    """The real game master: one Messages API call per turn, no conversation history.
    Memory between turns comes from the canon log and the events in each turn."""

    def __init__(self, world: str, config: GMConfig, api_key: str | None = None, client: Any = None):
        self.config = config
        self.usage = GMUsage()
        self.system = [{"type": "text", "text": SYSTEM + world, "cache_control": {"type": "ephemeral"}}]
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key or anthropic_key())
        # One try only: a late answer is a useless answer in a live show.
        self.client = client.with_options(timeout=config.timeout_s, max_retries=0)

    def decide(self, turn: Turn) -> list[Action]:
        response = self.client.beta.messages.create(
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            system=self.system,
            messages=[{"role": "user", "content": turn.prompt()}],
            tools=TOOLS,
            tool_choice={"type": "auto"},
            output_config={"effort": self.config.effort},
            # If a safety check declines the request, the API retries it on another model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("the model declined the request")
        if response.stop_reason == "max_tokens":
            raise RuntimeError("the answer was cut off: raise max_tokens")
        usage = getattr(response, "usage", None)
        self.usage = GMUsage(
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            cache_read_input_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            cache_creation_input_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        )
        return parse_actions(response.content)


@dataclass(frozen=True)
class Beats:
    default: str
    goals: dict[str, str]

    def goal(self, scene_id: str | None) -> str:
        return self.goals.get(scene_id or "", self.default)


def load_world(path: Path = DATA / "gm_world.md") -> str:
    return path.read_text(encoding="utf-8")


def load_beats(path: Path = DATA / "gm_beats.json") -> Beats:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return Beats(raw["default"], dict(raw["beats"]))


SpeakFn = Callable[[float, str], str | None]  # (show time, text): None when speech started, else why not
AlertFn = Callable[[str], None]


@dataclass
class _Call:
    turn: Turn
    t: float  # show time when the call started
    started: float  # wall time
    done: threading.Event = field(default_factory=threading.Event)
    actions: list[Action] | None = None
    error: str | None = None
    usage: GMUsage | None = None


class GMDriver:
    """Feeds the game master from the event bus and carries out what it proposes.

    Call step(t) regularly with the show clock, from the same thread that drives the
    Orchestrator. The API call runs on a worker thread (or inline with sync=True, for offline
    runs and tests); its actions are applied on a later step, back on the caller's thread.
    """

    def __init__(self, orch: Orchestrator, gm: GameMaster, config: GMConfig, beats: Beats,
                 speak: SpeakFn, alert: AlertFn = lambda text: None, sync: bool = False,
                 wall: Callable[[], float] = time.monotonic):
        self.orch, self.gm, self.config, self.beats = orch, gm, config, beats
        self.speak_fn, self.alert, self.sync, self.wall = speak, alert, sync, wall
        self.script = orch.script
        self.canon: list[str] = []
        self.events: list[Record] = []
        self.triggered = False
        self.call: _Call | None = None
        self.turns = 0
        self.last_call_t: float | None = None
        self.last_ok_t: float | None = None
        self.alerted = False
        self.beat: str | None = None
        self.beat_start = 0.0
        self.closed = False
        # The game master starts with the show: the first heard line, Pithos line, cue or director
        # command. Until then an idle server makes no calls.
        self.active = False
        self.spoke = False
        orch.bus.subscribe(self.on_record)

    # --- inputs -------------------------------------------------------------------------

    def on_record(self, record: Record) -> None:
        if self.closed:
            return
        self.events.append(record)
        if record.source != SOURCE and record.event_type in TRIGGERS:
            if record.event_type != "asr.segment" or record.payload.get("is_final"):
                self.triggered = self.active = True

    def close(self) -> None:
        self.closed = True

    # --- the loop -----------------------------------------------------------------------

    def step(self, t: float) -> None:
        if self.closed:
            return
        self.track_beat(t)
        if not self.active:
            return
        if self.last_ok_t is None:
            self.last_ok_t = t
        if self.call is not None:
            self.collect(t)
        if self.call is None and not self.orch.stopped:
            due = self.triggered or self.last_call_t is None or t - self.last_call_t >= self.config.heartbeat_s
            if due:
                self.start(t, "events" if self.triggered else "heartbeat")
        if not self.alerted and t - self.last_ok_t > self.config.silence_alert_s and not self.orch.stopped:
            self.alerted = True
            text = f"Game master silent for {t - self.last_ok_t:.0f} s. The script carries on by itself."
            self.publish(t, "gm.silent", {"silent_s": round(t - self.last_ok_t, 1)})
            self.alert(text)

    def track_beat(self, t: float) -> None:
        beat = self.orch.scene or self.orch.bus.scene_id
        if beat != self.beat:
            self.beat, self.beat_start = beat, t

    def start(self, t: float, reason: str) -> None:
        turn = self.build_turn(t, reason)
        self.events, self.triggered = [], False
        self.last_call_t = t
        self.turns += 1
        call = _Call(turn, t, self.wall())
        self.call = call
        if self.sync:
            self.run(call)
            self.collect(t)
        else:
            threading.Thread(target=self.run, args=(call,), daemon=True, name="gm-call").start()

    def run(self, call: _Call) -> None:
        try:
            call.actions = list(self.gm.decide(call.turn))
            call.usage = getattr(self.gm, "usage", None)
        except Exception as exc:  # any failure is logged and skipped: the show goes on
            call.error = f"{type(exc).__name__}: {exc}"
        finally:
            call.done.set()

    def collect(self, t: float) -> None:
        call = self.call
        assert call is not None
        elapsed = self.wall() - call.started
        latency_ms = round(elapsed * 1000)
        if call.done.is_set() and elapsed <= self.config.timeout_s:
            self.call = None
            if call.error is not None:
                self.failed(t, call, "error", call.error, latency_ms)
                return
            self.last_ok_t, self.alerted = t, False
            actions = call.actions or []
            payload = {"turn": self.turns, "reason": call.turn.reason,
                       "model": self.config.model, "latency_ms": latency_ms,
                       "actions": [a.tool for a in actions]}
            if call.usage is not None:
                payload.update({
                    "input_tokens": call.usage.input_tokens,
                    "output_tokens": call.usage.output_tokens,
                    "cache_read_input_tokens": call.usage.cache_read_input_tokens,
                    "cache_creation_input_tokens": call.usage.cache_creation_input_tokens,
                })
            self.publish(t, "gm.decision", payload)
            self.spoke = False
            for action in actions:
                self.apply(t, action)
        elif elapsed > self.config.timeout_s:
            # The worker may still be running; its answer is ignored when it arrives.
            self.call = None
            self.failed(t, call, "timeout", f"no answer within {self.config.timeout_s:g} s", latency_ms)

    def failed(self, t: float, call: _Call, kind: str, detail: str, latency_ms: int) -> None:
        self.publish(t, "gm.call_failed", {"turn": self.turns, "reason": call.turn.reason, "failure": kind,
                                           "detail": detail, "model": self.config.model,
                                           "latency_ms": latency_ms})
        self.orch.log.append(Entry(t, "GM", via=SOURCE, detail=f"call failed ({kind}): {detail[:80]}"))

    # --- what the game master sees ------------------------------------------------------

    def build_turn(self, t: float, reason: str) -> Turn:
        origin = self.orch.bus.origin_t
        events = tuple(self.compact(r, origin) for r in self.events[-self.config.max_events:])
        scene = self.script.scene(self.beat) if self.beat else None
        left = round(scene.minutes * 60 - (t - self.beat_start)) if scene else 0
        upcoming = []
        for _, idx in self.orch.twin.armed(4):
            row = self.script.rows[idx]
            upcoming.append({"idx": idx, "speaker": row.speaker, "text": row.text,
                             "cues": [c for c in row.cues if self.orch.twin.is_pending(c)]})
        cues = tuple({"id": c.id, "kind": c.kind, "row_idx": c.row_idx, "desc": c.desc}
                     for c in self.script.cues.values() if self.may_fire(c.id) is None)
        return Turn(reason, fmt_t(t, origin), self.beat or "(not started)", self.beats.goal(self.beat),
                    left, tuple(self.canon), events, tuple(upcoming), cues, self.next_beat())

    @staticmethod
    def compact(record: Record, origin: float) -> dict[str, Any]:
        keep = {k: v for k, v in record.payload.items() if v is not None and k not in ("segment_id",
                "utterance_id", "start_ms", "end_ms", "language", "zone_id", "trigger_event_id")}
        return {"clock": fmt_t(origin + record.t_session_ms / 1000, origin), "source": record.source,
                "type": record.event_type, **keep}

    def next_beat(self) -> str | None:
        ids = [s.scene_id for s in self.script.scenes]
        if self.beat not in ids:
            return None
        i = ids.index(self.beat) + 1
        return ids[i] if i < len(ids) else None

    # --- carrying out proposals ---------------------------------------------------------

    def blocked(self) -> str | None:
        if self.orch.stopped:
            return "the director stopped the show"
        if self.orch.paused:
            return "the director paused the show"
        return None

    def may_fire(self, cue_id: str) -> str | None:
        cue = self.script.cues.get(cue_id)
        if cue is None:
            return "unknown cue"
        if not self.orch.twin.is_pending(cue_id):
            return "cue already fired or dropped"
        if cue.trigger == "director":
            return "the director fires this cue"
        allowed = {self.beat, self.next_beat()} - {None}
        if self.script.rows[cue.row_idx].scene_id not in allowed:
            return "cue is not in this beat or the next"
        return None

    def apply(self, t: float, action: Action) -> None:
        handler = getattr(self, f"do_{action.tool}", None) if action.tool in TOOL_NAMES else None
        if handler is None:
            reason: str | None = "unknown tool"
        else:
            try:
                reason = self.blocked() if action.tool != "record_canon" else None
                reason = reason or handler(t, action.args)
            except (KeyError, TypeError, ValueError) as exc:
                reason = f"bad arguments: {exc}"
        accepted = reason is None
        self.publish(t, "gm.action", {"tool": action.tool, "args": action.args, "accepted": accepted,
                                      "reason": reason})
        args = ", ".join(f"{v}" for v in action.args.values())
        detail = f"{action.tool}({args[:70]})" + ("" if accepted else f" refused: {reason}")
        self.orch.log.append(Entry(t, "GM", via=SOURCE, detail=detail))

    def do_speak(self, t: float, args: dict[str, Any]) -> str | None:
        text = str(args["text"]).strip()
        if not text:
            return "nothing to say"
        if self.spoke:
            return "only one line per turn"
        if self.orch.speaking(t):
            return "Pithos is already speaking"
        reason = self.speak_fn(t, text)
        self.spoke = reason is None
        return reason

    def do_fire_cue(self, t: float, args: dict[str, Any]) -> str | None:
        cue_id = str(args["cue_id"]).strip().upper()
        reason = self.may_fire(cue_id)
        if reason:
            return reason
        cue = self.script.cues[cue_id]
        self.orch.reach(cue.row_idx, t, SOURCE, None, fire_row_cues=False)
        self.orch.fire(cue_id, t, SOURCE)
        return None

    def do_advance_beat(self, t: float, args: dict[str, Any]) -> str | None:
        nxt = self.next_beat()
        if nxt is None:
            return "no next beat"
        target = self.script.first_spoken(self.script.first_row(nxt))
        if target <= self.orch.twin.cursor:
            return "already past the start of the next beat"
        self.orch.reach(target, t, SOURCE, None, fire_row_cues=False)
        self.track_beat(t)
        return None

    def do_record_canon(self, t: float, args: dict[str, Any]) -> str | None:
        fact = str(args["fact"]).strip()
        if not fact:
            return "empty fact"
        if fact in self.canon:
            return "already recorded"
        self.canon.append(fact)
        self.publish(t, "gm.canon_recorded", {"fact": fact, "index": len(self.canon)})
        return None

    def publish(self, t: float, event_type: str, payload: dict[str, Any]) -> None:
        self.orch.bus.publish(t, SOURCE, event_type, payload)


def offline_speaker(orch: Orchestrator, seconds_per_word: float = 0.4) -> SpeakFn:
    """For simulated runs: Pithos 'says' the line by queueing its start and end events."""
    def speak(t: float, text: str) -> str | None:
        seconds = max(1.0, len(text.split()) * seconds_per_word)
        orch.feed(PithosSpeech(t, True, None, text))
        orch.feed(PithosSpeech(t + seconds, False, None, text))
        return None
    return speak
