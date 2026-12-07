"""dbtop command line."""

from __future__ import annotations

import argparse
import sys

from rich.console import Console

from dbtop import __version__, demo, events, registry
from dbtop.app import run, snapshot
from dbtop.dashboard import DEFAULT_LAYOUT, Dashboard
from dbtop.sources import FollowSource, ReplaySource

EPILOG = f"""
Produce telemetry with:  dbt build --otel-file-name otel.jsonl   (written to logs/otel.jsonl)

layout spec: rows separated by "/", panels within a row by ",". Default:
  "{DEFAULT_LAYOUT}"

examples:
  dbtop                                  follow logs/otel.jsonl as dbt writes it
  dbtop --replay 8 logs/otel.jsonl       replay a finished run at 8x
  dbtop --demo                           watch a synthetic run
  dbtop --layout "header / activity / recent,slowest"
  dbtop --list-panels
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="dbtop",
        description="htop for dbt: a live dashboard for dbt Fusion runs, driven by OpenTelemetry.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("path", nargs="?", default="logs/otel.jsonl", help="otel jsonl file (default: logs/otel.jsonl)")
    ap.add_argument("--replay", type=float, metavar="SPEED", help="replay a finished file at SPEED x real time")
    ap.add_argument("--from-start", action="store_true", help="when following, read what is already in the file")
    ap.add_argument("--demo", action="store_true", help="show a synthetic run instead of reading a file")
    ap.add_argument("--layout", default=DEFAULT_LAYOUT, help="panel layout spec (see below)")
    ap.add_argument("--fps", type=float, default=6.0, help="frames per second (default: 6)")
    ap.add_argument("--list-panels", action="store_true", help="list available panels and exit")
    ap.add_argument("--snapshot", action="store_true", help="print the final frame of a finished run and exit")
    ap.add_argument("--width", type=int, help="snapshot width (default: terminal width)")
    ap.add_argument("--height", type=int, help="snapshot height (default: terminal height)")
    ap.add_argument("--version", action="version", version=f"dbtop {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_panels:
        for name, cls in sorted(registry.available().items()):
            print(f"{name:<10} {cls.description}")
        return 0

    try:
        dashboard = Dashboard(args.layout)
    except (KeyError, ValueError) as exc:
        print(f"dbtop: {exc.args[0] if exc.args else exc}", file=sys.stderr)
        return 2

    if args.snapshot:
        evs = demo.generate() if args.demo else events.load(args.path)
        console = Console(width=args.width, height=args.height)
        snapshot(evs, dashboard, console)
        return 0

    if args.demo:
        source = ReplaySource(demo.generate(), speed=args.replay or 1.0)
    elif args.replay:
        source = ReplaySource(events.load(args.path), speed=args.replay)
    else:
        source = FollowSource(args.path, from_start=args.from_start)

    try:
        run(source, dashboard, fps=args.fps)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
