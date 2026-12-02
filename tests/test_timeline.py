import pytest

from flowreel.timeline import Timeline

START = 1764650000.0


def test_bounds(flows):
    timeline = Timeline(flows)
    assert timeline.start == pytest.approx(START)
    assert timeline.end == pytest.approx(START + 41.0)
    assert timeline.real_duration == pytest.approx(41.0)
    # Nothing is active from 30.5 s to 40 s, so those 9.5 s replay as 1 s.
    assert timeline.gaps == [(pytest.approx(START + 30.5), pytest.approx(START + 40.0))]
    assert timeline.duration == pytest.approx(32.5)


def test_started_by_grows_with_position(flows):
    timeline = Timeline(flows)
    assert [flow.flow_id for flow in timeline.started_by(START)] == ["1"]
    assert [flow.flow_id for flow in timeline.started_by(START + 6)] == ["1", "2", "3"]
    assert len(timeline.started_by(START + 100)) == 5
    assert timeline.started_by(START - 1) == []


def test_active_at_excludes_finished_flows(flows):
    timeline = Timeline(flows)
    assert [flow.flow_id for flow in timeline.active_at(START + 11)] == ["2", "3", "4"]
    assert [flow.flow_id for flow in timeline.active_at(START + 35)] == []


def test_jumping_between_flow_starts(flows):
    timeline = Timeline(flows)
    assert timeline.next_start_after(START) == pytest.approx(START + 0.5)
    assert timeline.next_start_after(START + 12) == pytest.approx(START + 40)
    assert timeline.next_start_after(START + 40) == pytest.approx(timeline.end)
    assert timeline.previous_start_before(START + 12) == pytest.approx(START + 10)
    assert timeline.previous_start_before(START) == pytest.approx(START)


def test_clamp(flows):
    timeline = Timeline(flows)
    assert timeline.clamp(0) == timeline.start
    assert timeline.clamp(START + 1e6) == timeline.end


def test_empty_timeline():
    timeline = Timeline([])
    assert timeline.duration == 0
    assert timeline.started_by(10) == []
    assert timeline.next_start_after(0) == 0
