"""Built-in panels. Each one is a worked example of the Panel interface."""

from __future__ import annotations

import heapq

from rich.console import Group
from rich.table import Table
from rich.text import Text

from dbtop.events import NS
from dbtop.panels.base import Context, Panel
from dbtop.registry import register
from dbtop.widgets import PHASE_STYLE, bar, column_chart, fmt_clock, series, stat, type_style


@register
class Header(Panel):
    name = "header"
    description = "Wall clock, phase, node progress, throughput, concurrency and ETA"

    def height(self, ctx: Context) -> int:
        return 5

    def title_for(self, ctx: Context) -> str:
        return "[bold]dbtop[/] — dbt run monitor"

    def render(self, ctx: Context) -> Table:
        st = ctx.state
        inv_id = st.invocation.partition("(")[2].rstrip(")") if st.invocation else ""
        grid = Table.grid(expand=True, padding=(0, 2))
        for _ in range(6):
            grid.add_column(ratio=1, no_wrap=True)
        status = "finished" if st.end else ("running" if st.started else "waiting")
        eta = ctx.eta
        grid.add_row(
            stat("wall clock", fmt_clock(ctx.elapsed), inv_id or "no run yet", "bold bright_white"),
            stat("phase", ctx.current_phase, status, "bold green" if st.end else "bold yellow"),
            stat("nodes", f"{st.done:,}/{ctx.total:,}", f"{ctx.fraction:5.1%} complete", "bold cyan"),
            stat("throughput", f"{ctx.rate():,.0f}/s", "nodes, 10s avg", "bold magenta"),
            stat("running", f"{st.running:,}", f"{st.queued:,} queued · {st.open_queries} sql", "bold yellow"),
            stat("eta", fmt_clock(eta) if eta else "—", f"{st.queries:,} queries", "bold green"),
        )
        return grid


@register
class Progress(Panel):
    name = "progress"
    title = "completion by node type"
    description = "Overall progress bar plus one bar per node type"

    def height(self, ctx: Context) -> int:
        return len(ctx.state.started_by_type) + 3

    def render(self, ctx: Context) -> Table:
        st = ctx.state
        bw = max(6, ctx.width - 24)
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=9, no_wrap=True)
        grid.add_column()
        grid.add_column(justify="right", no_wrap=True)
        grid.add_row(Text("all", style="bold"), bar(ctx.fraction, bw, "bold cyan"), Text(f"{ctx.fraction:6.1%}"))
        for ntype, started in st.started_by_type.most_common():
            done = st.done_by_type[ntype]
            style = type_style(ntype)
            count = Text(f"{done:,}/{started:,}", "grey62")
            grid.add_row(Text(ntype, style=style), bar(done / started, bw, style), count)
        return grid


@register
class Phases(Panel):
    name = "phases"
    title = "phases"
    description = "Execution phases with durations; node phases show their own progress"

    def height(self, ctx: Context) -> int:
        return max(1, len(ctx.state.phases)) + 2

    def render(self, ctx: Context) -> Table:
        st = ctx.state
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=18, no_wrap=True, overflow="ellipsis")
        grid.add_column()
        grid.add_column(justify="right", no_wrap=True)
        bw = max(6, ctx.width - 28)
        for p in st.phases.values():
            dur = ((p.end or ctx.now) - p.start) / NS
            style = PHASE_STYLE.get(p.name, "grey70")
            frac = st.evaluated[p.name] / p.nodes if p.nodes and p.name in st.evaluated else (1.0 if p.end else 0.5)
            label = f"{'✓' if p.end else '▶'} {p.name.replace('_', ' ').lower()}"
            label_style = "grey70" if p.end else style
            grid.add_row(Text(label, style=label_style), bar(frac, bw, style), Text(f"{dur:6.1f}s", "grey62"))
        return grid


@register
class Activity(Panel):
    name = "activity"
    title = "activity (1 col = 1s · nodes/s on √ scale)"
    description = "Scrolling column charts: nodes finished/s, running, queued, queries/s"

    def _tall(self, ctx: Context) -> int:
        return 4 if ctx.screen_height >= 40 else 3

    def height(self, ctx: Context) -> int:
        tall = self._tall(ctx)
        return tall + max(2, tall - 1) + 2 + 2 + 2

    def render(self, ctx: Context) -> Table:
        st, now_s, tall = ctx.state, ctx.now_s, self._tall(ctx)
        cw = max(8, ctx.width - 15)
        rows = [
            ("nodes done/s", st.done_per_sec, tall, "magenta", True),
            ("running", st.running_per_sec, max(2, tall - 1), "yellow", False),
            ("queued", st.queued_per_sec, 2, "grey62", False),
            ("queries/s", st.queries_per_sec, 2, "green", False),
        ]
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=14, no_wrap=True)
        grid.add_column()
        for label, per_sec, h, style, sqrt in rows:
            peak = max(per_sec.values(), default=0)
            grid.add_row(
                Text(f"{label}\npeak {peak:,}", style=style),
                column_chart(series(per_sec, now_s, cw), cw, h, style, sqrt=sqrt),
            )
        return grid


@register
class Running(Panel):
    name = "running"
    description = "Nodes executing right now (not queued), longest-running first"

    def title_for(self, ctx: Context) -> str:
        return f"running now ({ctx.state.running:,}) · longest first"

    def render(self, ctx: Context) -> Table:
        st = ctx.state
        grid = Table.grid(padding=(0, 1))
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 8))
        grid.add_column(justify="right", no_wrap=True)
        queued = set(st.waiting.values())
        active = (n for n in st.open_nodes.values() if n.unique_id not in queued)
        oldest = heapq.nsmallest(30, active, key=lambda n: n.start)
        for n in oldest:
            grid.add_row(Text(n.name, style=type_style(n.type)), Text(f"{(ctx.now - n.start) / NS:5.1f}s", "grey62"))
        if not oldest:
            grid.add_row(Text("idle", style="grey46"), Text(""))
        return grid


@register
class Slowest(Panel):
    name = "slowest"
    title = "slowest nodes"
    description = "Finished nodes ranked by duration"

    def render(self, ctx: Context) -> Table:
        top = heapq.nlargest(30, ctx.state.finished, key=lambda f: f.ms)
        mx = top[0].ms if top and top[0].ms else 1
        grid = Table.grid(padding=(0, 1))
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 17))
        grid.add_column()
        grid.add_column(justify="right", no_wrap=True)
        for f in top:
            style = type_style(f.type)
            grid.add_row(Text(f.name, style=style), bar(f.ms / mx, 8, style), Text(f"{f.ms / 1000:5.1f}s", "grey62"))
        return grid


@register
class Packages(Panel):
    name = "packages"
    title = "by package · outcomes"
    description = "Finished nodes per dbt package, plus outcome and warning counts"

    def render(self, ctx: Context) -> Group:
        st = ctx.state
        grid = Table.grid(padding=(0, 1))
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 19))
        grid.add_column()
        grid.add_column(justify="right", no_wrap=True)
        top = max(st.by_package.values(), default=1)
        for pkg, n in st.by_package.most_common(8):
            grid.add_row(Text(pkg, style="cyan"), bar(n / top, 8, "blue"), Text(f"{n:,}", "grey62"))
        outcomes = Text()
        for outcome, n in st.outcomes.most_common():
            outcomes.append(f"{outcome} ", style="green" if outcome == "success" else "red")
            outcomes.append(f"{n:,}  ", style="bold")
        outcomes.append("warnings ", style="yellow")
        outcomes.append(f"{st.warnings:,}", style="bold")
        return Group(outcomes, Text(""), grid)


@register
class Recent(Panel):
    name = "recent"
    title = "recently finished"
    description = "A scrolling log of the latest finished nodes (not in the default layout)"

    def render(self, ctx: Context) -> Table:
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=9, no_wrap=True)
        grid.add_column(no_wrap=True, overflow="ellipsis", width=max(6, ctx.width - 18))
        grid.add_column(justify="right", no_wrap=True)
        for f in reversed(list(ctx.state.recent)[-30:]):
            ok = f.outcome == "success"
            grid.add_row(
                Text(f.type, style=type_style(f.type)),
                Text(f.name, style="white" if ok else "bold red"),
                Text(f"{f.ms / 1000:5.1f}s", "grey62"),
            )
        return grid
