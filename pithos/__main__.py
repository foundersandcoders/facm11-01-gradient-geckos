import argparse
import asyncio
from pathlib import Path

from pithos.io.sim import SimInput, SimOutput
from pithos.log import JsonlLog
from pithos.runner import ShowRunner
from pithos.show import load_show


def main() -> None:
    parser = argparse.ArgumentParser(prog="pithos")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="run a show")
    run_parser.add_argument("show", type=Path)
    run_parser.add_argument(
        "--sim",
        action="store_true",
        help="run with scripted events and printed output",
    )
    run_parser.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="show seconds per real second (1 = wall clock, 0 = instant)",
    )
    run_parser.add_argument(
        "--voice",
        action="store_true",
        help="read spoken lines aloud with the system text-to-speech voice",
    )
    args = parser.parse_args()

    if args.command == "run":
        if not args.sim:
            parser.error("this iteration supports simulated runs only; pass --sim")
        asyncio.run(run_simulation(args.show, args.speed, args.voice))


async def run_simulation(
    show_path: Path, speed: float = 1.0, voice: bool = False
) -> None:
    show = load_show(show_path)
    input_adapter = SimInput.from_file(show.directory / "sim_events.jsonl")
    output_adapter = SimOutput(voice)
    with JsonlLog(Path("show.jsonl")) as show_log:
        runner = ShowRunner(
            show, input_adapter, output_adapter, show_log, speed
        )
        await runner.run()
    print("Show log written to show.jsonl")


if __name__ == "__main__":
    main()
