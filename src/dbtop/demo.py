"""Synthetic dbt v2 runs, shaped like real OTEL output.

Used by `dbtop --demo`, the tests and the README, so nothing from a real project is needed.
`generate()` produces several invocations back to back: a cold first run that misses the query
cache and downloads table schemas, then warm runs that hit the cache and finish sooner.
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
SCHEMAS = ['"RAW"."STRIPE"', '"RAW"."HUBSPOT"', '"RAW"."SNOWPLOW"', '"ANALYTICS"."PROD"']


def generate_records(
    nodes: int = 800,
    workers: int = 16,
    seed: int = 7,
    t0: int = 1_767_225_600 * NS,
    query_cache: str | None = None,  # None (off), "cold" (misses) or "warm" (hits)
    command: str = "dbt build",
    run: int = 0,
) -> list[dict]:
    """One invocation's records, sorted by time."""
    rng = random.Random(seed)
    ids = itertools.count(1 + run * 1_000_000)
    recs: list[dict[str, Any]] = []
    trace = f"{run:032x}"
    speedup = 0.75 if query_cache == "warm" else 1.0

    def at(sec: float) -> int:
        return t0 + int(sec * NS)

    def span(name: str, start: float, end: float, attrs: dict, end_attrs: dict | None = None, parent=None) -> str:
        sid = f"{next(ids):016x}"
        common = {"span_id": sid, "parent_span_id": parent, "span_name": name, "trace_id": trace}
        recs.append(
            {"record_type": "SpanStart", **common, "start_time_unix_nano": str(at(start)),
             "end_time_unix_nano": None, "attributes": attrs}
        )  # fmt: skip
        recs.append(
            {"record_type": "SpanEnd", **common, "start_time_unix_nano": str(at(start)),
             "end_time_unix_nano": str(at(end)), "attributes": {**attrs, **(end_attrs or {})},
             "status": {"code": 1}}
        )  # fmt: skip
        return sid

    def log(span_name: str, when: float, body: str, attrs: dict | None = None) -> None:
        recs.append(
            {"record_type": "LogRecord", "span_name": span_name, "time_unix_nano": str(at(when)),
             "severity_text": "DEBUG", "body": body, "attributes": attrs or {}, "trace_id": trace}
        )  # fmt: skip

    def phase(name: str, start: float, end: float, count: int | None = None) -> None:
        label = f"Phase: {name}" + (f" (nodes: {count})" if count else "")
        span(label, start, end, {"phase": f"EXECUTION_PHASE_{name}"})

    def operation(op_id: str, label: str, start: float, targets: list[str], each: float) -> float:
        op = span(f"GenericOp: {label} ({len(targets)} items)", start, start + each * len(targets) + 0.05,
                  {"operation_id": op_id, "display_action": label, "item_count_total": str(len(targets))})  # fmt: skip
        for i, target in enumerate(targets):
            s = start + i * each
            span(f"GenericOpItem: downloading ({target})", s, s + each * 0.9,
                 {"operation_id": op_id, "target": target}, parent=op)  # fmt: skip
        return start + each * len(targets) + 0.05

    if query_cache:
        log("dbt process (aarch64-macos)", -0.02, "Query Cache Enabled")

    phase("LOAD_PROJECT", 0.0, 0.1)
    phase("PARSE", 0.1, 2.5, nodes)
    phase("SCHEDULE", 2.5, 2.55)
    t = operation("hydrate_relation_cache", "downloading deferred relations", 2.55, SCHEMAS[3:], 0.9)
    t = operation("hydrate_relation_cache", "downloading referenced relations", t, SCHEMAS[:3], 0.3)
    phase("DEFER_HYDRATION", 2.55, t)
    if query_cache != "warm":
        tables = [f'{s}."{w.upper()}"' for s in SCHEMAS[:2] for w in WORDS[:3]]
        end = operation("hydrate_schema_cache_deferred", "downloading deferred schemas", t, tables, 0.15)
        phase("SCHEMA_HYDRATION", t, end)
        t = end
    phase("TASK_GRAPH_BUILD", t, t + 0.05)
    phase("ON_RUN_START", t + 0.05, t + 0.6, 1)
    span("Query executed", t + 0.1, t + 0.5, {"query_description": "on-run-start hook"})

    render_start = t + 0.6
    free = [render_start] * workers  # min-heap of when each worker is next free
    ends: list[float] = []
    render_ends: list[float] = []
    errors = warnings = 0
    for i in range(nodes):
        ntype, _, mean, mat = rng.choices(TYPES, weights=[t[1] for t in TYPES])[0]
        pkg = rng.choices([p for p, _ in PACKAGES], weights=[w for _, w in PACKAGES])[0]
        name = f"{'stg' if ntype == 'model' and rng.random() < 0.5 else ntype}_{pkg}__{rng.choice(WORDS)}_{i}"
        uid = f"{ntype}.{pkg}.{name}"
        queued_at = render_start + i * 0.0005
        ready_at = render_start + (i / nodes) * 6  # downstream nodes wait on upstream ones
        dur = (rng.expovariate(1 / mean) + (12 * rng.random() if rng.random() < 0.02 else 0)) * speedup
        begin = max(heapq.heappop(free), ready_at, queued_at)
        end = begin + dur
        heapq.heappush(free, end)
        ends.append(end)
        render_ends.append(begin + dur * 0.6)
        failed = run == 2 and rng.random() < 0.004  # only the last demo run has failures
        warned = rng.random() < 0.01
        errors += failed
        warnings += warned
        outcome = "NODE_OUTCOME_ERROR" if failed else "NODE_OUTCOME_SUCCESS"
        warn = "NODE_WARNING_OUTCOME_WARNINGS" if warned else "NODE_WARNING_OUTCOME_NO_WARNINGS"
        attrs = {
            "name": name,
            "unique_id": uid,
            "node_type": f"NODE_TYPE_{ntype.upper()}",
            "materialization": f"NODE_MATERIALIZATION_{mat}",
            "node_count_total": nodes,
            "node_index": i + 1,
        }
        node_id = span(
            f"Node processed ({uid})", queued_at, end, attrs,
            {"node_outcome": outcome, "duration_ms": str(int(dur * 1000)),
             "node_evaluation_detail": {"node_warning_outcome": warn}},
        )  # fmt: skip
        span("Thread pool wait", queued_at, begin, {"unique_id": uid}, parent=node_id)
        span(f"Node evaluated ({uid})", begin, begin + dur * 0.6,
             {"unique_id": uid, "phase": "EXECUTION_PHASE_RENDER"}, {"node_outcome": outcome}, node_id)  # fmt: skip
        span(f"Node evaluated ({uid})", begin + dur * 0.6, end,
             {"unique_id": uid, "phase": "EXECUTION_PHASE_ANALYZE"}, {"node_outcome": outcome}, node_id)  # fmt: skip
        if ntype in ("model", "snapshot", "seed"):
            q0, q1 = begin + dur * 0.1, begin + dur * 0.5
            span(f"Query executed ({uid})", q0, q1, {"query_description": "execute adapter call", "unique_id": uid})
            if query_cache:
                verb = "Fetched" if query_cache == "warm" else "Missed"
                log(f"Query executed ({uid})", q0, f"Query Cache Phase 'render' - {verb} node '{uid}'")

    phase("RENDER", render_start, max(render_ends), nodes)
    phase("ANALYZE", render_start + 0.02, max(ends), nodes)
    inv_id = f"00000000-0000-7000-8000-{run:012d}"
    span(
        f"dbt invocation ({inv_id})", -0.01, max(ends) + 0.2,
        {"invocation_id": inv_id, "raw_command": command},
        {"metrics": {"total_errors": str(errors), "total_warnings": str(warnings)}},
    )  # fmt: skip

    def ts(rec: dict) -> int:
        return int(rec.get("end_time_unix_nano") or rec.get("start_time_unix_nano") or rec.get("time_unix_nano"))

    recs.sort(key=ts)
    return recs


def generate_runs(runs: int = 3, nodes: int = 800, seed: int = 7, t0: int = 1_767_225_600 * NS) -> list[dict]:
    """Several invocations back to back, as dbt appends them to one file."""
    commands = ["dbt build", "dbt build", "dbt build -s +orders"]
    recs: list[dict] = []
    start = t0
    for r in range(runs):
        cache = "cold" if r == 0 else "warm"
        one = generate_records(nodes=nodes, seed=seed + r, t0=start, query_cache=cache,
                               command=commands[r % len(commands)], run=r)  # fmt: skip
        recs.extend(one)
        last = max(int(x.get("end_time_unix_nano") or x.get("start_time_unix_nano") or 0) for x in one)
        start = last + 45 * NS  # a pause between runs
    return recs


def generate(runs: int = 3, **kwargs: Any) -> list[Event]:
    return [e for e in map(from_record, generate_runs(runs=runs, **kwargs)) if e]


def write_jsonl(path: str, runs: int = 3, **kwargs: Any) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for rec in generate_runs(runs=runs, **kwargs):
            fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
