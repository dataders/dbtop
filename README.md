# dbtop

**htop for dbt.** A live terminal dashboard for [dbt Fusion](https://github.com/dbt-labs/dbt-fusion) runs,
driven by the OpenTelemetry spans Fusion writes as it works: progress by node type, phase timeline,
throughput, concurrency, what's running right now, the slowest nodes and failures.

```
╭─ dbtop — dbt run monitor ──────────────────────────────────────────────────────────────────────────────────╮
│ WALL CLOCK        PHASE             NODES             THROUGHPUT        RUNNING          ETA               │
│ 00:01:00          DONE              800/800           1/s               0                —                 │
│ 00000000-0000-7…  finished          100.0% complete   nodes, 10s avg    0 queued · 0 s…  346 queries       │
╰────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ completion by node type ───────────────────────────╮╭─ phases ────────────────────────────────────────────╮
│ all       ███████████████████████████  100.0%       ││ ✓ load project     ███████████████████████    0.1s  │
│ test      ███████████████████████████ 432/432       ││ ✓ parse            ███████████████████████    2.4s  │
│ model     ███████████████████████████ 276/276       ││ ✓ schedule         ███████████████████████    0.1s  │
│ snapshot  ███████████████████████████   34/34       ││ ✓ defer hydration  ███████████████████████    1.4s  │
│ seed      ███████████████████████████   32/32       ││ ✓ task graph build ███████████████████████    0.1s  │
│ analysis  ███████████████████████████   26/26       ││ ✓ on run start     ███████████████████████    0.6s  │
│                                                     ││ ✓ render           ███████████████████████   50.9s  │
│                                                     ││ ✓ analyze          ███████████████████████   55.3s  │
╰─────────────────────────────────────────────────────╯╰─────────────────────────────────────────────────────╯
╭─ activity (1 col = 1s · nodes/s on √ scale) ───────────────────────────────────────────────────────────────╮
│ nodes done/s                                      █▄▁▁  ▁▁   ▂  ▂▆ ▁▁▁ ▂  ▅▅ ▁  ▂▂▂ ▅  ▁▃ ▂▇▂▂             │
│ peak 32                                          █████▅▇██▇▄▆█▅▇██▇███▇█▄▆██▇█▅▆█████▆▇██▆█████            │
│                                                  ██████████████████████████████████████████████ ▇▇▄ ▄▄  ▄  │
│ running                                          ██▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇▇            │
│ peak 17                                          ██████████████████████████████████████████████ █▅▂ ▁      │
│ queued                                           ▇█▇▆▆▆▅▅▅▄▄▄▄▃▃▃▂▂▂▁▁                                     │
│ peak 769                                         █████████████████████████▇▇▆▆▆▅▅▅▄▄▄▃▃▃▂▂▂▁▁              │
│ queries/s                                         █              ▅   ▃▂▁  ▃▂    ▁       ▃▁ ▂ ▂             │
│ peak 15                                        ▂▁▇██▃▆▆▆▇▇▅█▃▇▅▆▇█▇▇▆███▅▅███▇█▃█▅▇▆██▄█████▇█▇            │
╰────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ running now (0) · longest first─╮╭─ slowest nodes ───────────────────╮╭─ by package · outcomes ───────────╮
│ idle                             ││ stg_stripe__ac… ████████  12.2s   ││ success 794  error 6  warnings 4  │
│                                  ││ snapshot_hubsp… ███████▋  11.6s   ││                                   │
│                                  ││ test_hubspot__… ███████▌  11.4s   ││ jaffle_shop   ████████ 479        │
│                                  ││ stg_jaffle_sho… ███████▎  11.1s   ││ snowplow      ██······ 120        │
│                                  ││ test_jaffle_sh… ███████▎  11.1s   ││ stripe        █▉······ 118        │
│                                  ││ test_hubspot__… ███████▏  11.0s   ││ hubspot       █▍······  83        │
│                                  ││ model_hubspot_… ██████▊·  10.3s   ││                                   │
│                                  ││ stg_jaffle_sho… ██████▌·  10.0s   ││                                   │
│                                  ││ snapshot_strip… ██████▌·   9.9s   ││                                   │
│                                  ││ test_jaffle_sh… ██████▎·   9.7s   ││                                   │
╰──────────────────────────────────╯╰───────────────────────────────────╯╰───────────────────────────────────╯
```

<sub>Final frame of `dbtop --demo`, a synthetic run.</sub>

## Install

```sh
uv tool install git+ssh://git@github.com/dataders/dbtop
```

## Use

Ask dbt to write its OTEL spans to a file, and point dbtop at it from another terminal pane:

```sh
dbt build --otel-file-name otel.jsonl     # writes logs/otel.jsonl next to dbt.log
dbtop                                     # follows logs/otel.jsonl
```

dbtop survives dbt replacing the file, so leave it open across runs: each new invocation resets the board.

> Use `--otel-file-name` on its own. `--log-format otel` also switches the console *and* `dbt.log`
> to OTEL JSON, and `dbt.log` stops being written.

| Option | |
|---|---|
| `dbtop [PATH]` | follow a live file (default `logs/otel.jsonl`) |
| `--replay SPEED` | replay a finished run at SPEED× real time |
| `--demo` | watch a synthetic run (combine with `--replay` to speed it up) |
| `--from-start` | when following, read what is already in the file first |
| `--layout SPEC` | choose and arrange panels (below) |
| `--list-panels` | list available panels, including installed plugins |
| `--snapshot` | print the final frame of a finished run and exit (`--width`, `--height`) |
| `--fps N` | refresh rate, default 6 |

## Layouts

A layout lists rows top to bottom separated by `/`, and panels within a row separated by `,`.
Rows whose panels all have a natural height get exactly that; the rest share the leftover space.

```sh
dbtop --layout "header / progress,phases / activity / running,slowest,packages"   # the default
dbtop --layout "header / activity / running,recent"                               # focus on now
```

| Panel | Shows |
|---|---|
| `header` | wall clock, phase, nodes done/total, throughput, running/queued, ETA |
| `progress` | overall bar plus one per node type |
| `phases` | phase timeline; RENDER and ANALYZE show their own progress |
| `activity` | per-second column charts: nodes done, running, queued, queries |
| `running` | nodes executing now (not queued), longest first |
| `slowest` | finished nodes by duration |
| `packages` | finished nodes per package, outcomes and warnings |
| `recent` | scrolling log of finished nodes |

## Write a panel

A panel is a class with a `name` and a `render()`; `height()`, `ingest()` and `reset()` are optional.
`ctx.state` is the shared [`RunState`](src/dbtop/state.py); keep anything else on the panel itself.

```python
from dbtop import Panel, register

@register
class Failures(Panel):
    name = "failures"

    def reset(self):                    # on start, and whenever a new dbt invocation begins
        self.failed = []

    def ingest(self, ev, state):        # every span start and end
        if (ev.name.startswith("Node processed") and not ev.is_start
                and ev.attrs.get("node_outcome") == "NODE_OUTCOME_ERROR"):
            self.failed.append(ev.attrs["name"])

    def height(self, ctx):              # rows including the border; None = flexible
        return len(self.failed) + 2

    def render(self, ctx):              # any rich renderable; ctx.width is the inner width
        return "\n".join(self.failed) or "no failures"
```

To ship panels as their own package, declare an entry point; dbtop finds them at startup:

```toml
[project.entry-points."dbtop.panels"]
errors = "dbtop_errors:Errors"
```

[`examples/dbtop-errors`](examples/dbtop-errors) is a complete plugin. Try it from a checkout with
`uv tool run --from . --with ./examples/dbtop-errors dbtop --demo --layout "header / progress,errors"`.

## How it works

```
otel.jsonl ─▶ Source ─────────▶ Event ───────────▶ RunState ───────▶ Panels ──────────▶ rich Layout
              (follow/replay)   (span start/end)   (shared model)    (own state too)
```

- **[events.py](src/dbtop/events.py)** turns jsonl records into span start/end events. Log records (about half
  the bytes, including compiled SQL) are skipped before JSON decoding, so a 150 MB file loads in about two seconds.
- **[sources.py](src/dbtop/sources.py)**: `FollowSource` tails a growing file and handles truncation;
  `ReplaySource` plays a recording on a virtual clock. Anything with `poll()`, `now()` and `idle` works,
  so an OTLP receiver could slot in.
- **[state.py](src/dbtop/state.py)** keeps the run model from these spans:

| Span | Used for |
|---|---|
| `dbt invocation (…)` | run start and end; a new one resets everything |
| `Phase: NAME (nodes: N)` | phase timeline and per-phase node totals |
| `Node processed (…)` | node start/end, `node_count_total`, `node_type`, `node_outcome`, `duration_ms` |
| `Thread pool wait` | separates queued nodes from running ones |
| `Node evaluated (…)` | per-phase progress (`phase` attribute) |
| `Query executed` | query counts and concurrency |

## Roadmap

Ideas, roughly in order of how much they'd help during a real run:

- [ ] **Stuck-node alerts**: flag nodes running far longer than their history or their type's median
- [ ] **Better ETA**: weight by node type and remaining DAG depth instead of a 10 s moving average
- [ ] **Critical path / DAG wave**: which running node blocks the most downstream work
- [ ] **Failures panel** built in, with the error message one key away
- [ ] **Run vs. run**: compare against a previous recording ("3× slower than last time")
- [ ] **Warehouse view** for `run`/`build`: query time per model, and cost where the adapter reports it
- [ ] **Interactivity**: keys to switch layouts, pause, and drill into a node
- [ ] **OTLP source**: receive spans over gRPC/HTTP instead of tailing a file
- [ ] **Themes and a config file** (`~/.config/dbtop/config.toml`) for default layout and colours

## Develop

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run dbtop --demo --replay 4
```
