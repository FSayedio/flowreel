from pathlib import Path

import pytest

from flowreel.flows import Flow, load_flows

DATA = Path(__file__).parent / "data"


@pytest.fixture
def new_csv() -> Path:
    return DATA / "flows_new.csv"


@pytest.fixture
def old_csv() -> Path:
    return DATA / "flows_old.csv"


@pytest.fixture
def flows(new_csv: Path) -> list[Flow]:
    return load_flows(new_csv)
