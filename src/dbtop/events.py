"""Parse dbt Fusion OTEL jsonl records into normalized span events.

`dbt <cmd> --otel-file-name otel.jsonl` writes one JSON record per line to `$log_path/otel.jsonl`.
Each record is a `SpanStart`, `SpanEnd` or `LogRecord`. dbtop only needs the spans; log records
(which carry full compiled SQL and are roughly half the bytes) are skipped before JSON decoding.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

NS = 1_000_000_000
_LOG_PREFIX = '{"record_type":"LogRecord"'


@dataclass(slots=True)
class Event:
    """One span boundary: the start or the end of a span."""

    kind: str  # "start" | "end"
    name: str
    span_id: str | None
    parent_span_id: str | None
    start: int  # unix ns
    end: int | None = None  # unix ns, set on "end"
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def is_start(self) -> bool:
        return self.kind == "start"

    @property
    def ts(self) -> int:
        """When this boundary happened."""
        return self.end if (self.kind == "end" and self.end) else self.start


def from_record(rec: dict[str, Any]) -> Event | None:
    rt = rec.get("record_type")
    if rt == "SpanStart":
        kind = "start"
    elif rt == "SpanEnd":
        kind = "end"
    else:
        return None
    end = rec.get("end_time_unix_nano")
    return Event(
        kind=kind,
        name=rec.get("span_name") or "",
        span_id=rec.get("span_id"),
        parent_span_id=rec.get("parent_span_id"),
        start=int(rec.get("start_time_unix_nano") or 0),
        end=int(end) if end else None,
        attrs=rec.get("attributes") or {},
    )


def parse_line(line: str) -> Event | None:
    """Parse one jsonl line; returns None for log records, blank or malformed lines."""
    if not line or line.startswith(_LOG_PREFIX):
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    return from_record(rec) if isinstance(rec, dict) else None


def load(path: str) -> list[Event]:
    """Read every span event from a finished otel.jsonl file, ordered by time."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        events = [e for e in map(parse_line, fh) if e]
    events.sort(key=lambda e: e.ts)
    return events
