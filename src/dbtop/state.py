"""RunState: the shared model of one dbt invocation, built up from events.

Panels read from RunState. A panel that needs something RunState doesn't track can keep its own
state by implementing `Panel.ingest` instead of growing this class.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field

from dbtop.events import NS, Event

PHASE_NODES = re.compile(r"\(nodes: (\d+)\)")
QUERY_CACHE = re.compile(r"Query Cache Phase '(\w+)' - (\w+) node")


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


@dataclass(slots=True)
class OpItem:
    target: str
    start: int
    end: int | None = None


@dataclass(slots=True)
class Operation:
    """A dbt `GenericOp`: a batch step such as downloading relations or schemas into a cache."""

    op_id: str  # e.g. hydrate_relation_cache, hydrate_schema_cache_deferred
    label: str  # e.g. "downloading deferred relations"
    start: int
    end: int | None = None
    total: int = 0
    items: list[OpItem] = field(default_factory=list)

    @property
    def ms(self) -> int:
        return ((self.end or self.start) - self.start) // 1_000_000

    @property
    def done(self) -> int:
        return sum(1 for i in self.items if i.end)


@dataclass(slots=True)
class InvocationSummary:
    invocation_id: str
    command: str
    start: int
    end: int | None
    ok: bool | None  # None while running
    nodes: int
    errors: int
    warnings: int
    queries: int
    cache_hits: int
    cache_misses: int

    @property
    def seconds(self) -> float | None:
        return (self.end - self.start) / NS if self.end else None


@dataclass
class RunState:
    invocation: str | None = None
    invocation_id: str | None = None
    command: str = ""
    start: int | None = None
    end: int | None = None
    ok: bool | None = None
    reported_errors: int | None = None
    reported_warnings: int | None = None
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
    operations: dict[str, Operation] = field(default_factory=dict)  # span_id -> op
    query_cache_enabled: bool = False
    query_cache: Counter = field(default_factory=Counter)  # "fetched"/"missed"/... -> count
    _cache_flag_pending: bool = False  # "Query Cache Enabled" is logged just before the invocation span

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

    @property
    def cache_hits(self) -> int:
        return self.query_cache["fetched"]

    @property
    def cache_misses(self) -> int:
        return self.query_cache["missed"]

    def sec(self, ts: int) -> int:
        """Seconds since the invocation started (bucket index for time series)."""
        return (ts - (self.start or ts)) // NS

    def operations_by(self, prefix: str) -> list[Operation]:
        return [op for op in self.operations.values() if op.op_id.startswith(prefix)]

    def summary(self) -> InvocationSummary:
        return InvocationSummary(
            invocation_id=self.invocation_id or "",
            command=self.command,
            start=self.start or 0,
            end=self.end,
            ok=self.ok,
            nodes=self.done,
            errors=self.reported_errors if self.reported_errors is not None else self.outcomes["error"],
            warnings=self.reported_warnings if self.reported_warnings is not None else self.warnings,
            queries=self.queries,
            cache_hits=self.cache_hits,
            cache_misses=self.cache_misses,
        )

    # ------------------------------------------------------------------- ingest
    def ingest(self, ev: Event) -> bool:
        """Apply one event. Returns True when it starts a new invocation (state was reset)."""
        if ev.ts:
            self.last_ts = max(self.last_ts, ev.ts)
        name = ev.name

        if ev.is_log:
            self._log(ev)
        elif name.startswith("dbt invocation"):
            if ev.is_start:
                cache_flag = self._cache_flag_pending
                self.__init__()  # a new run replaces the old one
                self.invocation, self.start, self.last_ts = name, ev.start, ev.start
                self.query_cache_enabled = cache_flag
                self.invocation_id = ev.attrs.get("invocation_id") or name.partition("(")[2].rstrip(")")
                self.command = ev.attrs.get("raw_command") or ""
                return True
            self._invocation_end(ev)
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
            if ev.is_end:
                self.evaluated[short_phase(ev.attrs.get("phase"))] += 1
        elif name.startswith("Query"):
            if ev.is_start:
                self.queries += 1
                self.open_queries += 1
                self.queries_per_sec[self.sec(ev.start)] += 1
            else:
                self.open_queries = max(0, self.open_queries - 1)
        elif name.startswith("GenericOpItem"):
            self._op_item(ev)
        elif name.startswith("GenericOp"):
            self._op(ev)
        return False

    def _log(self, ev: Event) -> None:
        if ev.body.startswith("Query Cache Enabled"):
            self._cache_flag_pending = True  # applies to the invocation about to start
            if self.started and self.end is None:
                self.query_cache_enabled = True
        elif m := QUERY_CACHE.match(ev.body):
            self.query_cache_enabled = True
            self.query_cache[m.group(2).lower()] += 1

    def _invocation_end(self, ev: Event) -> None:
        self.end = ev.end
        self._cache_flag_pending = False
        metrics = ev.attrs.get("metrics") or {}
        if "total_errors" in metrics:
            self.reported_errors = int(metrics["total_errors"])
        if "total_warnings" in metrics:
            self.reported_warnings = int(metrics["total_warnings"])
        self.command = ev.attrs.get("raw_command") or self.command
        if ev.status_code == 2 or (self.reported_errors or 0) > 0:
            self.ok = False
        else:
            self.ok = True

    def _phase(self, ev: Event) -> None:
        pname = ev.name.removeprefix("Phase: ").split(" ")[0]
        phase = self.phases.setdefault(pname, Phase(pname, ev.start))
        if m := PHASE_NODES.search(ev.name):
            phase.nodes = int(m.group(1))
        if ev.is_end:
            phase.end = ev.end

    def _op(self, ev: Event) -> None:
        a = ev.attrs
        op = self.operations.get(ev.span_id)
        if op is None:
            op = Operation(a.get("operation_id") or "", a.get("display_action") or ev.name, ev.start)
            self.operations[ev.span_id] = op
        if a.get("item_count_total"):
            op.total = int(a["item_count_total"])
        if ev.is_end:
            op.end = ev.end

    def _op_item(self, ev: Event) -> None:
        op = self.operations.get(ev.parent_span_id)
        if op is None:  # fall back to the latest operation with the same id
            op_id = ev.attrs.get("operation_id") or ""
            matches = [o for o in self.operations.values() if o.op_id == op_id]
            if not matches:
                return
            op = matches[-1]
        target = ev.attrs.get("target") or ev.name
        if ev.is_start:
            op.items.append(OpItem(target, ev.start))
        else:
            for item in reversed(op.items):
                if item.target == target and item.end is None:
                    item.end = ev.end
                    break
            else:
                op.items.append(OpItem(target, ev.start, ev.end))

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
