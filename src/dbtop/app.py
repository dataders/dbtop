"""The render loop, plus a one-shot snapshot mode for CI, docs and debugging."""

from __future__ import annotations

import time
from collections.abc import Callable

from rich.console import Console
from rich.live import Live

from dbtop.dashboard import Dashboard
from dbtop.sources import Source


def _drain(source: Source, dashboard: Dashboard) -> None:
    events, reset = source.poll()
    if reset:
        dashboard.reset()
    for ev in events:
        dashboard.ingest(ev)


def run(
    source: Source,
    dashboard: Dashboard,
    fps: float = 6.0,
    console: Console | None = None,
    stop: Callable[[], bool] | None = None,
    linger: float = 0.0,
) -> None:
    """Draw frames until interrupted, or until `stop()` returns True (then show the final frame for `linger` s)."""
    frame = 1.0 / fps
    with Live(console=console, screen=True, auto_refresh=False, redirect_stderr=False) as live:

        def draw() -> None:
            size = live.console.size
            live.update(dashboard.render(source.now(), size.width, size.height), refresh=True)

        last = 0.0
        while True:
            _drain(source, dashboard)
            if time.monotonic() - last >= frame:
                draw()
                last = time.monotonic()
            if stop is not None and stop():
                for _ in range(1000):  # read what the finished process wrote last
                    _drain(source, dashboard)
                    if source.idle:
                        break
                draw()
                time.sleep(linger)
                return
            if source.idle:
                time.sleep(min(0.05, frame))


def snapshot(events: list, dashboard: Dashboard, console: Console) -> None:
    """Ingest every event, then print the final frame once."""
    for ev in events:
        dashboard.ingest(ev)
    now = max((e.ts for e in events), default=time.time_ns())
    width, height = console.size
    console.print(dashboard.render(now, width, height), height=height)
