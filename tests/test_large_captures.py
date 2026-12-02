"""Guards for large captures. They count work instead of timing it."""

import importlib.util
import ipaddress
import random
from pathlib import Path

import pytest

from flowreel.flows import Flow, load_flows
from flowreel.formatting import human_bytes
from flowreel.view import ReplayView

tui = pytest.importorskip("flowreel.tui")

ROOT = Path(__file__).resolve().parent.parent
START = 1764650000.0
APPS = ["DNS", "TLS.ExampleVideo", "QUIC.ExampleChat", "HTTP"]


def _flows(count: int, seed: int = 3) -> list[Flow]:
    rng = random.Random(seed)
    flows = []
    for number in range(count):
        first = START + rng.uniform(0, 100)
        flows.append(
            Flow(
                flow_id=str(number),
                transport="TCP",
                first_seen=first,
                last_seen=first + rng.uniform(0, 20),
                client_ip=f"192.0.2.{rng.randint(1, 254)}",
                client_port=rng.randint(32768, 60999),
                server_ip=f"198.51.100.{rng.randint(1, 254)}",
                server_port=443,
                app=rng.choice(APPS),
                server_name="video.example",
                c2s_bytes=rng.randint(60, 10**6),
                s2c_bytes=rng.randint(60, 10**9),
            )
        )
    return flows


def _frame(view: ReplayView) -> None:
    tui.compose(view, "big.csv", 120, 40)


@pytest.fixture
def view() -> ReplayView:
    view = ReplayView(_flows(3000))
    view.step(50)
    return view


def test_frames_without_changes_reuse_the_rows(view):
    _frame(view)
    built = view.rows_built
    for _ in range(10):
        view.tick(0.1)  # paused: nothing moves
        _frame(view)
    assert view.rows_built == built


def test_rows_are_rebuilt_once_per_frame_at_most_while_playing(view):
    view.toggle_play()
    built = view.rows_built
    for _ in range(10):
        view.tick(0.1)
        _frame(view)
    assert view.rows_built - built <= 10


def test_rows_are_rebuilt_when_their_inputs_change(view):
    view.rows()
    for change in (
        lambda: view.set_filter("app:tls"),
        view.cycle_sort,
        view.toggle_show_all,
        lambda: view.step(5),
    ):
        built = view.rows_built
        change()
        view.rows()
        assert view.rows_built == built + 1


def test_cached_rows_match_a_fresh_view(view):
    states = [
        lambda v: None,
        lambda v: v.set_filter("app:quic"),
        lambda v: v.cycle_sort(),
        lambda v: v.toggle_show_all(),
        lambda v: v.step(7),
        lambda v: v.set_filter(""),
    ]
    applied = []
    for state in states:
        state(view)
        applied.append(state)
        fresh = ReplayView(view.timeline.flows)
        fresh.step(50)
        for done in applied:
            done(fresh)
        assert [f.flow_id for f in view.rows()] == [f.flow_id for f in fresh.rows()]


def test_the_capture_is_measured_once_not_on_every_frame(view, monkeypatch):
    calls = 0

    def counting(count: int) -> str:
        nonlocal calls
        calls += 1
        return human_bytes(count)

    monkeypatch.setattr(tui, "human_bytes", counting)
    tui._natural_widths.cache_clear()
    for _ in range(6):
        view.tick(0.1)
        _frame(view)
    info = tui._natural_widths.cache_info()
    assert (info.misses, info.hits) == (1, 5)  # measured on the first frame only
    calls = 0
    for _ in range(5):
        view.tick(0.1)
        _frame(view)
    # Later frames format only what is on screen: a few dozen rows and the detail panel.
    assert calls <= 5 * (3 * 40 + 2)


def test_bytes_width_matches_formatting_every_count():
    edges = [0, 1, 1023, 1024, 1535, 10239, 1048575, 1048576, 10**9, 2**30, 2**40, 5 * 2**40]
    flows = _flows(500)
    flows += [
        Flow(
            flow_id=f"e{n}",
            transport="TCP",
            first_seen=START,
            last_seen=START,
            client_ip="192.0.2.1",
            client_port=1,
            server_ip="198.51.100.1",
            server_port=1,
            app="TLS",
            c2s_bytes=value,
            s2c_bytes=0,
        )
        for n, value in enumerate(edges)
    ]
    for subset in (flows[:1], flows[:50], flows[500:], flows):
        brute = max(
            len(human_bytes(n)) for f in subset for n in (f.c2s_bytes, f.s2c_bytes, f.total_bytes)
        )
        assert tui._bytes_width(subset) == brute


def _synth_module():
    spec = importlib.util.spec_from_file_location("synth_flows", ROOT / "scripts/synth_flows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DOCUMENTATION = [
    ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]


def test_synthetic_capture_uses_only_documentation_values(tmp_path):
    path = tmp_path / "flows.csv"
    _synth_module().write(path, 500, 60.0, seed=1)
    flows = load_flows(path)
    assert len(flows) == 500
    for flow in flows:
        for address in (flow.client_ip, flow.server_ip):
            assert any(ipaddress.ip_address(address) in net for net in DOCUMENTATION)
        assert flow.server_name == "" or flow.server_name.endswith(".example")
