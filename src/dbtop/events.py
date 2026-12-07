"""Parse dbt v2 OTEL jsonl records into normalized events.

`dbt <cmd> --otel-file-name otel.jsonl` appends one JSON record per line to `$log_path/otel.jsonl`,
one invocation after another. Each record is a `SpanStart`, `SpanEnd` or `LogRecord`.

dbtop is built on the spans. Log records (which carry full compiled SQL and are roughly half the
bytes) are skipped before JSON decoding, except lines containing one of `LOG_MARKERS`, which are
small, structured messages worth keeping (query cache hits and misses, for example). A plugin that
needs another kind of log line can append its marker to `LOG_MARKERS`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

NS = 1_000_000_000
_LOG_PREFIX = '{"record_type":"LogRecord"'
LOG_MARKERS: list[str] = ["Query Cache"]


@dataclass(slots=True)
class Event:
    """A span boundary ("start" or "end") or a kept log message ("log")."""

    kind: str  # "start" | "end" | "log"
    name: str  # span name; for a log, the name of the span it was logged in
    span_id: str | None
    parent_span_id: str | None
    start: int  # unix ns; for a log, when it was logged
    end: int | None = None  # unix ns, set on "end"
    attrs: dict[str, Any] = field(default_factory=dict)
    status_code: int | None = None  # OTEL status on "end": 1 = ok, 2 = error
    body: str = ""  # log message text

    @property
    def is_start(self) -> bool:
        return self.kind == "start"

    @property
    def is_end(self) -> bool:
        return self.kind == "end"

    @property
    def is_log(self) -> bool:
        return self.kind == "log"

    @property
    def ts(self) -> int:
        """When this happened."""
        return self.end if (self.kind == "end" and self.end) else self.start


def from_record(rec: dict[str, Any]) -> Event | None:
    rt = rec.get("record_type")
    if rt == "LogRecord":
        return Event(
            kind="log",
            name=rec.get("span_name") or "",
            span_id=rec.get("span_id"),
            parent_span_id=None,
            start=int(rec.get("time_unix_nano") or 0),
            attrs=rec.get("attributes") or {},
            body=str(rec.get("body") or ""),
        )
    if rt == "SpanStart":
        kind = "start"
    elif rt == "SpanEnd":
        kind = "end"
    else:
        return None
    end = rec.get("end_time_unix_nano")
    status = rec.get("status") or {}
    return Event(
        kind=kind,
        name=rec.get("span_name") or "",
        span_id=rec.get("span_id"),
        parent_span_id=rec.get("parent_span_id"),
        start=int(rec.get("start_time_unix_nano") or 0),
        end=int(end) if end else None,
        attrs=rec.get("attributes") or {},
        status_code=status.get("code") if isinstance(status, dict) else None,
    )


def parse_line(line: str) -> Event | None:
    """Parse one jsonl line; None for blank or malformed lines and for log records without a marker."""
    if not line:
        return None
    if line.startswith(_LOG_PREFIX) and not any(m in line for m in LOG_MARKERS):
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    return from_record(rec) if isinstance(rec, dict) else None


def load(path: str) -> list[Event]:
    """Read every event from a finished otel.jsonl file, ordered by time."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        events = [e for e in map(parse_line, fh) if e]
    events.sort(key=lambda e: e.ts)
    return events
