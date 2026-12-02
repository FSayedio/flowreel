from dataclasses import replace
from pathlib import Path

import pytest

from flowreel.flows import load_flows

tui = pytest.importorskip("flowreel.tui")

DATA = Path(__file__).parent / "data"


def test_empty_category_and_risk_are_hidden():
    # nDPI 6.0 writes neither column.
    flow = load_flows(DATA / "flows_ndpi_6_0.csv")[1]
    header = tui._detail_lines(flow)[0]
    assert header == "HTTP.ExamplePhotos"
    assert "category" not in header
    assert "risk" not in header


def test_category_and_risk_are_shown_when_present(flows):
    http = replace(flows[3], category="Web")
    header = tui._detail_lines(http)[0]
    assert header == "HTTP   category: Web   risk: Clear-Text Credentials"
