"""Panels about the project and the runs around this one: caches, invocation history, dbt's console."""

from __future__ import annotations

import re
import time
from pathlib import Path

from rich.table import Table
from rich.text import Text

from dbtop.disk import Scanner
from dbtop.panels.base import Context, Panel
from dbtop.registry import register
from dbtop.widgets import bar, fmt_age, fmt_bytes, fmt_count, fmt_seconds

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# flags that only plumb telemetry/logging; hidden from the history so the commands stay readable
NOISE = re.compile(r"\s--(otel-file-name|otel-parquet-file-name|log-format-file|log-level-file|log-path)(=\S+|\s+\S+)")


def _grid(label_width: int = 13) -> Table:
    grid = Table.grid(padding=(0, 1))
    grid.add_column(width=label_width, no_wrap=True)
    grid.add_column(no_wrap=True, overflow="ellipsis")
    return grid


@register
class Caches(Panel):
    name = "caches"
    title = "caches"
    description = "What this run hydrated (query, schema and relation caches) and what's cached under target/"

    def reset(self) -> None:
        self._scanner: Scanner | None = None

    def _disk(self, ctx: Context):
        target = ctx.options.get("target_dir")
        if not target:
            return None
        if self._scanner is None or self._scanner.target != Path(target):
            self._scanner = Scanner(Path(target))
        return self._scanner.get()

    def render(self, ctx: Context) -> Table:
        st, now = ctx.state, time.time()
        disk = self._disk(ctx)
        grid = _grid()
        dim, warm, cold = "grey62", "green", "yellow"

        def on_disk(key: str, what: str = "files") -> Text:
            c = disk.get(key) if disk else None
            if not c:
                return None
            if not c.exists:
                return Text("  nothing on disk", style=dim)
            count = f"{fmt_count(c.groups)} nodes" if what == "nodes" else f"{fmt_count(c.files)} {what}"
            rows = f" · {fmt_count(c.rows)} entries" if c.rows is not None else ""
            return Text(f"  {count}{rows} · {fmt_bytes(c.bytes)} · {fmt_age(now - c.newest) if c.newest else '—'}", dim)

        # query cache --------------------------------------------------------
        hits, misses = st.cache_hits, st.cache_misses
        if st.query_cache_enabled or hits or misses:
            total = hits + misses
            line = Text("on ", style=warm)
            if total:
                line.append_text(bar(hits / total, 8, warm))
                line.append(f" {hits:,} hit · {misses:,} miss", style="white")
            else:
                line.append("· no lookups yet", style=dim)
        else:
            line = Text("off · DBT_BETA_USE_QUERY_CACHE=true", style=dim)
        grid.add_row(Text("query cache", style="bold"), line)
        if (extra := on_disk("query", "nodes")) is not None:
            grid.add_row(Text(""), extra)

        # schema caches ------------------------------------------------------
        schema_ops = st.operations_by("hydrate_schema_cache")
        if schema_ops:
            n = sum(op.done for op in schema_ops)
            ms = sum(op.ms for op in schema_ops)
            line = Text(f"downloaded {n:,} table schema{'s' if n != 1 else ''} · {fmt_seconds(ms / 1000)}", cold)
        elif st.phases and "RENDER" in st.phases:
            line = Text("warm · nothing to download", style=warm)
        else:
            line = Text("—", style=dim)
        grid.add_row(Text("schemas", style="bold"), line)
        if (extra := on_disk("warehouse_schemas", "generations")) is not None:
            grid.add_row(Text(""), extra)

        # relation cache -----------------------------------------------------
        rel_ops = st.operations_by("hydrate_relation_cache")
        if rel_ops:
            n = sum(op.done for op in rel_ops)
            ms = sum(op.ms for op in rel_ops)
            deferred = sum(op.done for op in rel_ops if "deferred" in op.label)
            line = Text(f"{n:,} schema{'s' if n != 1 else ''} listed · {fmt_seconds(ms / 1000)}", "white")
            if deferred:
                line.append(f" · {deferred} deferred", style=dim)
        else:
            line = Text("—", style=dim)
        grid.add_row(Text("relations", style="bold"), line)

        # artifacts on disk --------------------------------------------------
        if disk:
            info = disk.get("info_schema")
            if info and info.exists:
                line = Text(f"{info.files} tables · {fmt_bytes(info.bytes)} · built {fmt_age(now - info.newest)}", dim)
                if disk.manifest_mtime and info.newest and disk.manifest_mtime - info.newest > 60:
                    line.append("  stale", style=cold)
            else:
                line = Text("not built · --generate-info-schema", style=dim)
            grid.add_row(Text("info_schema", style="bold"), line)
            if disk.defer_fetched_at:
                grid.add_row(
                    Text("defer state", style="bold"), Text(f"fetched {fmt_age(now - disk.defer_fetched_at)}", dim)
                )
            parse = disk.get("parse")
            if parse and parse.newest:
                grid.add_row(Text("parse state", style="bold"), Text(f"saved {fmt_age(now - parse.newest)}", dim))
        elif ctx.options.get("file"):  # watching a real file, but no dbt project around it
            grid.add_row(Text("on disk", style="bold"), Text("no dbt project found (--project-dir)", style=dim))
        return grid


@register
class History(Panel):
    name = "history"
    description = "Earlier invocations from the same telemetry file, newest first, with duration deltas"

    def title_for(self, ctx: Context) -> str:
        return f"invocations ({len(ctx.history) + (1 if ctx.state.started else 0)})"

    def render(self, ctx: Context) -> Table:
        runs = list(ctx.history)
        if ctx.state.started:
            runs.append(ctx.state.summary())
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=1, no_wrap=True)  # status
        grid.add_column(width=5, no_wrap=True)  # time of day
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 37))
        grid.add_column(justify="right", no_wrap=True, width=7)  # duration
        grid.add_column(justify="right", no_wrap=True, width=5)  # delta
        grid.add_column(justify="right", no_wrap=True, width=6)  # nodes
        grid.add_column(no_wrap=True, width=3)  # errors / warnings
        if not runs:
            grid.add_row("", "", Text("no invocations yet", style="grey46"), "", "", "", "")
            return grid
        previous: dict[str, float] = {}
        deltas: list[Text] = []
        for run in runs:  # oldest first, so each run compares with the one before it
            key = run.command
            if run.seconds and key in previous and previous[key]:
                change = run.seconds / previous[key] - 1
                style = "red" if change > 0.1 else ("green" if change < -0.1 else "grey62")
                deltas.append(Text(f"{change:+.0%}", style=style))
            else:
                deltas.append(Text(""))
            if run.seconds:
                previous[key] = run.seconds
        limit = max(1, ctx.height) if ctx.height else 12
        for run, delta in list(zip(runs, deltas, strict=True))[::-1][:limit]:
            if run.ok is None:
                mark = Text("▶", style="bold yellow")
            elif run.ok:
                mark = Text("✓", style="green")
            else:
                mark = Text("✗", style="bold red")
            when = time.strftime("%H:%M", time.localtime(run.start / 1e9)) if run.start else ""
            command = NOISE.sub("", run.command).removeprefix("dbt ") or "dbt"
            problems = Text()
            if run.errors:
                problems.append("✗", style="red")
            if run.warnings:
                problems.append("⚠", style="yellow")
            if run.cache_hits:
                problems.append("◆", style="green")
            current = run.ok is None
            grid.add_row(
                mark,
                Text(when, style="grey62"),
                Text(command, style="bold" if current else "white"),
                Text(fmt_seconds(run.seconds) if run.seconds else "…", style="grey62"),
                delta,
                Text(f"{run.nodes:,}", style="grey62"),
                problems,
            )
        return grid


@register
class Console(Panel):
    name = "console"
    title = "dbt output"
    description = "dbt's own console output, when dbtop launched dbt (`dbtop dbt build ...`)"

    def render(self, ctx: Context) -> Text:
        lines = ctx.options.get("console")
        if lines is None:
            return Text("run dbt through dbtop to see its output here:  dbtop dbt build", style="grey46")
        tail = list(lines)[-max(1, ctx.height or 20) :]
        out = Text(no_wrap=True, overflow="ellipsis")
        for i, line in enumerate(tail):
            clean = ANSI.sub("", line.rstrip("\n"))
            style = "red" if "error" in clean.lower() else ("yellow" if "warn" in clean.lower() else "")
            out.append(clean, style=style)
            if i < len(tail) - 1:
                out.append("\n")
        return out
