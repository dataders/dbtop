"""A synthetic dbt Fusion run, shaped like the real OTEL output.

Used by `dbtop --demo`, the tests and the README, so nothing from a real project is needed.
"""

from __future__ import annotations

import heapq
import itertools
import json
import random
from typing import Any

from dbtop.events import NS, Event, from_record

PACKAGES = [("jaffle_shop", 0.6), ("stripe", 0.15), ("hubspot", 0.12), ("snowplow", 0.13)]
TYPES = [  # type, weight, mean seconds, materialization
    ("test", 0.55, 0.3, "TEST"),
    ("model", 0.35, 1.4, "TABLE"),
    ("snapshot", 0.04, 3.0, "SNAPSHOT"),
    ("seed", 0.03, 0.8, "SEED"),
    ("analysis", 0.03, 0.2, "ANALYSIS"),
]
WORDS = "orders customers payments sessions events accounts invoices products refunds users".split()


def generate_records(nodes: int = 800, workers: int = 16, seed: int = 7, t0: int = 1_767_225_600 * NS) -> list[dict]:
    rng = random.Random(seed)
    ids = itertools.count(1)
    recs: list[dict[str, Any]] = []

    def at(sec: float) -> int:
        return t0 + int(sec * NS)

    def span(name: str, start: float, end: float, attrs: dict, end_attrs: dict | None = None, parent=None) -> str:
        sid = f"{next(ids):016x}"
        common = {"span_id": sid, "parent_span_id": parent, "span_name": name, "trace_id": "0" * 32}
        recs.append(
            {
                "record_type": "SpanStart",
                **common,
                "start_time_unix_nano": str(at(start)),
                "end_time_unix_nano": None,
                "attributes": attrs,
            }
        )
        recs.append(
            {
                "record_type": "SpanEnd",
                **common,
                "start_time_unix_nano": str(at(start)),
                "end_time_unix_nano": str(at(end)),
                "attributes": {**attrs, **(end_attrs or {})},
            }
        )
        return sid

    def phase(name: str, start: float, end: float, count: int | None = None) -> None:
        label = f"Phase: {name}" + (f" (nodes: {count})" if count else "")
        span(label, start, end, {"phase": f"EXECUTION_PHASE_{name}"})

    phase("LOAD_PROJECT", 0.0, 0.1)
    phase("PARSE", 0.1, 2.5, nodes)
    phase("SCHEDULE", 2.5, 2.55)
    phase("DEFER_HYDRATION", 2.55, 4.0)
    for i in range(3):
        span("Query executed", 2.6 + i * 0.3, 3.0 + i * 0.3, {"query_description": "list_relations_in_parallel"})
    phase("TASK_GRAPH_BUILD", 4.0, 4.05)
    phase("ON_RUN_START", 4.05, 4.6, 1)
    span("Query executed", 4.1, 4.5, {"query_description": "on-run-start hook"})

    render_start = 4.6
    free = [render_start] * workers  # min-heap of when each worker is next free
    ends: list[float] = []
    render_ends: list[float] = []
    for i in range(nodes):
        ntype, _, mean, mat = rng.choices(TYPES, weights=[t[1] for t in TYPES])[0]
        pkg = rng.choices([p for p, _ in PACKAGES], weights=[w for _, w in PACKAGES])[0]
        name = f"{'stg' if ntype == 'model' and rng.random() < 0.5 else ntype}_{pkg}__{rng.choice(WORDS)}_{i}"
        uid = f"{ntype}.{pkg}.{name}"
        queued_at = render_start + i * 0.0005
        ready_at = render_start + (i / nodes) * 6  # downstream nodes wait on upstream ones
        dur = rng.expovariate(1 / mean) + (12 * rng.random() if rng.random() < 0.02 else 0)
        worker_free = heapq.heappop(free)
        begin = max(worker_free, ready_at, queued_at)
        end = begin + dur
        heapq.heappush(free, end)
        ends.append(end)
        render_ends.append(begin + dur * 0.6)
        outcome = "NODE_OUTCOME_ERROR" if rng.random() < 0.005 else "NODE_OUTCOME_SUCCESS"
        warn = "NODE_WARNING_OUTCOME_WARNINGS" if rng.random() < 0.01 else "NODE_WARNING_OUTCOME_NO_WARNINGS"
        attrs = {
            "name": name,
            "unique_id": uid,
            "node_type": f"NODE_TYPE_{ntype.upper()}",
            "materialization": f"NODE_MATERIALIZATION_{mat}",
            "node_count_total": nodes,
            "node_index": i + 1,
        }
        node_id = span(
            f"Node processed ({uid})",
            queued_at,
            end,
            attrs,
            {
                "node_outcome": outcome,
                "duration_ms": str(int(dur * 1000)),
                "node_evaluation_detail": {"node_warning_outcome": warn},
            },
        )
        span("Thread pool wait", queued_at, begin, {"unique_id": uid}, parent=node_id)
        span(
            f"Node evaluated ({uid})",
            begin,
            begin + dur * 0.6,
            {"unique_id": uid, "phase": "EXECUTION_PHASE_RENDER"},
            {"node_outcome": outcome},
            node_id,
        )
        span(
            f"Node evaluated ({uid})",
            begin + dur * 0.6,
            end,
            {"unique_id": uid, "phase": "EXECUTION_PHASE_ANALYZE"},
            {"node_outcome": outcome},
            node_id,
        )
        if ntype in ("model", "snapshot", "seed"):
            span("Query executed", begin + dur * 0.1, begin + dur * 0.5, {"query_description": f"compile {name}"})

    phase("RENDER", render_start, max(render_ends), nodes)
    phase("ANALYZE", render_start + 0.02, max(ends), nodes)
    span("dbt invocation (00000000-0000-7000-8000-000000000000)", -0.01, max(ends) + 0.2, {})

    def ts(rec: dict) -> int:
        return int(rec["end_time_unix_nano"] or rec["start_time_unix_nano"])

    recs.sort(key=ts)
    return recs


def generate(**kwargs: Any) -> list[Event]:
    return [e for e in map(from_record, generate_records(**kwargs)) if e]


def write_jsonl(path: str, **kwargs: Any) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for rec in generate_records(**kwargs):
            fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
