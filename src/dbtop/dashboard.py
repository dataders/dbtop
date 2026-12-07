"""Turn a layout spec into panels, feed them events, and compose frames.

A layout spec lists rows top to bottom, separated by "/"; panels within a row are separated by ",":

    "header / progress,phases / activity / running,slowest,packages"
"""

from __future__ import annotations

from rich.layout import Layout
from rich.panel import Panel as Box

from dbtop import registry
from dbtop.events import Event
from dbtop.panels.base import Context, Panel
from dbtop.state import RunState

DEFAULT_LAYOUT = "header / progress,phases / activity / running,slowest,packages"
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
    def __init__(self, layout: str = DEFAULT_LAYOUT) -> None:
        self.rows: list[list[Panel]] = [[registry.get(n)() for n in row] for row in parse_layout(layout)]
        self.state = RunState()

    @property
    def panels(self) -> list[Panel]:
        return [p for row in self.rows for p in row]

    def reset(self) -> None:
        self.state = RunState()
        for p in self.panels:
            p.reset()

    def ingest(self, ev: Event) -> None:
        if self.state.ingest(ev):  # a new invocation started; panels drop their own state too
            for p in self.panels:
                p.reset()
        for p in self.panels:
            p.ingest(ev, self.state)

    def render(self, now_ns: int, width: int, height: int) -> Layout:
        base = Context(self.state, now_ns, width, height)
        root = Layout()
        children = []
        for row in self.rows:
            cell_width = width // len(row) - BORDER - PADDING
            ctx = base.with_width(cell_width)
            heights = [p.height(ctx) for p in row]
            cells = [Layout(Box(p.render(ctx), title=p.title_for(ctx), **BOX_STYLE)) for p in row]
            row_layout = Layout(ratio=1) if None in heights else Layout(size=max(heights))
            row_layout.split_row(*cells)
            children.append(row_layout)
        root.split_column(*children)
        return root
