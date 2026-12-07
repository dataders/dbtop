"""`dbtop dbt build ...`: run a dbt command and watch it.

dbtop starts dbt with `DBT_OTEL_FILE_NAME` set (unless the command or environment already sets an
OTEL file), so the user's command line stays exactly as typed. dbt's console output is captured
into the `console` panel and its last lines are printed again when the run ends. dbtop exits with
dbt's exit code, so it works in scripts and CI.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from collections import deque
from pathlib import Path

from rich.console import Console

from dbtop.dashboard import Dashboard
from dbtop.disk import find_project
from dbtop.sources import FollowSource

DEFAULT_OTEL_NAME = "otel.jsonl"


def _flag(cmd: list[str], name: str) -> str | None:
    """The value of `--name VALUE` or `--name=VALUE` in a command line."""
    for i, arg in enumerate(cmd):
        if arg == name and i + 1 < len(cmd):
            return cmd[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return None


def telemetry_path(cmd: list[str], env: dict[str, str], cwd: Path) -> tuple[Path, Path | None]:
    """Where dbt will write OTEL for this command, and the project directory, as dbt would resolve them."""
    project_arg = _flag(cmd, "--project-dir") or env.get("DBT_PROJECT_DIR")
    project = Path(project_arg).expanduser().resolve() if project_arg else find_project(cwd)
    base = project or cwd
    log_path = _flag(cmd, "--log-path") or env.get("DBT_LOG_PATH") or "logs"
    name = _flag(cmd, "--otel-file-name") or env.get("DBT_OTEL_FILE_NAME") or DEFAULT_OTEL_NAME
    logs = Path(log_path).expanduser()
    path = Path(name).expanduser()
    if not path.is_absolute():
        path = (logs if logs.is_absolute() else base / logs) / path
    return path, project


def run_dbt(
    cmd: list[str], dashboard: Dashboard, fps: float = 6.0, console: Console | None = None, linger: float = 1.0
) -> int:
    console = console or Console()
    env = dict(os.environ)
    if not _flag(cmd, "--otel-file-name") and "DBT_OTEL_FILE_NAME" not in env:
        env["DBT_OTEL_FILE_NAME"] = DEFAULT_OTEL_NAME
    path, project = telemetry_path(cmd, env, Path.cwd())
    if project:
        dashboard.options.setdefault("target_dir", str(project / "target"))

    lines: deque[str] = deque(maxlen=2000)
    dashboard.options["console"] = lines
    try:
        proc = subprocess.Popen(
            cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, errors="replace"
        )
    except FileNotFoundError:
        console.print(f"[red]dbtop: command not found: {cmd[0]}[/]")
        return 127

    def pump() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()

    # read the file's earlier invocations too, so the history panel is filled in
    source = FollowSource(str(path), from_start=True)
    interrupts = 0

    def stop() -> bool:
        return proc.poll() is not None and not reader.is_alive()

    from dbtop.app import run  # local import keeps `dbtop --help` fast

    while True:
        try:
            run(source, dashboard, fps=fps, console=console, stop=stop, linger=linger)
            break
        except KeyboardInterrupt:
            interrupts += 1
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT if interrupts == 1 else signal.SIGTERM)
            if interrupts >= 3:
                proc.kill()
                break
    reader.join(timeout=2)
    code = proc.wait()

    # leave dbt's summary on screen, as if dbt had run on its own
    tail = [ln.rstrip("\n") for ln in list(lines)[-12:]]
    for line in tail:
        console.print(line, markup=False, highlight=False)
    if not path.exists():
        console.print(f"[yellow]dbtop: no telemetry appeared at {path}[/]")
    return code
