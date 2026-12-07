"""The Panel interface. Subclass it, decorate with @dbtop.register, and name it in --layout."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar

from rich.console import RenderableType

from dbtop.events import NS, Event
from dbtop.state import InvocationSummary, RunState
from dbtop.widgets import series


@dataclass(frozen=True)
class Context:
    """Everything a panel needs to draw one frame.

    `width` and `height` are the panel's inner size in cells (inside its border and padding);
    `height` is 0 while the dashboard is still asking panels how tall they want to be.
    `screen_height` is the whole terminal's height, useful for scaling charts.
    `history` lists the invocations that finished before the current one, oldest first.
    `options` carries settings from the command line, e.g. `target_dir` and `console`.
    """

    state: RunState
    now_ns: int
    width: int
    screen_height: int
    height: int = 0
    history: Sequence[InvocationSummary] = ()
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def now(self) -> int:
        """The frame's clock: frozen at the invocation's end once it has finished."""
        st = self.state
        if st.end:
            return st.end
        return max(self.now_ns, st.last_ts)

    @property
    def now_s(self) -> int:
        return self.state.sec(self.now) if self.state.started else 0

    @property
    def elapsed(self) -> float:
        return (self.now - self.state.start) / NS if self.state.started else 0.0

    @property
    def total(self) -> int:
        return self.state.total_nodes or max(self.state.done, 1)

    @property
    def fraction(self) -> float:
        return min(1.0, self.state.done / self.total) if self.total else 0.0

    def rate(self, window: int = 10) -> float:
        """Nodes finished per second, averaged over the last `window` seconds."""
        return sum(series(self.state.done_per_sec, self.now_s, window)) / window

    @property
    def eta(self) -> float | None:
        rate = self.rate()
        left = self.total - self.state.done
        return left / rate if rate > 0 and left > 0 else None

    @property
    def current_phase(self) -> str:
        running = [p.name for p in self.state.phases.values() if p.end is None]
        if running:
            return running[-1]
        return "DONE" if self.state.end else "—"

    def with_width(self, width: int) -> Context:
        return replace(self, width=max(1, width))

    def with_size(self, width: int, height: int) -> Context:
        return replace(self, width=max(1, width), height=max(1, height))


class Panel:
    """A dashboard panel.

    - `name` is how the panel is referred to in a layout spec.
    - `height()` returns the rows the panel needs *including* its border, or None to share the
      leftover space with other flexible rows.
    - `ingest()` and `reset()` let a panel keep state of its own beyond RunState.
    """

    name: ClassVar[str] = ""
    title: ClassVar[str] = ""
    description: ClassVar[str] = ""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Called at construction and whenever a new dbt invocation starts."""

    def ingest(self, ev: Event, state: RunState) -> None:
        """Called for every span event, after RunState has applied it."""

    def height(self, ctx: Context) -> int | None:
        return None

    def title_for(self, ctx: Context) -> str:
        return self.title or self.name

    def render(self, ctx: Context) -> RenderableType:
        raise NotImplementedError
