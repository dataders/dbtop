"""Small text-mode drawing helpers shared by panels."""

from __future__ import annotations

from collections.abc import Mapping

from rich.table import Table
from rich.text import Text

BLOCKS = " ▁▂▃▄▅▆▇█"
EIGHTHS = " ▏▎▍▌▋▊▉"
TYPE_STYLE = {
    "model": "cyan",
    "test": "magenta",
    "seed": "green",
    "snapshot": "yellow",
    "analysis": "blue",
    "operation": "white",
}
PHASE_STYLE = {"RENDER": "cyan", "ANALYZE": "magenta", "PARSE": "green", "RUN": "yellow"}


def type_style(node_type: str) -> str:
    return TYPE_STYLE.get(node_type, "white")


def fmt_clock(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def bar(frac: float, width: int, style: str) -> Text:
    """A horizontal progress bar with 1/8-cell resolution."""
    width = max(1, width)
    frac = min(1.0, max(0.0, frac))
    full = frac * width
    n = int(full)
    part = EIGHTHS[int((full - n) * 8)].strip() if n < width else ""
    t = Text("█" * n + part, style=style)
    t.append("·" * (width - n - len(part)), style="grey23")
    return t


def column_chart(values: list[float], width: int, height: int, style: str, sqrt: bool = False) -> Text:
    """A multi-row column chart; the newest value is on the right."""
    width, height = max(1, width), max(1, height)
    values = values[-width:]
    if sqrt:
        values = [v**0.5 for v in values]
    values = [0.0] * (width - len(values)) + values
    top = max(values) or 1
    out = Text()
    for row in range(height, 0, -1):
        for v in values:
            level = v / top * height
            if level >= row:
                out.append("█", style)
            elif level > row - 1:
                out.append(BLOCKS[int((level - (row - 1)) * 8)], style)
            else:
                out.append(" ")
        if row > 1:
            out.append("\n")
    return out


def series(per_sec: Mapping[int, float], now_s: int, n: int) -> list[float]:
    """The last n one-second buckets ending at now_s."""
    return [float(per_sec.get(s, 0)) for s in range(now_s - n + 1, now_s + 1)]


def stat(label: str, value: str, sub: str, style: str = "bold white") -> Table:
    g = Table.grid()
    g.add_row(Text(label.upper(), style="grey58", no_wrap=True, overflow="ellipsis"))
    g.add_row(Text(value, style=style, no_wrap=True, overflow="ellipsis"))
    g.add_row(Text(sub, style="grey46", no_wrap=True, overflow="ellipsis"))
    return g
