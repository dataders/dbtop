"""An example third-party dbtop panel.

Install it next to dbtop (`uv tool install dbtop --with ./examples/dbtop-errors`), then:

    dbtop --layout "header / progress,errors / activity / running,slowest"
"""

from __future__ import annotations

from rich.table import Table
from rich.text import Text

from dbtop import Context, Event, Panel, RunState


class Errors(Panel):
    name = "errors"
    description = "Nodes that failed or raised warnings (example plugin)"

    def reset(self) -> None:
        self.problems: list[tuple[str, str]] = []  # (outcome, node name)

    def ingest(self, ev: Event, state: RunState) -> None:
        if ev.is_start or not ev.name.startswith("Node processed"):
            return
        outcome = (ev.attrs.get("node_outcome") or "").removeprefix("NODE_OUTCOME_").lower()
        warning = "NO_WARNINGS" not in str(
            (ev.attrs.get("node_evaluation_detail") or {}).get("node_warning_outcome", "NO_WARNINGS")
        )
        if outcome not in ("success", ""):
            self.problems.append((outcome, ev.attrs.get("name") or ev.name))
        elif warning:
            self.problems.append(("warn", ev.attrs.get("name") or ev.name))

    def title_for(self, ctx: Context) -> str:
        return f"errors & warnings ({len(self.problems)})"

    def render(self, ctx: Context) -> Table:
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=7, no_wrap=True)
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 8))
        for outcome, name in self.problems[-20:]:
            grid.add_row(Text(outcome, style="yellow" if outcome == "warn" else "bold red"), Text(name))
        if not self.problems:
            grid.add_row(Text("none", style="green"), Text(""))
        return grid
