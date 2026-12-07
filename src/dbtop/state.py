"""RunState: the shared model of a dbt invocation, built up from span events.

Panels read from RunState. A panel that needs something RunState doesn't track can keep its own
state by implementing `Panel.ingest` instead of growing this class.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field

from dbtop.events import NS, Event

PHASE_NODES = re.compile(r"\(nodes: (\d+)\)")


def short_type(t: str | None) -> str:
    return (t or "NODE_TYPE_OTHER").removeprefix("NODE_TYPE_").lower()


def short_phase(p: str | None) -> str:
    return (p or "").removeprefix("EXECUTION_PHASE_")


@dataclass(slots=True)
class Phase:
    name: str
    start: int
    end: int | None = None
    nodes: int = 0


@dataclass(slots=True)
class OpenNode:
    name: str
    type: str
    start: int
    unique_id: str | None


@dataclass(slots=True)
class FinishedNode:
    ms: int
    name: str
    type: str
    package: str | None
    outcome: str


@dataclass
class RunState:
    invocation: str | None = None
    start: int | None = None
    end: int | None = None
    last_ts: int = 0
    phases: dict[str, Phase] = field(default_factory=dict)
    total_nodes: int = 0
    open_nodes: dict[str, OpenNode] = field(default_factory=dict)  # span_id -> node
    waiting: dict[str, str | None] = field(default_factory=dict)  # thread-pool-wait span_id -> unique_id
    done: int = 0
    started_by_type: Counter = field(default_factory=Counter)
    done_by_type: Counter = field(default_factory=Counter)
    outcomes: Counter = field(default_factory=Counter)
    warnings: int = 0
    evaluated: Counter = field(default_factory=Counter)  # phase -> nodes evaluated
    done_per_sec: Counter = field(default_factory=Counter)
    running_per_sec: dict[int, int] = field(default_factory=dict)
    queued_per_sec: dict[int, int] = field(default_factory=dict)
    queries: int = 0
    open_queries: int = 0
    queries_per_sec: Counter = field(default_factory=Counter)
    by_package: Counter = field(default_factory=Counter)
    finished: list[FinishedNode] = field(default_factory=list)
    recent: deque = field(default_factory=lambda: deque(maxlen=200))

    # ------------------------------------------------------------------ derived
    @property
    def started(self) -> bool:
        return self.start is not None

    @property
    def running(self) -> int:
        return max(0, len(self.open_nodes) - len(self.waiting))

    @property
    def queued(self) -> int:
        return len(self.waiting)

    def sec(self, ts: int) -> int:
        """Seconds since the invocation started (bucket index for time series)."""
        return (ts - (self.start or ts)) // NS

    def slowest(self, n: int) -> list[FinishedNode]:
        return sorted(self.finished, key=lambda f: f.ms, reverse=True)[:n]

    # ------------------------------------------------------------------- ingest
    def ingest(self, ev: Event) -> bool:
        """Apply one event. Returns True when it starts a new invocation (state was reset)."""
        if ev.ts:
            self.last_ts = max(self.last_ts, ev.ts)
        name = ev.name

        if name.startswith("dbt invocation"):
            if ev.is_start:
                self.__init__()  # a new run replaces the old one
                self.invocation, self.start, self.last_ts = name, ev.start, ev.start
                return True
            self.end = ev.end
        elif name.startswith("Phase:"):
            self._phase(ev)
        elif name.startswith("Node processed"):
            self._node(ev)
        elif name.startswith("Thread pool wait"):
            if ev.is_start:
                self.waiting[ev.span_id] = ev.attrs.get("unique_id")
            else:
                self.waiting.pop(ev.span_id, None)
            self._sample(ev.ts)
        elif name.startswith("Node evaluated"):
            if not ev.is_start:
                self.evaluated[short_phase(ev.attrs.get("phase"))] += 1
        elif name.startswith("Query"):
            if ev.is_start:
                self.queries += 1
                self.open_queries += 1
                self.queries_per_sec[self.sec(ev.start)] += 1
            else:
                self.open_queries = max(0, self.open_queries - 1)
        return False

    def _phase(self, ev: Event) -> None:
        pname = ev.name.removeprefix("Phase: ").split(" ")[0]
        phase = self.phases.setdefault(pname, Phase(pname, ev.start))
        if m := PHASE_NODES.search(ev.name):
            phase.nodes = int(m.group(1))
        if not ev.is_start:
            phase.end = ev.end

    def _node(self, ev: Event) -> None:
        a = ev.attrs
        ntype = short_type(a.get("node_type"))
        if a.get("node_count_total"):
            self.total_nodes = int(a["node_count_total"])
        if ev.is_start:
            self.open_nodes[ev.span_id] = OpenNode(a.get("name") or ev.name, ntype, ev.start, a.get("unique_id"))
            self.started_by_type[ntype] += 1
        else:
            self.open_nodes.pop(ev.span_id, None)
            self.done += 1
            self.done_by_type[ntype] += 1
            outcome = (a.get("node_outcome") or "NODE_OUTCOME_UNKNOWN").removeprefix("NODE_OUTCOME_").lower()
            self.outcomes[outcome] += 1
            detail = a.get("node_evaluation_detail") or {}
            if "NO_WARNINGS" not in str(detail.get("node_warning_outcome", "NO_WARNINGS")):
                self.warnings += 1
            self.done_per_sec[self.sec(ev.ts)] += 1
            parts = (a.get("unique_id") or "").split(".")
            package = parts[1] if len(parts) > 2 else None
            if package:
                self.by_package[package] += 1
            ms = int(a.get("duration_ms") or ((ev.end or ev.start) - ev.start) // 1_000_000)
            node = FinishedNode(ms, a.get("name") or ev.name, ntype, package, outcome)
            self.finished.append(node)
            self.recent.append(node)
        self._sample(ev.ts)

    def _sample(self, ts: int) -> None:
        if self.start and ts:
            s = self.sec(ts)
            self.running_per_sec[s] = max(self.running_per_sec.get(s, 0), self.running)
            self.queued_per_sec[s] = max(self.queued_per_sec.get(s, 0), self.queued)
