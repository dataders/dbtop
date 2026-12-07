"""The render loop, plus a one-shot snapshot mode for CI, docs and debugging."""

from __future__ import annotations

import time

from rich.console import Console
from rich.live import Live

from dbtop.dashboard import Dashboard
from dbtop.sources import Source


def run(source: Source, dashboard: Dashboard, fps: float = 6.0, console: Console | None = None) -> None:
    frame = 1.0 / fps
    with Live(console=console, screen=True, auto_refresh=False, redirect_stderr=False) as live:
        last = 0.0
        while True:
            events, reset = source.poll()
            if reset:
                dashboard.reset()
            for ev in events:
                dashboard.ingest(ev)
            if time.monotonic() - last >= frame:
                size = live.console.size
                live.update(dashboard.render(source.now(), size.width, size.height), refresh=True)
                last = time.monotonic()
            if source.idle:
                time.sleep(min(0.05, frame))


def snapshot(events: list, dashboard: Dashboard, console: Console) -> None:
    """Ingest every event, then print the final frame once."""
    for ev in events:
        dashboard.ingest(ev)
    now = max((e.ts for e in events), default=time.time_ns())
    width, height = console.size
    console.print(dashboard.render(now, width, height), height=height)
