# dbtop

**htop for dbt.** Put `dbtop` in front of any dbt v2 command and watch the run as it happens: how far
along it is, what's running right now, what's slow, what failed, which caches were warm, and how this
run compares with the last one.

```
╭─ dbtop — dbt run monitor ──────────────────────────────────────────────────────────────────────────────────╮
│ WALL CLOCK        PHASE             NODES             THROUGHPUT        RUNNING          ETA               │
│ 00:00:46          DONE              800/800           7/s               0                —                 │
│ 00000000-0000-7…  finished          100.0% complete   nodes, 10s avg    0 queued · 0 s…  333 queries       │
╰────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ completion by node type ───────────────────────────╮╭─ phases ────────────────────────────────────────────╮
│ all       ███████████████████████████  100.0%       ││ ✓ load project     ███████████████████████    0.1s  │
│ test      ███████████████████████████ 442/442       ││ ✓ parse            ███████████████████████    2.4s  │
│ model     ███████████████████████████ 286/286       ││ ✓ schedule         ███████████████████████    0.1s  │
│ snapshot  ███████████████████████████   28/28       ││ ✓ defer hydration  ███████████████████████    1.9s  │
│ analysis  ███████████████████████████   26/26       ││ ✓ task graph build ███████████████████████    0.1s  │
│ seed      ███████████████████████████   18/18       ││ ✓ on run start     ███████████████████████    0.6s  │
│                                                     ││ ✓ render           ███████████████████████   37.8s  │
│                                                     ││ ✓ analyze          ███████████████████████   41.1s  │
╰─────────────────────────────────────────────────────╯╰─────────────────────────────────────────────────────╯
╭─ activity (1 col = 1s · nodes/s on √ scale) ───────────────────────────────────────────────────────────────╮
│ nodes done/s                                                    ▁▂              ▄▃▂  █▅ ▅   ▁   ▆          │
│ peak 45                                                         ██▆▆▅▅ ▅▂▂▄ ▄▂▃▅███▆▅██▅█▅▇▃█▁▁▇█▅         │
│                                                                 ██████▆████▇██████████████████████ ▁       │
│                                                                 ██████████████████████████████████▆█▄   ▄▄ │
│ running                                                         █▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆▆         │
│ peak 17                                                         ██████████████████████████████████▃        │
│                                                                 ████████████████████████████████████▂   ▁  │
│ queued                                                          █▇▇▆▆▅▅▅▄▄▄▃▃▃▂▂▁▁                         │
│ peak 770                                                        ███████████████████▇▇▇▆▅▄▄▃▃▂▂▁▁▁          │
│ queries/s                                                       █▁               ▄▁  ▂▂ ▄       ▁          │
│ peak 21                                                         ██▄█▆▆▄▆▆▅▆▃▆▄▅▆███▆▄██▆█▅██▆▆▆██▆         │
╰────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
╭─ running now (0) · longest first ───────────────────╮╭─ slowest nodes ─────────────────────────────────────╮
│ idle                                                ││ snapshot_hubspot__products_108     ████████   9.6s  │
│                                                     ││ stg_jaffle_shop__refunds_202       ███████▉   9.5s  │
│                                                     ││ model_snowplow__users_183          ███████▏   8.6s  │
│                                                     ││ test_snowplow__sessions_42         ██████▉·   8.3s  │
│                                                     ││ test_jaffle_shop__customers_782    ██████▊·   8.2s  │
│                                                     ││ test_snowplow__users_764           ██████▋·   8.0s  │
│                                                     ││ model_snowplow__customers_661      ██████▍·   7.7s  │
│                                                     ││ model_jaffle_shop__accounts_192    ██████▏·   7.4s  │
│                                                     ││ test_jaffle_shop__invoices_18      ██████··   7.3s  │
│                                                     ││ test_snowplow__events_266          █████▊··   7.0s  │
│                                                     ││ model_jaffle_shop__orders_623      ████▉···   5.9s  │
│                                                     ││ snapshot_jaffle_shop__sessions_501 ████▋···   5.5s  │
╰─────────────────────────────────────────────────────╯╰─────────────────────────────────────────────────────╯
╭─ caches ────────────────────────────────────────────╮╭─ invocations (3) ───────────────────────────────────╮
│ query cache   on ████████ 332 hit · 0 miss          ││ ✗ 19:03 build -s +ord…   46.3s          800 ✗⚠◆     │
│ schemas       warm · nothing to download            ││ ✓ 19:01 build            43.4s  -31%    800 ⚠◆      │
│ relations     4 schemas listed · 1.9s · 1 deferred  ││ ✓ 18:59 build            1m02s          800 ⚠       │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
│                                                     ││                                                     │
╰─────────────────────────────────────────────────────╯╰─────────────────────────────────────────────────────╯
```

<sub>`dbtop --demo`: three synthetic runs. The second rerun hit the query cache and finished 31% faster.</sub>

## Install

```sh
uv tool install git+ssh://git@github.com/dataders/dbtop
```

dbtop needs a dbt v2 project and nothing else: no configuration, no server, no account.

## Watch a dbt command

Put `dbtop` in front of the command you were going to run:

```sh
dbtop dbt build
dbtop dbt run -s my_model+
dbtop dbt test --select tag:nightly
```

dbtop starts dbt for you and shows the dashboard while it works. When dbt finishes, dbt's own summary
is printed as usual and dbtop exits with dbt's exit code, so it also works in scripts and CI.
Ctrl-C stops dbt, the same as it would without dbtop.

## Watch every run from a side pane

If you start dbt from somewhere else (your editor, another terminal, a script), turn on dbt's
telemetry once, for example in your shell profile:

```sh
export DBT_OTEL_FILE_NAME=otel.jsonl
```

Then run `dbtop` on its own anywhere inside the project, in a pane you keep open:

```sh
dbtop
```

Every dbt command you run in that project now shows up in dbtop as it happens.

## Look back at earlier runs

dbt keeps appending runs to the same telemetry file, so dbtop remembers them. The **invocations**
panel lists them, newest first, with how long each took compared with the previous run of the same
command. To watch them again:

```sh
dbtop --replay 10          # replay this project's recorded runs at 10x speed
```

## What you're looking at

| Panel | Answers |
|---|---|
| **header** | How long has it been running, which phase is it in, how many nodes are done, how fast, when will it finish? |
| **completion by node type** | How far along are models, tests, seeds and snapshots? |
| **phases** | Where did the time go: parsing, deferral, schema downloads, rendering, analysis? |
| **activity** | Is dbt busy or waiting? Nodes finished per second, nodes running, queued, queries per second. |
| **running now** | What is executing right now, and is anything stuck? Longest-running first. |
| **slowest nodes** | Which finished nodes took the longest? |
| **caches** | Was this run warm or cold? (below) |
| **invocations** | How did this run compare with earlier ones? ✓ ok, ✗ errors, ⚠ warnings, ◆ cache hits. |
| **dbt output** | dbt's own console output, when dbtop started dbt. |

### Caches

dbt v2 caches several things between runs, and a warm cache is often the difference between a
slow run and a fast one. The **caches** panel shows, for the current run:

- **query cache**: how many of dbt's warehouse queries were answered from the cache (hits) versus
  sent to the warehouse (misses). The query cache is in beta; turn it on with
  `export DBT_BETA_USE_QUERY_CACHE=true`.
- **schemas**: table schemas dbt had to download because they weren't cached yet, or "warm" when
  it needed none.
- **relations**: schemas dbt listed in the warehouse, including those for deferral to production.

And, from your project's `target/` folder, what's already cached on disk: the query cache, the
warehouse schema cache, saved parse state, the info_schema (flagged *stale* when it's older than
your last parse) and when the deferral state was last fetched.

## Customize

Choose and arrange panels with `--layout`: rows top to bottom separated by `/`, panels in a row
separated by `,`. `dbtop --list-panels` shows them all.

```sh
dbtop --layout "header / activity / running,history" dbt build
```

| Panel | |
|---|---|
| `header` | clock, phase, nodes, throughput, running/queued, ETA |
| `progress` | overall bar plus one per node type |
| `phases` | phase timeline with durations |
| `activity` | per-second charts: nodes done, running, queued, queries |
| `running` | nodes executing now, longest first |
| `slowest` | finished nodes by duration |
| `caches` | query, schema and relation caches; what's cached on disk |
| `history` | earlier invocations with duration changes |
| `console` | dbt's console output (when dbtop starts dbt) |
| `packages` | finished nodes per package, outcomes, warnings |
| `recent` | scrolling log of finished nodes |

Other options:

| Option | |
|---|---|
| `--project-dir DIR` | the dbt project (default: the nearest `dbt_project.yml` above the current folder) |
| `--tail` | when watching, skip earlier runs and show only new ones |
| `--replay SPEED` | replay recorded runs |
| `--demo` | synthetic runs, to try dbtop without a project |
| `--snapshot` | print one frame and exit (`--width`, `--height`) |
| `-f, --file PATH` | read a specific telemetry file |
| `--fps N` | refresh rate, default 6 |

`pip`/`uv` extra: `dbtop[parquet]` adds entry counts for the parquet-backed caches.

## Write your own panel

A panel is a small Python class: a `name`, and a `render()` that returns anything
[rich](https://github.com/Textualize/rich) can draw. `ctx.state` is the current run
([`RunState`](src/dbtop/state.py)) and `ctx.history` the earlier ones.

```python
from dbtop import Panel, register

@register
class Failures(Panel):
    name = "failures"

    def reset(self):                    # on start, and whenever a new dbt run begins
        self.failed = []

    def ingest(self, ev, state):        # every telemetry event
        if (ev.name.startswith("Node processed") and ev.is_end
                and ev.attrs.get("node_outcome") == "NODE_OUTCOME_ERROR"):
            self.failed.append(ev.attrs["name"])

    def height(self, ctx):              # rows including the border; None = share the spare space
        return len(self.failed) + 2

    def render(self, ctx):              # ctx.width and ctx.height are the inner size
        return "\n".join(self.failed) or "no failures"
```

Ship panels as their own package with an entry point; dbtop loads them at startup:

```toml
[project.entry-points."dbtop.panels"]
errors = "dbtop_errors:Errors"
```

[`examples/dbtop-errors`](examples/dbtop-errors) is a complete plugin.

## How it works

dbt v2 can write OpenTelemetry spans for everything it does to a JSON-lines file, set with
`--otel-file-name` or `DBT_OTEL_FILE_NAME`. The file lives in dbt's log folder (`logs/` unless you
set `--log-path`), and each run is appended to it. dbtop reads that file as it grows:

```
otel.jsonl ─▶ Source ─────────▶ Event ───────────▶ RunState ───────▶ Panels ──────────▶ screen
              (follow/replay)   (span start/end)   (+ history)       (own state too)
```

> Use `--otel-file-name` (or the environment variable) on its own. `--log-format otel` also turns
> dbt's console output and `dbt.log` into OTEL JSON, and `dbt.log` stops being written.

| Span or log | Used for |
|---|---|
| `dbt invocation (…)` | run start/end, command, error and warning totals; a new one starts a new run |
| `Phase: NAME (nodes: N)` | phase timeline and per-phase node totals |
| `Node processed (…)` | node start/end, type, outcome, duration |
| `Thread pool wait` | separates queued nodes from running ones |
| `Node evaluated (…)` | per-phase progress |
| `Query executed` | query counts and concurrency |
| `GenericOp` / `GenericOpItem` | cache hydration: `hydrate_relation_cache`, `hydrate_schema_cache_*` |
| log `Query Cache Phase '…' - Fetched/Missed node` | query cache hits and misses |

Log records are mostly compiled SQL, so dbtop skips them without decoding, except lines containing
one of `dbtop.events.LOG_MARKERS`; a plugin can add its own marker. Parsing a 150 MB file takes
about two seconds.

## Roadmap

- [ ] **Project browser** (`dbtop browse`): yazi-style navigation of packages, folders and nodes, with
      SQL, columns, lineage, recent timings and cache state in a preview pane
- [ ] **Stuck-node alerts**: flag nodes running far longer than in earlier runs
- [ ] **Better ETA**: use earlier runs and remaining DAG depth instead of a 10 s moving average
- [ ] **Critical path**: which running node blocks the most downstream work
- [ ] **Per-node comparison** with the previous run ("3× slower than last time")
- [ ] **Interactivity**: keys to switch layouts, pause, and drill into a node
- [ ] **OTLP source**: receive spans over the network instead of from a file
- [ ] **Themes and a config file** for default layout and colours

## Develop

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run dbtop --demo
```
