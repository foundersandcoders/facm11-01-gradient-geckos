from __future__ import annotations

import argparse
from pathlib import Path

from . import build_script
from .feed import load_feed
from .log import format_entry
from .model import load_script
from .paths import SESSIONS
from .session import run_offline
from .sim import NOISE, simulate


def scene_rows(script, first: str | None, last: str | None) -> range:
    ids = [r.scene_id for r in script.rows]
    lo = ids.index(first) if first else 0
    hi = len(ids) - 1 - ids[::-1].index(last) if last else len(ids) - 1
    return range(lo, hi + 1)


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
    result = run_offline(script, events, rows.start, args.sessions)
    for entry in result.log:
        if entry.kind != "CURSOR":
            print(format_entry(entry))
    print(f"Session written to {result.directory}")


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
    web = sub.add_parser("web", help="browser demo")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--no-open", action="store_true")
    web.add_argument("--sessions", type=Path, default=SESSIONS, help="folder for session telemetry")
    args = parser.parse_args()

    if args.cmd == "build":
        build_script.main()
    elif args.cmd == "run":
        run(args, parser)
    else:
        from .server import serve

        serve(args.port, not args.no_open, args.sessions)


if __name__ == "__main__":
    main()
