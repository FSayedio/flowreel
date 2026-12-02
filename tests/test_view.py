import pytest

from flowreel.filters import FilterError
from flowreel.view import SPEEDS, ReplayView

START = 1764650000.0


def shown(view):
    return [flow.flow_id for flow in view.rows()]


def test_starts_paused_at_the_beginning(flows):
    view = ReplayView(flows)
    assert not view.playing
    assert view.offset == 0
    assert shown(view) == ["1"]


def test_tick_only_advances_while_playing(flows):
    view = ReplayView(flows)
    view.tick(5)
    assert view.offset == 0
    view.toggle_play()
    view.tick(5)
    assert view.offset == pytest.approx(5.0)
    assert shown(view) == ["3", "2", "1"]


def test_speed_scales_the_replay(flows):
    view = ReplayView(flows)
    view.toggle_play()
    view.faster()
    view.faster()
    assert view.speed == 4.0
    view.tick(2.5)
    assert view.offset == pytest.approx(10.0)


def test_speed_stays_within_bounds(flows):
    view = ReplayView(flows)
    for _ in range(50):
        view.faster()
    assert view.speed == SPEEDS[-1]
    for _ in range(50):
        view.slower()
    assert view.speed == SPEEDS[0]


def test_playback_stops_at_the_end_and_restarts(flows):
    view = ReplayView(flows)
    view.toggle_play()
    view.tick(1000)
    assert view.at_end
    assert not view.playing
    view.toggle_play()
    assert view.playing
    assert view.offset == 0


def test_stepping_and_jumping(flows):
    view = ReplayView(flows)
    view.step(-10)
    assert view.offset == 0
    view.jump_next_flow()
    assert view.offset == pytest.approx(0.5)
    view.step(11.5)
    view.jump_previous_flow()
    assert view.offset == pytest.approx(10.0)
    view.jump_end()
    assert shown(view) == ["5", "4", "3", "2", "1"]
    view.jump_start()
    assert shown(view) == ["1"]


def test_show_all_ignores_the_position(flows):
    view = ReplayView(flows)
    view.toggle_show_all()
    assert len(view.rows()) == 5
    assert view.has_started(view.rows()[0])
    assert not view.has_started(view.rows()[4])


def test_sorting(flows):
    view = ReplayView(flows)
    view.jump_end()
    view.cycle_sort()
    assert view.sort == "bytes"
    assert shown(view)[0] == "2"
    view.cycle_sort()
    assert view.sort == "app"
    assert shown(view) == ["1", "4", "3", "5", "2"]
    view.cycle_sort()
    assert view.sort == "time"


def test_filter_applies_and_bad_filter_keeps_the_old_one(flows):
    view = ReplayView(flows)
    view.jump_end()
    view.set_filter("app:tls")
    assert shown(view) == ["5", "2"]
    with pytest.raises(FilterError):
        view.set_filter("colour:blue")
    assert view.filter_text == "app:tls"
    assert shown(view) == ["5", "2"]
    view.set_filter("")
    assert len(view.rows()) == 5


def test_selection_is_kept_inside_the_list(flows):
    view = ReplayView(flows)
    view.jump_end()
    view.move(100)
    assert view.selected == 4
    assert view.selected_flow().flow_id == "1"
    view.set_filter("app:dns")
    assert view.selected_flow().flow_id == "1"
    view.set_filter("nothing-matches-this")
    assert view.selected_flow() is None
    view.move(1)
    assert view.selected == 0


def test_active_flows_are_tracked(flows):
    view = ReplayView(flows)
    view.step(11)
    active = [flow.flow_id for flow in view.rows() if view.is_active(flow)]
    assert active == ["4", "3", "2"]


def test_newest_flow_is_on_top_and_oldest_at_the_bottom(flows):
    view = ReplayView(flows)
    view.jump_end()
    rows = view.rows()
    starts = [flow.first_seen for flow in rows]
    assert starts == sorted(starts, reverse=True)
    assert rows[-1].flow_id == "1"


def test_show_all_puts_flows_not_started_yet_below(flows):
    view = ReplayView(flows)
    view.step(6)
    view.toggle_show_all()
    assert shown(view) == ["3", "2", "1", "4", "5"]


def test_selection_stays_on_its_flow_as_new_flows_arrive(flows):
    view = ReplayView(flows)
    view.step(6)
    view.move(2)
    assert view.selected_flow().flow_id == "1"
    view.toggle_play()
    view.tick(5)
    assert shown(view)[0] == "4"
    assert view.selected_flow().flow_id == "1"
    view.step(-6)
    assert view.selected_flow().flow_id == "1"


def test_top_row_follows_the_newest_flow(flows):
    view = ReplayView(flows)
    view.toggle_play()
    view.tick(1)
    assert view.selected_flow().flow_id == "2"
    view.tick(10)
    assert view.selected == 0
    assert view.selected_flow().flow_id == "4"
