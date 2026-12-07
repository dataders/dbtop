"""Turn a layout spec into panels, feed them events, and compose frames.

A layout spec lists rows top to bottom, separated by "/"; panels within a row are separated by ",":

    "header / progress,phases / activity / running,slowest / caches,history"
"""

from __future__ import annotations

from typing import Any

from rich.layout import Layout
from rich.panel import Panel as Box

from dbtop import registry
from dbtop.events import Event
from dbtop.panels.base import Context, Panel
from dbtop.state import InvocationSummary, RunState

DEFAULT_LAYOUT = "header / progress,phases / activity / running,slowest / caches,history"
# used by `dbtop dbt ...`, where dbt's own console output is captured into the `console` panel
RUN_LAYOUT = "header / progress,phases / activity / running,console / caches,history"
BORDER = 2  # one column of border on each side...
PADDING = 2  # ...plus one column of padding on each side
BOX_STYLE = {"border_style": "grey35", "title_align": "left", "padding": (0, 1)}


def parse_layout(spec: str) -> list[list[str]]:
    rows = [[name.strip() for name in row.split(",") if name.strip()] for row in spec.split("/")]
    rows = [r for r in rows if r]
    if not rows:
        raise ValueError("layout spec is empty")
    for row in rows:
        for name in row:
            registry.get(name)  # raises KeyError listing the available panels
    return rows


class Dashboard:
    """Holds the current RunState, the history of earlier invocations, and the panels."""

    def __init__(self, layout: str = DEFAULT_LAYOUT, options: dict[str, Any] | None = None) -> None:
        self.rows: list[list[Panel]] = [[registry.get(n)() for n in row] for row in parse_layout(layout)]
        self.state = RunState()
        self.history: list[InvocationSummary] = []  # finished invocations, oldest first
        self.options: dict[str, Any] = dict(options or {})

    @property
    def panels(self) -> list[Panel]:
        return [p for row in self.rows for p in row]

    def reset(self) -> None:
        """Forget everything, e.g. when the telemetry file was replaced."""
        self.state = RunState()
        self.history.clear()
        for p in self.panels:
            p.reset()

    def ingest(self, ev: Event) -> None:
        previous = self.state.summary() if self.state.started else None
        if self.state.ingest(ev):  # a new invocation started
            if previous:
                self.history.append(previous)
            for p in self.panels:
                p.reset()
        for p in self.panels:
            p.ingest(ev, self.state)

    def render(self, now_ns: int, width: int, height: int) -> Layout:
        base = Context(self.state, now_ns, width, height, history=self.history, options=self.options)
        # 1. ask each row how tall it wants to be; rows with a flexible panel share what's left
        wanted: list[int | None] = []
        for row in self.rows:
            ctx = base.with_width(width // len(row) - BORDER - PADDING)
            heights = [p.height(ctx) for p in row]
            wanted.append(None if None in heights else max(heights))
        flexible = [i for i, h in enumerate(wanted) if h is None]
        spare = max(0, height - sum(h for h in wanted if h is not None))
        sizes = [h if h is not None else 0 for h in wanted]
        for n, i in enumerate(flexible):
            sizes[i] = spare // len(flexible) + (1 if n < spare % len(flexible) else 0)
        # 2. render every panel knowing its real size
        root = Layout()
        children = []
        for row, size in zip(self.rows, sizes, strict=True):
            ctx = base.with_size(width // len(row) - BORDER - PADDING, size - 2)
            cells = [Layout(Box(p.render(ctx), title=p.title_for(ctx), **BOX_STYLE)) for p in row]
            row_layout = Layout(size=max(size, 0))
            row_layout.split_row(*cells)
            children.append(row_layout)
        root.split_column(*children)
        return root
