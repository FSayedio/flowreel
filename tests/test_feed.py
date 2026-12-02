import io

import pytest

from flowreel import feed
from flowreel.cli import main
from flowreel.flows import Flow
from flowreel.timeline import Timeline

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


def _counts(flows, every):
    return [(len(i.flows), i.new, i.ended) for i in feed.intervals(Timeline(flows), every)]


def test_intervals_count_active_new_and_ended_flows(flows):
    assert _counts(flows, 10) == [(3, 3, 1), (3, 1, 1), (2, 0, 1), (2, 1, 1)]


def test_intervals_list_the_newest_flow_first(flows):
    first, second, *_ = feed.intervals(Timeline(flows), 10)
    assert [flow.flow_id for flow in first.flows] == ["3", "2", "1"]
    assert [flow.flow_id for flow in second.flows] == ["4", "3", "2"]


def test_intervals_cover_the_replay_and_report_skipped_idle_time(flows):
    timeline = Timeline(flows)
    found = list(feed.intervals(timeline, 10))
    assert [i.replay_start for i in found] == [0, 10, 20, 30]
    assert found[-1].replay_end == pytest.approx(timeline.duration)
    assert [round(i.idle_skipped, 1) for i in found] == [0, 0, 0, 9.5]


def test_a_multi_year_gap_fits_in_one_interval():
    flows = [_flow("1", 0, 2), _flow("2", 1, 3), _flow("3", 3 + FOUR_YEARS, 5 + FOUR_YEARS)]
    (only,) = feed.intervals(Timeline(flows), 30)
    assert len(only.flows) == 3
    assert only.idle_skipped == pytest.approx(FOUR_YEARS)


def test_filters_apply_to_each_interval(flows):
    found = list(feed.intervals(Timeline(flows), 10, lambda flow: flow.app == "QUIC"))
    assert [len(i.flows) for i in found] == [1, 1, 1, 0]


def test_interval_length_must_be_positive(flows):
    with pytest.raises(ValueError):
        next(feed.intervals(Timeline(flows), 0))


def test_rendered_interval_uses_grouped_columns(flows):
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline)
    lines = table.render(next(feed.intervals(timeline, 10)))
    assert lines[0].startswith("╭─ 00:00 → 00:10 · 3 active · 3 new · 1 ended ─")
    assert lines[0].endswith("╮")
    assert lines[1].split("│")[0].strip() == "AGE"
    assert [part.split() for part in lines[1].split("│")] == [
        ["AGE"],
        ["CLIENT", "IP", "PORT"],
        ["SERVER", "IP", "PORT"],
        ["L4", "APPLICATION"],
        ["UP", "DOWN", "TOTAL"],
        ["DOMAIN"],
    ]
    assert "─┼─" in lines[2]
    assert [part.strip() for part in lines[4].split("│")] == [
        "9",
        "192.0.2.10 51001",
        "198.51.100.20  443",
        "TCP TLS.ExampleVideo",
        "8.8 KB  1.0 MB  1.0 MB",
        "video.example",
    ]
    assert "snapshot" not in "\n".join(lines).lower()


def test_every_interval_lines_up_with_the_first(flows):
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline)
    rendered = [table.render(i) for i in feed.intervals(timeline, 10)]
    headers = {lines[1] for lines in rendered}
    assert len(headers) == 1
    divider_positions = {
        tuple(i for i, char in enumerate(line) if char == "│")
        for lines in rendered
        for line in lines[1:2] + lines[3:]
    }
    assert len(divider_positions) == 1


def test_skipped_idle_time_is_noted_in_the_title(flows):
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline)
    last = list(feed.intervals(timeline, 10))[-1]
    assert "· skipped 10 s idle" in table.render(last)[0]


def test_empty_interval_says_so(flows):
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline)
    found = list(feed.intervals(timeline, 10, lambda flow: flow.app == "QUIC"))
    assert table.render(found[-1])[1:] == ["   no active flows"]


def test_colour_marks_ended_flows_dim_and_applications_green(flows):
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline, style=feed.Style(colour=True))
    lines = table.render(next(feed.intervals(timeline, 10)))
    dns = next(line for line in lines if "DNS" in line)
    video = next(line for line in lines if "ExampleVideo" in line)
    assert dns.startswith("\x1b[2m")
    assert "\x1b[32mTLS.ExampleVideo" in video


def test_narrow_width_shrinks_application_then_domain(flows):
    timeline = Timeline(flows)
    wide = feed.FeedTable(timeline)
    narrow = feed.FeedTable(timeline, width=97)
    assert narrow.widths[6] == len("APPLICATION") < wide.widths[6]
    assert narrow.widths[-1] < wide.widths[-1]
    for line in narrow.render(next(feed.intervals(timeline, 10)))[1:]:
        assert len(line) <= 96


def test_run_waits_for_each_interval_at_the_chosen_speed(flows):
    waits: list[float] = []
    out = io.StringIO()
    count = feed.run(flows, 10, out, speed=2, wait=True, sleep=waits.append)
    assert count == 4
    assert waits == pytest.approx([5, 5, 5, 1.25])
    assert out.getvalue().count("╭─") == 4


def test_run_without_wait_never_sleeps(flows):
    feed.run(flows, 10, io.StringIO(), wait=False, sleep=lambda _: pytest.fail("slept"))


def test_feed_command_prints_plain_intervals_when_piped(new_csv, capsys):
    assert main(["feed", str(new_csv), "--every", "10"]) == 0
    out = capsys.readouterr().out
    assert out.count("╭─") == 4
    assert "\x1b[" not in out
    assert "TLS.ExampleVideo" in out


def test_feed_command_colour_and_filter(new_csv, capsys):
    assert main(["feed", str(new_csv), "--color", "always", "-f", "app:quic"]) == 0
    out = capsys.readouterr().out
    assert "\x1b[" in out
    assert "QUIC" in out and "ExampleVideo" not in out


def test_feed_command_rejects_a_zero_interval(new_csv, capsys):
    assert main(["feed", str(new_csv), "--every", "0"]) == 2
    assert "--every" in capsys.readouterr().err
