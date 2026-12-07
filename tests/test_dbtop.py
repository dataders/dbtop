from __future__ import annotations

import io
import json

import pytest
from rich.console import Console

from dbtop import Panel, cli, demo, register, registry
from dbtop.dashboard import DEFAULT_LAYOUT, Dashboard, parse_layout
from dbtop.events import parse_line
from dbtop.sources import FollowSource, ReplaySource

NODES = 200


@pytest.fixture(scope="module")
def run_events():
    return demo.generate(nodes=NODES, seed=1)


def render_text(dash: Dashboard, now: int, width: int, height: int) -> str:
    console = Console(file=io.StringIO(), width=width, height=height, color_system=None, legacy_windows=False)
    console.print(dash.render(now, width, height), height=height)
    return console.file.getvalue()


# ---------------------------------------------------------------- events
def test_parse_line_skips_log_records_and_junk():
    assert parse_line('{"record_type":"LogRecord","body":"x"}') is None
    assert parse_line("not json") is None
    assert parse_line("") is None
    ev = parse_line(
        json.dumps(
            {
                "record_type": "SpanEnd",
                "span_name": "s",
                "span_id": "a",
                "start_time_unix_nano": "10",
                "end_time_unix_nano": "25",
            }
        )
    )
    assert ev.kind == "end" and ev.ts == 25 and not ev.is_start


# ----------------------------------------------------------------- state
def test_state_counts_a_whole_run(run_events):
    dash = Dashboard()
    for ev in run_events:
        dash.ingest(ev)
    st = dash.state
    assert st.done == st.total_nodes == NODES
    assert sum(st.outcomes.values()) == NODES
    assert st.running == 0 and st.queued == 0 and st.open_queries == 0
    assert st.end is not None
    assert all(p.end for p in st.phases.values())
    assert st.evaluated["RENDER"] == NODES and st.evaluated["ANALYZE"] == NODES


def test_new_invocation_resets_state_and_panels(run_events):
    seen = []

    class Counting(Panel):
        name = "counting-test"

        def reset(self):
            seen.append("reset")

        def render(self, ctx):
            return ""

    register(Counting)
    dash = Dashboard("header / counting-test")
    for ev in run_events:
        dash.ingest(ev)
    resets_after_one = seen.count("reset")
    for ev in run_events:
        dash.ingest(ev)
    assert dash.state.done == NODES  # not 2x: the second invocation replaced the first
    assert seen.count("reset") == resets_after_one + 1


# ---------------------------------------------------------------- panels
@pytest.mark.parametrize("width,height", [(60, 24), (100, 32), (180, 50)])
@pytest.mark.parametrize("progress", [0.0, 0.4, 1.0])
def test_every_panel_renders(run_events, width, height, progress):
    names = sorted(registry.available())
    dash = Dashboard(" / ".join(names))
    cut = int(len(run_events) * progress)
    for ev in run_events[:cut]:
        dash.ingest(ev)
    now = run_events[max(cut - 1, 0)].ts
    out = render_text(dash, now, width, height)
    assert out.count("\n") >= height - 1


def test_default_layout_shows_progress(run_events):
    dash = Dashboard()
    for ev in run_events:
        dash.ingest(ev)
    out = render_text(dash, run_events[-1].ts, 130, 40)
    assert f"{NODES}/{NODES}" in out
    assert "100.0%" in out and "DONE" in out


# ---------------------------------------------------------------- layout
def test_parse_layout():
    assert parse_layout(DEFAULT_LAYOUT)[1] == ["progress", "phases"]
    assert parse_layout(" header /  / slowest , recent ") == [["header"], ["slowest", "recent"]]
    with pytest.raises(KeyError, match="unknown panel 'nope'"):
        parse_layout("header / nope")
    with pytest.raises(ValueError):
        parse_layout(" / ")


def test_custom_panel_plugs_into_layout(run_events):
    @register
    class Errors(Panel):
        name = "errors-test"
        title = "errors"

        def reset(self):
            self.n = 0

        def ingest(self, ev, state):
            if (
                ev.name.startswith("Node processed")
                and not ev.is_start
                and ev.attrs.get("node_outcome") == "NODE_OUTCOME_ERROR"
            ):
                self.n += 1

        def height(self, ctx):
            return 3

        def render(self, ctx):
            return f"node errors: {self.n}"

    dash = Dashboard("header / errors-test")
    for ev in run_events:
        dash.ingest(ev)
    assert f"node errors: {dash.state.outcomes['error']}" in render_text(dash, run_events[-1].ts, 80, 12)


# --------------------------------------------------------------- sources
def test_follow_source_tails_appends_and_detects_truncation(tmp_path):
    path = tmp_path / "otel.jsonl"
    src = FollowSource(str(path), from_start=True)
    assert src.poll() == ([], False) and src.idle  # file doesn't exist yet

    recs = demo.generate_records(nodes=5)
    lines = [json.dumps(r) for r in recs]
    path.write_text("\n".join(lines[:4]) + "\n" + lines[4][:10])  # last line only partly written
    events, reset = src.poll()
    assert len(events) == 4 and not reset

    with path.open("a") as fh:
        fh.write(lines[4][10:] + "\n")
    events, _ = src.poll()
    assert len(events) == 1  # the partial line completed

    path.write_text(lines[0] + "\n")  # a new dbt run replaced the file
    assert src.poll() == ([], True)
    events, reset = src.poll()
    assert len(events) == 1 and not reset


def test_replay_source_paces_events(run_events):
    clock = [0.0]
    src = ReplaySource(run_events, speed=10, clock=lambda: clock[0])
    first, _ = src.poll()
    assert 0 < len(first) < len(run_events)
    clock[0] = 1e6
    rest, _ = src.poll()
    assert len(first) + len(rest) == len(run_events) and src.finished


# ------------------------------------------------------------------- cli
def test_cli_list_panels_and_bad_layout(capsys):
    assert cli.main(["--list-panels"]) == 0
    assert "activity" in capsys.readouterr().out
    assert cli.main(["--layout", "header / nope"]) == 2
    assert "unknown panel" in capsys.readouterr().err


def test_cli_snapshot_of_file(tmp_path, capsys):
    path = tmp_path / "otel.jsonl"
    demo.write_jsonl(str(path), nodes=50)
    assert cli.main([str(path), "--snapshot", "--width", "100", "--height", "30"]) == 0
    assert "50/50" in capsys.readouterr().out
