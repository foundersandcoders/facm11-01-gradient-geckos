from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fake_gm import ADVANCE, FailingGM, ScriptedGM, SlowGM, canon, fire, speak
from helpers import FIXTURES, SCRIPT, STARTED, of_type, orchestrator_at

from cuemvp.events import DirectorEvent, Utterance
from cuemvp.feed import load_feed
from cuemvp.gm import (TOOLS, Action, ClaudeGameMaster, GMConfig, GMDriver, Turn, load_beats, load_world,
                       offline_speaker)
from cuemvp.observer_export import observer_lines
from cuemvp.session import run_offline, run_with_gm

TAGGING_IN = SCRIPT.scene("tagging_in").start_t
ANCHOR_4 = SCRIPT.scene("anchor_4").start_t
ONE_MORE_MINUTE = "One more minute, Annja. The customers are waiting, and so is the signing of the contract."
BEATS = load_beats()


def said(t: float, text: str) -> Utterance:
    return Utterance(t, text, f"u{t}")


def driver_at(scene: str, gm, **config):
    orch, records = orchestrator_at(scene)
    wall = [0.0]
    alerts: list[str] = []
    driver = GMDriver(orch, gm, GMConfig(**config), BEATS, offline_speaker(orch), alerts.append,
                      sync=True, wall=lambda: wall[0])
    return SimpleNamespace(orch=orch, records=records, driver=driver, alerts=alerts, wall=wall,
                           start=orch.bus.origin_t)


def play(s, events, tail: float = 15.0) -> None:
    run_with_gm(s.orch, s.driver, events, s.start, tail=tail)


def actions(records) -> list[tuple[str, bool, str | None]]:
    return [(r.payload["tool"], r.payload["accepted"], r.payload["reason"]) for r in of_type(records, "gm.action")]


# --- carrying out proposals -----------------------------------------------------------------

def test_the_game_master_fires_a_pending_cue_through_the_orchestrator() -> None:
    s = driver_at("tagging_in", ScriptedGM([fire("SX18")]))

    play(s, [said(TAGGING_IN + 1, ONE_MORE_MINUTE)])

    fired = of_type(s.records, "cue.fired")
    assert [(r.payload["cue_id"], r.payload["via"]) for r in fired] == [("SX18", "gm")]
    assert actions(s.records) == [("fire_cue", True, None)]


def test_a_cue_the_script_already_fired_is_not_fired_twice() -> None:
    gm = ScriptedGM([fire("SX18")], when=lambda turn: any(e.get("cue_id") == "SX18" for e in turn.events))
    s = driver_at("tagging_in", gm)

    play(s, [said(TAGGING_IN + 1, ONE_MORE_MINUTE), said(TAGGING_IN + 5, "Time is up.")])

    assert [r.payload["cue_id"] for r in of_type(s.records, "cue.fired")] == ["SX18"]
    assert actions(s.records) == [("fire_cue", False, "cue already fired or dropped")]


def test_the_director_wins_over_the_game_master() -> None:
    gm = ScriptedGM([fire("SX18")], [speak("Objection noted.")],
                    when=lambda turn: any(e["type"] == "director.override" for e in turn.events))
    s = driver_at("tagging_in", gm)

    play(s, [DirectorEvent(TAGGING_IN + 1, "SX18", "skip"), DirectorEvent(TAGGING_IN + 12, action="pause")])

    assert of_type(s.records, "cue.fired") == []
    assert actions(s.records) == [("fire_cue", False, "cue already fired or dropped"),
                                  ("speak", False, "the director paused the show")]
    assert of_type(s.records, "pithos.utterance") == []


def test_cues_the_director_owns_or_far_ahead_are_refused() -> None:
    s = driver_at("anchor_4", ScriptedGM([fire("SX22"), fire("SX20"), fire("NOPE")]))

    play(s, [said(ANCHOR_4 + 1, "Back to our pact!")])

    assert actions(s.records) == [("fire_cue", False, "the director fires this cue"),
                                  ("fire_cue", False, "cue is not in this beat or the next"),
                                  ("fire_cue", False, "unknown cue")]


def test_advance_beat_moves_the_cursor_to_the_next_scene() -> None:
    s = driver_at("anchor_4", ScriptedGM([ADVANCE]))

    play(s, [said(ANCHOR_4 + 1, "Back to our pact!")])

    changed = [r.payload["to_scene"] for r in of_type(s.records, "scene.changed")]
    assert changed == ["anchor_4", "tagging_in"]
    assert s.orch.twin.cursor == SCRIPT.first_spoken(SCRIPT.first_row("tagging_in"))
    assert s.driver.beat == "tagging_in"


def test_speak_goes_through_the_pithos_voice_path_and_is_not_marked_scripted() -> None:
    s = driver_at("tagging_in", ScriptedGM([speak("Your objection is logged."), speak("And this one.")]))

    play(s, [said(TAGGING_IN + 1, "I object!")])

    spoken = of_type(s.records, "pithos.utterance")
    assert [(r.payload["row_idx"], r.payload["text"]) for r in spoken] == [(None, "Your objection is logged.")]
    assert actions(s.records) == [("speak", True, None), ("speak", False, "only one line per turn")]
    lines = observer_lines([r.to_dict() for r in s.records], SCRIPT)
    assert {"scripted": False, "text": "Your objection is logged."}.items() <= next(
        line for line in lines if line.get("text") == "Your objection is logged.").items()


def test_canon_is_remembered_in_later_turns_and_not_recorded_twice() -> None:
    fact = "The Provocateur demands that client data is deleted after one year."
    gm = ScriptedGM([canon(fact)], [canon(fact)])
    s = driver_at("tagging_in", gm)

    play(s, [said(TAGGING_IN + 1, "Delete our clients' data after one year!"), said(TAGGING_IN + 3, "Yes!")])

    assert [r.payload["fact"] for r in of_type(s.records, "gm.canon_recorded")] == [fact]
    assert actions(s.records) == [("record_canon", True, None), ("record_canon", False, "already recorded")]
    assert gm.turns[1].canon == (fact,)
    assert fact in gm.turns[1].prompt()


def test_an_unknown_tool_is_refused_visibly() -> None:
    s = driver_at("tagging_in", ScriptedGM([Action("open_vault", {})]))

    play(s, [said(TAGGING_IN + 1, "Open it.")])

    assert actions(s.records) == [("open_vault", False, "unknown tool")]
    assert any(e.kind == "GM" and "refused" in e.detail for e in s.orch.log)


# --- what the game master sees and when -----------------------------------------------------

def test_the_turn_holds_clock_beat_goal_and_new_events() -> None:
    gm = ScriptedGM()
    s = driver_at("tagging_in", gm)

    play(s, [said(TAGGING_IN + 2, ONE_MORE_MINUTE)], tail=0)

    turn = gm.turns[0]
    assert (turn.reason, turn.clock, turn.beat, turn.next_beat) == ("events", "00:00:02", "tagging_in", "pof_2")
    assert turn.goal == BEATS.goal("tagging_in")
    assert turn.time_left_s == SCRIPT.scene("tagging_in").minutes * 60 - 2
    assert [e["text"] for e in turn.events if e["type"] == "asr.segment"] == [ONE_MORE_MINUTE]
    assert "SX18" in {c["id"] for c in turn.cues}
    assert "00:00:02" in turn.prompt()


def test_no_calls_before_the_show_starts_then_a_heartbeat_every_ten_seconds() -> None:
    gm = ScriptedGM()
    s = driver_at("tagging_in", gm)

    play(s, [said(TAGGING_IN + 5, "Hello.")], tail=25)

    assert [(t.reason, t.clock) for t in gm.turns] == [
        ("events", "00:00:05"), ("heartbeat", "00:00:15"), ("heartbeat", "00:00:25")]
    assert [r.payload["reason"] for r in of_type(s.records, "gm.decision")] == ["events", "heartbeat", "heartbeat"]


def test_a_slow_answer_is_dropped_and_the_script_carries_on() -> None:
    orch, records = orchestrator_at("tagging_in")
    wall = [0.0]
    driver = GMDriver(orch, SlowGM(wall, 9.0, [fire("SX18")]), GMConfig(), BEATS, offline_speaker(orch),
                      sync=True, wall=lambda: wall[0])

    run_with_gm(orch, driver, [said(TAGGING_IN + 1, ONE_MORE_MINUTE), said(TAGGING_IN + 3, "Time is up.")],
                orch.bus.origin_t, tail=0)

    failed = of_type(records, "gm.call_failed")
    assert [r.payload["failure"] for r in failed] == ["timeout", "timeout"]
    assert of_type(records, "gm.action") == []
    assert [(r.payload["cue_id"], r.payload["via"]) for r in of_type(records, "cue.fired")] == [("SX18", "fuzzy")]


def test_failures_are_logged_and_the_console_is_alerted_once_after_thirty_seconds() -> None:
    s = driver_at("tagging_in", FailingGM())

    play(s, [said(TAGGING_IN + 1, ONE_MORE_MINUTE), said(TAGGING_IN + 3, "Time is up.")], tail=45)

    assert {r.payload["failure"] for r in of_type(s.records, "gm.call_failed")} == {"error"}
    assert "ConnectionError: network down" in of_type(s.records, "gm.call_failed")[0].payload["detail"]
    assert len(s.alerts) == 1 and "silent" in s.alerts[0]
    assert len(of_type(s.records, "gm.silent")) == 1
    assert [r.payload["cue_id"] for r in of_type(s.records, "cue.fired")] == ["SX18"]


def test_a_stopped_show_makes_no_more_calls() -> None:
    gm = ScriptedGM()
    s = driver_at("tagging_in", gm)

    play(s, [said(TAGGING_IN + 1, "Hello."), DirectorEvent(TAGGING_IN + 2, action="stop")], tail=30)

    assert [t.clock for t in gm.turns] == ["00:00:01"]


def test_the_call_runs_on_a_worker_thread_and_is_applied_on_a_later_step() -> None:
    release = threading.Event()

    class BlockingGM:
        def decide(self, turn):
            release.wait(5)
            return [fire("SX18")]

    orch, records = orchestrator_at("tagging_in")
    driver = GMDriver(orch, BlockingGM(), GMConfig(), BEATS, offline_speaker(orch))
    orch.feed(said(TAGGING_IN + 1, ONE_MORE_MINUTE))
    orch.advance(TAGGING_IN + 1)

    driver.step(TAGGING_IN + 1)
    assert driver.call is not None and of_type(records, "cue.fired") == []
    release.set()
    driver.call.done.wait(5)
    driver.step(TAGGING_IN + 1.5)

    assert [(r.payload["cue_id"], r.payload["via"]) for r in of_type(records, "cue.fired")] == [("SX18", "gm")]


# --- smoke: the PACT subsection with the fake game master -----------------------------------

def test_smoke_the_subsection_with_a_game_master_still_fires_every_scripted_cue(tmp_path: Path) -> None:
    first = SCRIPT.first_row("anchor_3")
    events = load_feed(FIXTURES / "pact_subsection.jsonl", SCRIPT.rows[first].planned_t)
    plain = run_offline(SCRIPT, events, first, None, STARTED)
    gm = ScriptedGM([canon("Techno has fired Junior Techno.")],
                    when=lambda turn: any("fired" in str(e.get("text", "")) for e in turn.events))

    result = run_offline(SCRIPT, events, first, tmp_path, STARTED, gm=gm)

    assert set(result.fired) == set(plain.fired)
    assert len(gm.turns) > 5
    telemetry = (result.directory / "telemetry.jsonl").read_text(encoding="utf-8")
    assert "gm.canon_recorded" in telemetry and "Techno has fired Junior Techno." in telemetry
    assert (result.directory / "observer_transcript.jsonl").is_file()


# --- the real game master, with a fake client -----------------------------------------------

class FakeMessages:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


class FakeClient:
    def __init__(self, response):
        self.beta = SimpleNamespace(messages=FakeMessages(response))
        self.options = None

    def with_options(self, **options):
        self.options = options
        return self


def tool_use(name: str, args: dict) -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=args, id="t1")


def test_claude_game_master_sends_tools_and_parses_tool_calls() -> None:
    response = SimpleNamespace(stop_reason="tool_use", content=[
        SimpleNamespace(type="thinking", thinking=""),
        SimpleNamespace(type="text", text="I will log it."),
        tool_use("record_canon", {"fact": "Poet set a condition."}),
        tool_use("fire_cue", {"cue_id": "SX18"}),
    ], usage=SimpleNamespace(input_tokens=125, output_tokens=17,
                             cache_read_input_tokens=80, cache_creation_input_tokens=12))
    client = FakeClient(response)
    gm = ClaudeGameMaster(load_world(), GMConfig(), client=client)
    turn = ScriptedGM()
    s = driver_at("tagging_in", turn)
    play(s, [said(TAGGING_IN + 1, "Hi")], tail=0)

    result = gm.decide(turn.turns[0])

    assert result == [Action("record_canon", {"fact": "Poet set a condition."}), Action("fire_cue", {"cue_id": "SX18"})]
    assert client.options == {"timeout": 8.0, "max_retries": 0}
    sent = client.beta.messages.kwargs
    assert sent["model"] == "claude-opus-5-5"
    assert sent["tools"] == TOOLS and all(t["strict"] for t in TOOLS)
    assert sent["tool_choice"] == {"type": "auto"}
    assert sent["output_config"] == {"effort": "low"}
    assert sent["fallbacks"] == "default"
    assert "Insert Human Here" in sent["system"][0]["text"]
    assert "00:00:01" in sent["messages"][0]["content"]
    assert gm.usage.input_tokens == 125
    assert gm.usage.output_tokens == 17
    assert gm.usage.cache_read_input_tokens == 80
    assert gm.usage.cache_creation_input_tokens == 12


def test_claude_game_master_raises_on_refusal_so_the_driver_skips_the_turn() -> None:
    gm = ClaudeGameMaster("world", GMConfig(), client=FakeClient(SimpleNamespace(stop_reason="refusal", content=[])))

    with pytest.raises(RuntimeError, match="declined"):
        gm.decide(_empty_turn())


def test_the_model_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PITHOS_GM_MODEL", "claude-sonnet-5-5")
    assert GMConfig.from_env().model == "claude-sonnet-5-5"
    assert GMConfig.from_env("claude-haiku-5-5").model == "claude-haiku-5-5"
    monkeypatch.delenv("PITHOS_GM_MODEL")
    assert GMConfig.from_env().model == "claude-opus-5-5"


def _empty_turn() -> Turn:
    return Turn("heartbeat", "00:00:00", "tagging_in", "goal", 0, (), (), (), (), None)


def test_the_anthropic_package_is_imported_only_for_the_real_game_master() -> None:
    import subprocess
    import sys

    code = "import sys, cuemvp.session, cuemvp.server.hub; print('anthropic' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         cwd=Path(__file__).parents[1], check=True)
    assert out.stdout.strip() == "False"


# --- the live hub ---------------------------------------------------------------------------

def hub_with(gm, scene: str = "tagging_in"):
    from cuemvp.server.hub import Hub

    hub = Hub(SCRIPT, gm=gm)
    hub.reset(scene)
    return hub, hub.subscribe()


def settle(hub) -> None:
    hub.tick()
    call = hub.driver.call
    if call is not None:
        call.done.wait(5)
    hub.tick()


def drain(q) -> list[dict]:
    out = []
    while not q.empty():
        out.append(q.get())
    return out


def test_the_hub_sends_a_game_master_line_to_the_browser_voice() -> None:
    hub, q = hub_with(ScriptedGM([speak("Objection logged.")]))
    hub.say("I object!")

    settle(hub)

    messages = drain(q)
    assert {"type": "pithos_speak", "idx": None, "text": "Objection logged."} in messages
    assert any(m["type"] == "log" and m["kind"] == "GM" and "speak(Objection logged.)" in m["text"]
               for m in messages)


def test_the_hub_speaks_a_game_master_line_on_the_voice_rig() -> None:
    from test_hub_voice import FakeRig

    hub, _ = hub_with(ScriptedGM([speak("Objection logged.")]))
    rig = FakeRig()
    hub.attach_voice(rig)
    hub.say("I object!")

    settle(hub)

    assert rig.said == [None]
    assert hub.tts["detail"] == "game master line"


def test_a_new_session_gets_a_new_driver_and_the_old_one_stops() -> None:
    hub, _ = hub_with(ScriptedGM())
    old = hub.driver

    hub.reset("anchor_4")

    assert old.closed and hub.driver is not old and hub.driver.orch is hub.session.orch
