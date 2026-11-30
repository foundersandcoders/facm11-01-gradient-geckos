from __future__ import annotations

import argparse

from . import build_script
from .cue_agent import CueAgent
from .log import format_entry
from .model import load_script
from .orchestrator import Orchestrator
from .sim import NOISE, simulate


def scene_rows(script, first: str | None, last: str | None) -> range:
    ids = [r.scene_id for r in script.rows]
    lo = ids.index(first) if first else 0
    hi = len(ids) - 1 - ids[::-1].index(last) if last else len(ids) - 1
    return range(lo, hi + 1)


def run(args) -> None:
    script = load_script()
    rows = scene_rows(script, args.first, args.last)
    sim = simulate(script, noise=args.noise, seed=args.seed, rows=rows)
    orch = Orchestrator(script, CueAgent(script), start_idx=script.first_spoken(rows.start))
    for entry in orch.run(sim.events):
        if entry.kind != "CURSOR":
            print(format_entry(entry))


def main() -> None:
    parser = argparse.ArgumentParser(prog="cuemvp")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="rebuild data/script.json from the script in assets/")
    sim = sub.add_parser("run", help="run a simulated show and print each cue")
    sim.add_argument("--from", dest="first")
    sim.add_argument("--to", dest="last")
    sim.add_argument("--noise", default="low", choices=list(NOISE))
    sim.add_argument("--seed", type=int, default=0)
    web = sub.add_parser("web", help="browser demo")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--no-open", action="store_true")
    args = parser.parse_args()

    if args.cmd == "build":
        build_script.main()
    elif args.cmd == "run":
        run(args)
    else:
        from .server import serve

        serve(args.port, not args.no_open)


if __name__ == "__main__":
    main()
