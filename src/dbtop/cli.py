"""dbtop command line."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console

from dbtop import __version__, demo, events, registry
from dbtop.app import run, snapshot
from dbtop.dashboard import DEFAULT_LAYOUT, RUN_LAYOUT, Dashboard
from dbtop.disk import find_project
from dbtop.runner import run_dbt, telemetry_path
from dbtop.sources import FollowSource, ReplaySource

EPILOG = f"""
examples:
  dbtop dbt build -s my_model+     run a dbt command and watch it
  dbtop                            watch this project: every dbt run that writes telemetry, plus history
  dbtop --replay 8                 replay this project's recorded runs at 8x
  dbtop --demo                     watch a synthetic run
  dbtop --layout "header / activity / running,history"
  dbtop --list-panels

To watch dbt runs you start yourself (from an editor, another pane, a script), turn telemetry on once:
  export DBT_OTEL_FILE_NAME=otel.jsonl       # dbt v2 then appends every run to <project>/logs/otel.jsonl

layout spec: rows separated by "/", panels within a row by ",". Defaults:
  watching:   "{DEFAULT_LAYOUT}"
  dbtop dbt:  "{RUN_LAYOUT}"
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="dbtop",
        usage="dbtop [options] [dbt COMMAND ...]",
        description="htop for dbt: a live dashboard for dbt v2 runs, driven by OpenTelemetry.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("command", nargs=argparse.REMAINDER, help="a dbt command to run and watch, e.g. dbt build")
    ap.add_argument("-f", "--file", help="telemetry file to read (default: <project>/logs/otel.jsonl)")
    ap.add_argument("--project-dir", help="dbt project directory (default: nearest dbt_project.yml)")
    ap.add_argument("--tail", action="store_true", help="skip runs already in the file; show only new ones")
    ap.add_argument("--replay", type=float, metavar="SPEED", help="replay recorded runs at SPEED x real time")
    ap.add_argument("--demo", action="store_true", help="show a synthetic run instead of real telemetry")
    ap.add_argument("--layout", help="panel layout spec (see below)")
    ap.add_argument("--fps", type=float, default=6.0, help="frames per second (default: 6)")
    ap.add_argument("--list-panels", action="store_true", help="list available panels and exit")
    ap.add_argument("--snapshot", action="store_true", help="print one frame of the recorded runs and exit")
    ap.add_argument("--width", type=int, help="snapshot width (default: terminal width)")
    ap.add_argument("--height", type=int, help="snapshot height (default: terminal height)")
    ap.add_argument("--version", action="version", version=f"dbtop {__version__}")
    return ap


def _resolve_file(args: argparse.Namespace) -> tuple[Path, Path | None]:
    """The telemetry file to read and the project it belongs to."""
    if args.file:
        path = Path(args.file).expanduser().resolve()
        project = Path(args.project_dir).resolve() if args.project_dir else find_project(path.parent)
        return path, project
    cmd = ["--project-dir", args.project_dir] if args.project_dir else []
    return telemetry_path(cmd, dict(os.environ), Path.cwd())


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    # `dbtop path/to/otel.jsonl [options]` reads that file
    if command and command[0].endswith(".jsonl") and not args.file:
        args = parser.parse_args([*command[1:], "--file", command[0]])
        command = list(args.command)

    if args.list_panels:
        for name, cls in sorted(registry.available().items()):
            print(f"{name:<10} {cls.description}")
        return 0

    layout = args.layout or (RUN_LAYOUT if command else DEFAULT_LAYOUT)
    try:
        dashboard = Dashboard(layout)
    except (KeyError, ValueError) as exc:
        print(f"dbtop: {exc.args[0] if exc.args else exc}", file=sys.stderr)
        return 2

    if command:
        if args.project_dir and "--project-dir" not in command:
            command += ["--project-dir", args.project_dir]
        return run_dbt(command, dashboard, fps=args.fps)

    path, project = (None, None) if args.demo else _resolve_file(args)
    if project:
        dashboard.options["target_dir"] = str(project / "target")
    if path:
        dashboard.options["file"] = str(path)

    if args.snapshot:
        if not args.demo and not path.exists():
            print(f"dbtop: no telemetry at {path}", file=sys.stderr)
            return 1
        evs = demo.generate() if args.demo else events.load(str(path))
        snapshot(evs, dashboard, Console(width=args.width, height=args.height))
        return 0

    if args.demo:
        source = ReplaySource(demo.generate(), speed=args.replay or 2.0)
    elif args.replay:
        if not path.exists():
            print(f"dbtop: no telemetry at {path}", file=sys.stderr)
            return 1
        source = ReplaySource(events.load(str(path)), speed=args.replay)
    else:
        source = FollowSource(str(path), from_start=not args.tail)

    try:
        run(source, dashboard, fps=args.fps)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
