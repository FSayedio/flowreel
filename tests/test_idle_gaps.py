"""Idle stretches longer than five seconds replay as one second."""

import pytest

from flowreel.flows import Flow
from flowreel.formatting import clock, span
from flowreel.timeline import Timeline
from flowreel.view import SKIP_NOTE_SECONDS, ReplayView

START = 1436720952.561
FOUR_YEARS = 4 * 365 * 86400.0


def _flow(flow_id: str, first: float, last: float) -> Flow:
    return Flow(
        flow_id=flow_id,
        transport="TCP",
        first_seen=START + first,
        last_seen=START + last,
        client_ip="192.0.2.10",
        client_port=51000 + int(flow_id),
        server_ip="198.51.100.20",
        server_port=443,
        app="TLS",
    )


@pytest.fixture
def years_apart() -> list[Flow]:
    # Active from 0 s to 3 s, then nothing for four years, then 2 s more.
    return [
        _flow("1", 0.0, 2.0),
        _flow("2", 1.0, 3.0),
        _flow("3", 3.0 + FOUR_YEARS, 5.0 + FOUR_YEARS),
    ]


@pytest.fixture
def no_gaps() -> list[Flow]:
    # Idle stretches of 4.9 s and exactly 5 s: neither is long enough to collapse.
    return [
        _flow("1", 0.0, 1.0),
        _flow("2", 5.9, 7.0),
        _flow("3", 12.0, 20.0),
    ]


# --- a capture with a multi-year gap ---------------------------------------


def test_multi_year_gap_replays_as_one_second(years_apart):
    timeline = Timeline(years_apart)
    assert timeline.real_duration == pytest.approx(FOUR_YEARS + 5.0)
    assert timeline.gaps == [(START + 3.0, START + 3.0 + FOUR_YEARS)]
    assert timeline.duration == pytest.approx(6.0)


def test_replay_and_real_time_convert_both_ways(years_apart):
    timeline = Timeline(years_apart)
    assert timeline.to_replay(START + 2.0) == pytest.approx(2.0)
    assert timeline.to_replay(START + 3.0 + FOUR_YEARS / 2) == pytest.approx(3.5)
    assert timeline.to_replay(START + 4.0 + FOUR_YEARS) == pytest.approx(5.0)
    for replay in (0.0, 1.5, 3.0, 3.25, 4.0, 5.5, 6.0):
        assert timeline.to_replay(timeline.to_real(replay)) == pytest.approx(replay)
    assert timeline.to_real(5.0) == pytest.approx(START + 4.0 + FOUR_YEARS)


def test_playback_crosses_the_gap_in_one_second(years_apart):
    view = ReplayView(years_apart)
    view.toggle_play()
    view.tick(3.5)
    assert view.offset == pytest.approx(3.5)
    assert len(view.rows()) == 2
    assert view.skip_note == f"skipped {span(FOUR_YEARS)} of idle time"
    assert view.skip_note == "skipped 4 years of idle time"
    view.tick(1.0)
    assert len(view.rows()) == 3
    view.tick(1.0)
    view.tick(1.0)
    assert view.at_end
    assert not view.playing
    assert view.offset == pytest.approx(view.timeline.duration)


def test_stepping_and_clock_use_replay_time(years_apart):
    view = ReplayView(years_apart)
    view.step(3.0)
    assert view.skip_note == ""
    view.step(1.0)
    assert view.offset == pytest.approx(4.0)
    assert view.position == pytest.approx(START + 3.0 + FOUR_YEARS)
    assert view.skip_note.startswith("skipped 4 years")
    view.step(-1.0)
    assert view.offset == pytest.approx(3.0)
    assert clock(view.timeline.duration) == "00:06.0"


def test_skip_note_expires(years_apart):
    view = ReplayView(years_apart)
    view.jump_next_flow()
    view.jump_next_flow()
    assert view.skip_note
    view.tick(SKIP_NOTE_SECONDS - 0.5)
    assert view.skip_note
    view.tick(1.0)
    assert view.skip_note == ""


def test_age_column_counts_real_seconds(years_apart):
    tui = pytest.importorskip("flowreel.tui")
    view = ReplayView(years_apart)
    first, _, later = view.timeline.flows
    assert tui._row_cells(later, view)[0] == ""
    view.jump_end()
    assert tui._row_cells(first, view)[0] == "1460d"
    assert tui._row_cells(later, view)[0] == "2"


# --- a capture without gaps: nothing changes --------------------------------


def test_no_gaps_means_replay_time_is_real_time(no_gaps):
    timeline = Timeline(no_gaps)
    assert timeline.gaps == []
    assert timeline.duration == pytest.approx(timeline.real_duration) == pytest.approx(20.0)
    for seconds in (0.0, 0.5, 3.0, 5.9, 11.0, 12.0, 19.99, 20.0):
        assert timeline.to_replay(START + seconds) == pytest.approx(seconds)
        assert timeline.to_real(seconds) == pytest.approx(START + seconds)


def test_no_gaps_playback_matches_real_time(no_gaps):
    view = ReplayView(no_gaps)
    view.toggle_play()
    for _ in range(100):
        view.tick(0.1)
    assert view.position == pytest.approx(START + 10.0)
    assert view.offset == pytest.approx(10.0)
    assert view.skip_note == ""
    view.step(5.0)
    assert view.position == pytest.approx(START + 15.0)
    assert view.skip_note == ""
