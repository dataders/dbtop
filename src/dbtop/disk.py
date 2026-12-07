"""What dbt v2 has cached on disk under target/, found without running dbt.

Sizes, file counts and ages need only the standard library. With the optional `parquet` extra
(pyarrow) installed, the parquet-backed caches also report how many entries they hold.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional: `uv tool install "dbtop[parquet]"`
    import pyarrow.parquet as _pq
except ImportError:  # pragma: no cover - depends on the environment
    _pq = None


@dataclass(slots=True)
class CacheDir:
    """One cache on disk."""

    key: str
    label: str
    path: Path
    exists: bool = False
    files: int = 0
    bytes: int = 0
    newest: float | None = None  # mtime, unix seconds
    groups: int = 0  # top-level subdirectories (e.g. nodes in the query cache)
    rows: int | None = None  # entries in parquet files, when pyarrow is available
    note: str = ""


@dataclass(slots=True)
class TargetCaches:
    target: Path
    scanned_at: float = 0.0
    caches: list[CacheDir] = field(default_factory=list)
    defer_fetched_at: float | None = None
    manifest_mtime: float | None = None

    def get(self, key: str) -> CacheDir | None:
        return next((c for c in self.caches if c.key == key), None)


# key, label, path relative to target/, count parquet rows?
CACHES = [
    ("query", "query cache", "query_cache", False),
    ("warehouse_schemas", "warehouse schemas", "private/metadata/warehouse/schemas", True),
    ("compile_schemas", "compile schemas", "private/metadata/compile/schemas", True),
    ("parse", "parse state", "private/metadata/parse", False),
    ("info_schema", "info_schema", "info_schema/v1", False),
]


def find_project(start: Path | None = None) -> Path | None:
    """The nearest directory at or above `start` that holds a dbt_project.yml."""
    here = (start or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if (d / "dbt_project.yml").is_file():
            return d
    return None


def _scan_dir(c: CacheDir, count_rows: bool) -> None:
    if not c.path.is_dir():
        return
    c.exists = True
    rows = 0
    for root, dirs, files in os.walk(c.path):
        if root == str(c.path):
            c.groups = len(dirs)
        for name in files:
            p = os.path.join(root, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            c.files += 1
            c.bytes += st.st_size
            c.newest = st.st_mtime if c.newest is None else max(c.newest, st.st_mtime)
            if count_rows and _pq is not None and name.endswith(".parquet"):
                try:
                    rows += _pq.ParquetFile(p).metadata.num_rows
                except Exception:
                    pass
    if count_rows and _pq is not None:
        c.rows = rows


def scan(target: Path) -> TargetCaches:
    result = TargetCaches(target=target, scanned_at=time.time())
    for key, label, rel, count_rows in CACHES:
        c = CacheDir(key, label, target / rel)
        _scan_dir(c, count_rows)
        result.caches.append(c)
    info = target / "dbt_cloud_defer" / "manifest.info"
    try:
        result.defer_fetched_at = float(info.read_text().strip().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    try:
        result.manifest_mtime = (target / "manifest.json").stat().st_mtime
    except OSError:
        pass
    return result


class Scanner:
    """Re-scans at most every `interval` seconds; disk scans are cheap but not free."""

    def __init__(self, target: Path, interval: float = 10.0) -> None:
        self.target = target
        self.interval = interval
        self._last: TargetCaches | None = None

    def get(self) -> TargetCaches:
        if self._last is None or time.time() - self._last.scanned_at >= self.interval:
            self._last = scan(self.target)
        return self._last
