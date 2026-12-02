"""The replay screen, composed headless: layout, states, markers and glyphs."""

from dataclasses import replace
from pathlib import Path

import pytest

from flowreel.flows import load_flows
from flowreel.view import ReplayView

tui = pytest.importorskip("flowreel.tui")

DATA = Path(__file__).parent / "data"


def screen(view, width=120, height=30, **options):
    return tui.screen_text(tui.compose(view, "sample.csv", width, height, **options))


def segments(view, width=120, height=30, **options):
    return tui.compose(view, "sample.csv", width, height, **options)


@pytest.fixture
def view(flows):
    return ReplayView(flows)


def test_screen_fills_the_terminal_without_overflowing(view):
    view.jump_end()
    lines = screen(view)
    assert len(lines) == 30
    assert max(len(line) for line in lines) <= 119


def test_title_bar_shows_file_state_clock_and_speed(view):
    title = screen(view)[0]
    assert title.startswith(" flowreel · sample.csv")
    assert "‖ PAUSED  00:00.0 / 00:32.5  ·  ×1" in title
    view.toggle_play()
    assert "▶ PLAYING" in screen(view)[0]
    view.jump_end()
    assert "■ END" in screen(view)[0]


def test_progress_bar_marks_collapsed_idle_gaps(view, flows):
    bar = screen(view)[1]
    assert bar.count("┊") == len(view.timeline.gaps) == 1
    no_gaps = ReplayView(flows[:4])
    assert "┊" not in screen(no_gaps)[1]


def test_progress_bar_fills_as_the_replay_advances(view):
    view.step(view.timeline.duration / 2)
    bar = screen(view)[1]
    assert abs(bar.count("━") - bar.count("─")) <= 2


def test_filter_bar_shows_filter_sort_count_and_skip_note(view):
    view.jump_end()
    line = screen(view)[2]
    assert line.startswith(" / filter: (none)    sort newest    5 of 5 flows")
    view.set_filter("app:tls")
    assert " / filter: app:tls" in screen(view)[2]
    assert "2 of 5 flows" in screen(view)[2]
    view.set_filter("")
    view.jump_start()
    view.step(31)
    assert "» skipped 10 s of idle time" in screen(view)[2]


def test_errors_show_in_the_filter_bar(view):
    assert "unknown filter key" in screen(view, message="unknown filter key: colour")[2]


def test_table_has_grouped_columns_in_order(view):
    header, rule = screen(view)[4:6]
    assert [part.split() for part in header.split("│")] == [
        ["AGE"],
        ["CLIENT", "IP", "PORT"],
        ["SERVER", "IP", "PORT"],
        ["L4", "APPLICATION"],
        ["UP", "DOWN", "TOTAL"],
        ["DOMAIN"],
    ]
    assert rule.count("┼") == 5


def test_rows_line_up_with_the_header(view):
    view.jump_end()
    lines = screen(view)
    header = lines[4]
    dividers = [i for i, char in enumerate(header) if char == "│"]
    for row in lines[6:11]:
        assert [i for i, char in enumerate(row) if char == "│"] == dividers


def test_rows_carry_state_markers_and_the_selection_pointer(view):
    view.step(11)
    rows = screen(view)[6:10]
    assert rows[0].startswith(" ▸ ● ")
    assert "HTTP" in rows[0]
    assert rows[1].startswith("   ● ") and "QUIC" in rows[1]
    assert rows[3].startswith("   ○ ") and "DNS" in rows[3]


def test_row_roles_colour_application_and_bytes_but_dim_ended_flows(view):
    view.step(11)
    lines = segments(view)
    active, ended = lines[7], lines[9]
    assert ("●", "accent") in active
    assert ("QUIC", "app") in [(text.strip(), role) for text, role in active]
    assert any(role == "bytes" for _, role in active)
    assert [role for _, role in ended] == ["dim"]


def test_selected_row_is_one_highlighted_segment(view):
    view.step(11)
    assert [role for _, role in segments(view)[6]] == ["selected"]


def test_show_all_marks_flows_not_started_yet(view):
    view.toggle_show_all()
    rows = screen(view)[6:11]
    assert sum(1 for row in rows if row.startswith("   · ")) == 4


def test_empty_states(view):
    view.set_filter("app:nothing-matches")
    assert "No flows match app:nothing-matches. Press c to clear the filter." in "\n".join(
        screen(view)
    )


def test_detail_panel_hides_empty_category_and_risk():
    flow = load_flows(DATA / "flows_ndpi_6_0.csv")[1]
    text = tui.screen_text(tui._detail_lines(flow, 120, tui.UNICODE))
    assert text[0].startswith(" ── HTTP.ExamplePhotos ──")
    assert "category" not in "\n".join(text)
    assert "risk" not in "\n".join(text)
    assert "domain  photos.example" in text[2]


def test_detail_panel_shows_category_and_risk_when_present(flows):
    flow = replace(flows[3], category="Web")
    text = "\n".join(tui.screen_text(tui._detail_lines(flow, 120, tui.UNICODE)))
    assert "category  Web" in text
    assert "risk    Clear-Text Credentials" in text


def test_detail_panel_lists_endpoints_duration_and_traffic(flows):
    text = tui.screen_text(tui._detail_lines(flows[1], 120, tui.UNICODE))
    assert "client  192.0.2.10:51001" in text[1]
    assert "server  198.51.100.20:443  TCP" in text[1]
    assert "lasted  30.0 s" in text[1]
    assert "tls     TLSv1.3" in text[2]
    assert "up      8.8 KB · 120 pkts" in text[3]


def test_detail_panel_says_when_a_flow_was_turned_round(flows):
    plain = "\n".join(tui.screen_text(tui._detail_lines(flows[1], 120, tui.UNICODE)))
    turned = tui.screen_text(tui._detail_lines(replace(flows[1], swapped=True), 120, tui.UNICODE))
    assert "swapped" not in plain
    assert turned[3].endswith("note    client/server swapped")


def test_key_hints_and_legend_at_the_bottom(view):
    last = screen(view)[-1]
    assert last.startswith(" ● active  ○ ended  │  space play  ←→ step")
    assert last.endswith("? help  q quit")


def test_help_replaces_the_table(view):
    text = "\n".join(screen(view, help_on=True))
    assert "space   play or pause the replay" in text
    assert "press ? to go back" in text


def test_small_terminal_shows_a_message(view):
    lines = screen(view, width=70, height=12)
    assert len(lines) == 12
    text = "\n".join(lines)
    assert "Terminal too small" in text
    assert "at least 80 x 16, this is 70 x 12" in text


def test_minimum_size_still_shows_the_whole_layout(view):
    view.jump_end()
    lines = screen(view, width=tui.MIN_WIDTH, height=tui.MIN_HEIGHT)
    assert len(lines) == tui.MIN_HEIGHT
    assert max(len(line) for line in lines) <= tui.MIN_WIDTH - 1
    assert lines[-1].startswith(" ● active")


def test_ascii_glyphs_for_terminals_without_utf8(view):
    view.jump_end()
    text = "\n".join(screen(view, glyphs=tui.ASCII))
    assert text.isascii() or set(text) - set(map(chr, range(128))) == {"…"}


def test_application_keeps_its_width_before_the_domain_does(view):
    widths = tui._columns(120, view.timeline)
    assert widths[tui._APP] == len("TLS.ExampleVideo")


def test_age_is_seconds_then_days():
    from flowreel.formatting import age

    assert [age(s) for s in (0, 9.9, 30.2, 99999.9)] == ["0", "9", "30", "99999"]
    assert age(100000) == "1d"
    assert age(132075369) == "1528d"


def test_row_cells_split_the_five_tuple_and_up_down_bytes(view, flows):
    view.jump_end()
    assert tui._row_cells(flows[1], view) == [
        "40",
        "192.0.2.10",
        "51001",
        "198.51.100.20",
        "443",
        "TCP",
        "TLS.ExampleVideo",
        "8.8 KB",
        "1.0 MB",
        "1.0 MB",
        "video.example",
    ]


def test_narrow_terminal_hides_columns_in_order(view):
    widths = {w: tui._columns(w, view.timeline) for w in (130, 105, tui.MIN_WIDTH)}
    assert all(widths[130])
    middle = widths[105]
    assert middle[tui._TOTAL] == 0 and middle[tui._UP] and middle[tui._DOWN]
    narrow = widths[tui.MIN_WIDTH]
    assert narrow[tui._UP] == narrow[tui._DOWN] == narrow[tui._DOMAIN] == narrow[tui._L4] == 0
    assert narrow[tui._TOTAL]
    header = screen(view, width=tui.MIN_WIDTH, height=tui.MIN_HEIGHT)[4]
    assert "TOTAL" in header and "APPLICATION" in header
    assert "UP" not in header and "DOMAIN" not in header


def test_every_line_fits_with_long_addresses_and_a_multi_year_gap():
    from flowreel.flows import Flow

    start, years = 1436720952.561, 4 * 365 * 86400.0

    def flow(number, first, last, server):
        return Flow(
            flow_id=str(number),
            transport="TCP",
            first_seen=start + first,
            last_seen=start + last,
            client_ip="192.168.100.200",
            client_port=50000 + number,
            server_ip=server,
            server_port=443,
            app="TLS.ExampleVideo",
            server_name="a-rather-long-name.cdn.example",
            c2s_bytes=6400,
            s2c_bytes=101000,
        )

    view = ReplayView(
        [
            flow(1, 0, 2, "255.255.255.255"),
            flow(2, 1, 12, "203.0.113.130"),
            flow(3, 3 + years, 20 + years, "198.51.100.200"),
        ]
    )
    for moment in (0.0, 2.5, view.timeline.duration):
        view.jump_start()
        view.step(moment)
        view.tick(0)
        for width in range(tui.MIN_WIDTH, 131, 5):
            lines = screen(view, width=width, height=24)
            assert max(len(line) for line in lines) <= width - 1, (moment, width)
    view.jump_start()
    view.step(2.5)
    assert "» skipped" in screen(view, width=80, height=24)[2]
