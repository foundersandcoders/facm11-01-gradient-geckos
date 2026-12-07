from __future__ import annotations

import argparse
from pathlib import Path

from . import build_script
from .feed import load_feed
from .log import format_entry
from .model import load_script
from .observer_export import latest_session, write_observer_transcript
from .paths import SESSIONS
from .session import run_offline
from .sim import NOISE, simulate
from .voice import DEFAULT_VOICE as DEFAULT_TTS_VOICE
from .voice.devices import DeviceNotFoundError
from .voice.keys import MissingKeyError


def scene_rows(script, first: str | None, last: str | None) -> range:
    ids = [r.scene_id for r in script.rows]
    lo = ids.index(first) if first else 0
    hi = len(ids) - 1 - ids[::-1].index(last) if last else len(ids) - 1
    return range(lo, hi + 1)


def game_master(args, parser: argparse.ArgumentParser):
    """The real game master when --gm is given, else None. Fails early on a missing key or package."""
    if not args.gm:
        return None, None
    from .gm import ClaudeGameMaster, GMConfig, load_world

    config = GMConfig.from_env(args.gm_model)
    try:
        return ClaudeGameMaster(load_world(), config), config
    except ImportError:
        parser.exit(2, "--gm needs the anthropic package: python -m pip install -r requirements-gm.txt\n")
    except MissingKeyError as exc:
        parser.exit(2, f"--gm could not start: {exc}\n")


def add_gm_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--gm", action="store_true", help="run the LLM game master (needs ANTHROPIC_API_KEY)")
    p.add_argument("--gm-model", help="game master model (default: $PITHOS_GM_MODEL or claude-opus-5-5)")


def run(args, parser: argparse.ArgumentParser) -> None:
    script = load_script()
    rows = scene_rows(script, args.first, args.last)
    if args.feed:
        if not args.feed.is_file():
            parser.error(f"feed file not found: {args.feed}")
        try:
            events = load_feed(args.feed, script.rows[rows.start].planned_t)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        events = simulate(script, noise=args.noise, seed=args.seed, rows=rows,
                          pithos_speaks=args.pithos_speaks).events
    gm, gm_config = game_master(args, parser)
    result = run_offline(script, events, rows.start, args.sessions, gm=gm, gm_config=gm_config)
    for entry in result.log:
        if entry.kind != "CURSOR" or entry.via == "gm":
            print(format_entry(entry, script.rows[rows.start].planned_t))
    print(f"Session written to {result.directory}")


def observer_transcript(args, parser: argparse.ArgumentParser) -> None:
    session = args.session or latest_session(args.sessions)
    if session is None:
        parser.error(f"no session with telemetry in {args.sessions}")
    if not (session / "telemetry.jsonl").is_file():
        parser.error(f"no telemetry.jsonl in {session}")
    path = write_observer_transcript(session, load_script())
    count = sum(1 for _ in path.open(encoding="utf-8"))
    print(f"{count} lines written to {path}")


def voice_options(args, parser: argparse.ArgumentParser):
    if not args.voice:
        return None
    from .voice.rig import VoiceOptions

    if args.stt_file and not args.stt_file.is_file():
        parser.error(f"audio file not found: {args.stt_file}")
    return VoiceOptions(mic=args.mic, speaker=args.speaker, stt_file=args.stt_file, tts_voice=args.tts_voice)


def prepare(args) -> None:
    from .paths import VOICE_CACHE
    from .voice.keys import deepgram_key
    from .voice.speaker import prepare as render_all
    from .voice.tts import Aura, Cache

    print(f"Rendering Pithos's fixed lines with {args.tts_voice} into {VOICE_CACHE}")
    counts = render_all(load_script(), Aura(deepgram_key(), args.tts_voice), Cache(VOICE_CACHE, args.tts_voice))
    print(f"{counts['rendered']} rendered, {counts['cached']} already cached, {counts['live']} rendered live in the show")


def main() -> None:
    parser = argparse.ArgumentParser(prog="cuemvp")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="rebuild data/script.json from the script in assets/")
    sim = sub.add_parser("run", help="run a simulated show and print each cue")
    sim.add_argument("--from", dest="first")
    sim.add_argument("--to", dest="last")
    sim.add_argument("--noise", default="low", choices=list(NOISE))
    sim.add_argument("--seed", type=int, default=0)
    sim.add_argument("--pithos-speaks", action="store_true",
                     help="the system speaks Pithos's lines, with an echo the speaking gate must ignore")
    sim.add_argument("--feed", type=Path, help="replay a JSONL feed of transcripts and director commands")
    sim.add_argument("--sessions", type=Path, default=SESSIONS, help="folder for session telemetry")
    add_gm_options(sim)
    web = sub.add_parser("web", help="browser demo")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--no-open", action="store_true")
    web.add_argument("--sessions", type=Path, default=SESSIONS, help="folder for session telemetry")
    web.add_argument("--voice", action="store_true",
                     help="server-side voice: Deepgram speech to text and Aura-2 speech out")
    web.add_argument("--mic", help="part of the input device name, for example 'Microphone Array'")
    web.add_argument("--speaker", help="part of the output device name, for example 'Speakers'")
    web.add_argument("--stt-file", type=Path, help="stream a 16-bit WAV file instead of the microphone")
    web.add_argument("--tts-voice", default=DEFAULT_TTS_VOICE, help="Aura-2 voice model")
    add_gm_options(web)
    prep = sub.add_parser("prepare", help="render Pithos's fixed lines with Aura-2 into the voice cache")
    prep.add_argument("--tts-voice", default=DEFAULT_TTS_VOICE)
    sub.add_parser("devices", help="list audio devices")
    obs = sub.add_parser("observer-transcript",
                         help="write a session's transcript in the format the observer agents read")
    obs.add_argument("session", nargs="?", type=Path, help="session folder (default: the latest session)")
    obs.add_argument("--sessions", type=Path, default=SESSIONS, help="folder for session telemetry")
    args = parser.parse_args()

    if args.cmd == "build":
        build_script.main()
    elif args.cmd == "run":
        run(args, parser)
    elif args.cmd == "observer-transcript":
        observer_transcript(args, parser)
    elif args.cmd == "prepare":
        prepare(args)
    elif args.cmd == "devices":
        from .voice.devices import describe

        print(describe())
    else:
        from .server import PortInUseError, serve

        try:
            gm, gm_config = game_master(args, parser)
            serve(args.port, not args.no_open, args.sessions, voice_options(args, parser), gm, gm_config)
        except (MissingKeyError, DeviceNotFoundError, PortInUseError) as exc:
            parser.exit(2, f"cuemvp web could not start: {exc}\n")


if __name__ == "__main__":
    main()
