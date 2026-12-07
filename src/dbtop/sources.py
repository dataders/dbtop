"""Event sources. A source hands the app batches of events and tells it what time it is.

- FollowSource tails a live otel.jsonl that dbt is still writing (like `tail -F`).
- ReplaySource plays back a finished run (or the synthetic demo) on a virtual clock.

To read telemetry from somewhere else (an OTLP receiver, a socket, a database), implement the
same three members: `poll()`, `now()` and `idle`.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Protocol

from dbtop.events import NS, Event, parse_line


class Source(Protocol):
    def poll(self) -> tuple[list[Event], bool]:
        """Return (new events, reset). reset=True means discard all state before applying them."""
        ...

    def now(self) -> int:
        """The current time in unix ns, on the source's clock."""
        ...

    @property
    def idle(self) -> bool:
        """True when the last poll found nothing, so the caller can sleep briefly."""
        ...


class FollowSource:
    def __init__(self, path: str, from_start: bool = False, chunk_bytes: int = 4 << 20) -> None:
        self.path = path
        self.from_start = from_start
        self.chunk_bytes = chunk_bytes
        self._fh = None
        self._pos = 0
        self._buf = ""
        self.idle = False

    def now(self) -> int:
        return time.time_ns()

    def _open(self) -> bool:
        try:
            self._fh = open(self.path, encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return False
        if not self.from_start:
            self._fh.seek(0, os.SEEK_END)
        self._pos, self._buf = self._fh.tell(), ""
        return True

    def _drop(self) -> None:
        if self._fh:
            self._fh.close()
        self._fh, self.from_start = None, True  # once a file is replaced, read the new one from its start

    def poll(self) -> tuple[list[Event], bool]:
        if self._fh is None and not self._open():
            self.idle = True
            return [], False
        try:
            size = os.stat(self.path).st_size
        except FileNotFoundError:
            self._drop()
            self.idle = True
            return [], False
        if size < self._pos:  # truncated or replaced by a new dbt run
            self._drop()
            self.idle = False
            return [], True
        chunk = self._fh.read(self.chunk_bytes)
        self._pos = self._fh.tell()
        self._buf += chunk
        lines = self._buf.split("\n")
        self._buf = lines.pop()  # keep a partial trailing line for the next poll
        events = [e for e in map(parse_line, lines) if e]
        self.idle = not chunk
        return events, False


class ReplaySource:
    def __init__(self, events: list[Event], speed: float = 1.0, clock: Callable[[], float] = time.monotonic) -> None:
        if speed <= 0:
            raise ValueError("speed must be positive")
        self.events = sorted(events, key=lambda e: e.ts)
        self.speed = speed
        self.clock = clock
        self._t0 = self.events[0].ts if self.events else time.time_ns()
        self._w0 = clock()
        self._i = 0
        self.idle = False

    @property
    def finished(self) -> bool:
        return self._i >= len(self.events)

    def now(self) -> int:
        return self._t0 + int((self.clock() - self._w0) * self.speed * NS)

    def poll(self) -> tuple[list[Event], bool]:
        vnow, start = self.now(), self._i
        while self._i < len(self.events) and self.events[self._i].ts <= vnow:
            self._i += 1
        batch = self.events[start : self._i]
        self.idle = not batch
        return batch, False
