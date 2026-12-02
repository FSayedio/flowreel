"""The interactive terminal interface. All state lives in ReplayView."""

from __future__ import annotations

import contextlib
import curses
import time

from flowreel.filters import FilterError
from flowreel.flows import Flow
from flowreel.formatting import clock, endpoint, fit, human_bytes
from flowreel.view import ReplayView

HELP = [
    "space      play or pause the replay",
    "left/right step one second back or forward",
    "[ and ]    jump to the previous or next flow start",
    "g and G    jump to the start or end of the capture",
    "+ and -    replay faster or slower",
    "up/down    select a flow (also j and k)",
    "/          filter flows, for example: app:tls ip:192.0.2.10 !app:dns",
    "c          clear the filter",
    "s          change sort order: time, bytes, application",
    "a          show all flows, or only those started so far",
    "?          show or hide this help",
    "q          quit",
]

_TICK_MILLISECONDS = 100
_DETAIL_LINES = 5


def _put(screen: curses.window, row: int, column: int, text: str, attribute: int = 0) -> None:
    """Write text, cut to the screen width, ignoring writes that fall off the screen."""
    height, width = screen.getmaxyx()
    if row < 0 or row >= height or column >= width:
        return
    with contextlib.suppress(curses.error):
        screen.addnstr(row, column, text, max(0, width - column - 1), attribute)


def _progress_bar(fraction: float, width: int) -> str:
    width = max(4, width)
    filled = int(round(max(0.0, min(1.0, fraction)) * width))
    return "[" + "=" * filled + "-" * (width - filled) + "]"


def _columns(width: int, start_width: int = 9) -> list[tuple[str, int]]:
    """Column titles and widths that fit the terminal."""
    fixed = [("START", start_width), ("L4", 5), ("BYTES", 9)]
    remaining = max(40, width - sum(size for _, size in fixed) - 7)
    address = max(17, min(26, remaining * 3 // 10))
    app = max(10, min(24, remaining // 4))
    name = max(4, remaining - 2 * address - app)
    return [
        ("START", start_width),
        ("CLIENT", address),
        ("SERVER", address),
        ("L4", 5),
        ("APPLICATION", app),
        ("BYTES", 9),
        ("NAME", name),
    ]


def _row_cells(flow: Flow, view: ReplayView) -> list[str]:
    return [
        clock(flow.first_seen - view.timeline.start),
        endpoint(flow.client_ip, flow.client_port),
        endpoint(flow.server_ip, flow.server_port),
        flow.transport,
        flow.app,
        human_bytes(flow.total_bytes),
        flow.server_name,
    ]


def _detail_lines(flow: Flow | None) -> list[str]:
    if flow is None:
        return ["No flow selected."]
    lines = [
        f"{flow.app}"
        + (f"   category: {flow.category}" if flow.category else "")
        + (f"   risk: {flow.risk}" if flow.has_risk else ""),
        f"{endpoint(flow.client_ip, flow.client_port)} -> "
        f"{endpoint(flow.server_ip, flow.server_port)}   {flow.transport}"
        f"   lasted {flow.duration:.1f} s",
        f"sent {human_bytes(flow.c2s_bytes)} in {flow.c2s_packets} packets, "
        f"received {human_bytes(flow.s2c_bytes)} in {flow.s2c_packets} packets",
    ]
    if flow.server_name:
        lines.append(f"name: {flow.server_name}")
    if flow.extra:
        shown = ("tls_version", "quic_version", "ja3c", "ja3s", "ja4c", "negotiated_alpn")
        extras = [f"{key}={flow.extra[key]}" for key in shown if key in flow.extra]
        if extras:
            lines.append("  ".join(extras))
    return lines


def _draw(screen: curses.window, view: ReplayView, title: str, message: str, help_on: bool) -> None:
    screen.erase()
    height, width = screen.getmaxyx()
    rows = view.rows()
    timeline = view.timeline

    _put(screen, 0, 0, fit(f" flowreel  {title}", width - 1), curses.A_REVERSE)

    fraction = view.offset / timeline.duration if timeline.duration else 1.0
    state = "PLAY " if view.playing else "PAUSE"
    status = (
        f" {state} {_progress_bar(fraction, min(40, width // 3))} "
        f"{clock(view.offset)} / {clock(timeline.duration)}   x{view.speed:g}   "
        f"{len(rows)} of {len(timeline.flows)} flows   sort: {view.sort}"
        + ("   all flows" if view.show_all else "")
        + (f"   filter: {view.filter_text}" if view.filter_text else "")
    )
    _put(screen, 1, 0, status)

    # START shows real offsets, which can run to tens of thousands of hours.
    start_width = max(9, len(clock(timeline.real_duration)) + 1)
    columns = _columns(width, start_width)
    header = " ".join(fit(name, size) for name, size in columns)
    _put(screen, 2, 0, header, curses.A_UNDERLINE)

    if help_on:
        for index, line in enumerate(HELP):
            _put(screen, 4 + index, 2, line)
        _put(screen, height - 1, 0, " press ? to return", curses.A_DIM)
        screen.refresh()
        return

    table_top = 3
    table_height = max(1, height - table_top - _DETAIL_LINES - 2)
    view.selected = max(0, min(view.selected, len(rows) - 1)) if rows else 0
    first = max(0, min(view.selected - table_height + 1, len(rows) - table_height))
    first = max(first, 0)
    if view.selected < first:
        first = view.selected

    for offset, flow in enumerate(rows[first : first + table_height]):
        cells = _row_cells(flow, view)
        text = " ".join(fit(cell, size) for cell, (_, size) in zip(cells, columns, strict=True))
        if first + offset == view.selected:
            attribute = curses.A_REVERSE
        elif view.is_active(flow):
            attribute = curses.A_BOLD
        else:
            attribute = curses.A_DIM
        _put(screen, table_top + offset, 0, text, attribute)

    if not rows:
        hint = "No flows match the filter." if view.filter_text else "No flows yet. Press space."
        _put(screen, table_top + 1, 2, hint, curses.A_DIM)

    detail_top = height - _DETAIL_LINES - 2
    _put(screen, detail_top, 0, "-" * (width - 1), curses.A_DIM)
    for index, line in enumerate(_detail_lines(view.selected_flow())[:_DETAIL_LINES]):
        _put(screen, detail_top + 1 + index, 1, line)

    note = f" {view.skip_note}" if view.skip_note else ""
    footer = message or note or " space play/pause   / filter   s sort   a all   ? help   q quit"
    _put(screen, height - 1, 0, fit(footer, width - 1), curses.A_DIM)
    screen.refresh()


def _read_line(screen: curses.window, prompt: str, initial: str) -> str | None:
    """Read one line at the bottom of the screen. Returns None if cancelled."""
    text = initial
    screen.timeout(-1)
    with contextlib.suppress(curses.error):
        curses.curs_set(1)
    try:
        while True:
            height, width = screen.getmaxyx()
            _put(screen, height - 1, 0, fit(prompt + text, width - 1))
            screen.move(height - 1, min(width - 2, len(prompt) + len(text)))
            screen.refresh()
            key = screen.get_wch()
            if key in ("\n", "\r") or key == curses.KEY_ENTER:
                return text
            if key == "\x1b":
                return None
            if key in ("\x7f", "\b") or key == curses.KEY_BACKSPACE:
                text = text[:-1]
            elif isinstance(key, str) and key.isprintable():
                text += key
    finally:
        with contextlib.suppress(curses.error):
            curses.curs_set(0)
        screen.timeout(_TICK_MILLISECONDS)


def _loop(screen: curses.window, view: ReplayView, title: str) -> None:
    with contextlib.suppress(curses.error):
        curses.curs_set(0)
        curses.use_default_colors()
    screen.keypad(True)
    screen.timeout(_TICK_MILLISECONDS)

    message = ""
    help_on = False
    last = time.monotonic()
    while True:
        now = time.monotonic()
        view.tick(now - last)
        last = now
        _draw(screen, view, title, message, help_on)

        key = screen.getch()
        if key == -1:
            continue
        message = ""
        if key in (ord("q"), ord("Q")):
            return
        if key == ord("?"):
            help_on = not help_on
        elif key == ord(" "):
            view.toggle_play()
        elif key == curses.KEY_RIGHT:
            view.step(1.0)
        elif key == curses.KEY_LEFT:
            view.step(-1.0)
        elif key == ord("]"):
            view.jump_next_flow()
        elif key == ord("["):
            view.jump_previous_flow()
        elif key == ord("g"):
            view.jump_start()
        elif key == ord("G"):
            view.jump_end()
        elif key in (ord("+"), ord("=")):
            view.faster()
        elif key in (ord("-"), ord("_")):
            view.slower()
        elif key in (curses.KEY_DOWN, ord("j")):
            view.move(1)
        elif key in (curses.KEY_UP, ord("k")):
            view.move(-1)
        elif key == curses.KEY_NPAGE:
            view.move(10)
        elif key == curses.KEY_PPAGE:
            view.move(-10)
        elif key == ord("s"):
            view.cycle_sort()
        elif key == ord("a"):
            view.toggle_show_all()
        elif key == ord("c"):
            view.set_filter("")
        elif key == ord("/"):
            entered = _read_line(screen, " filter: ", view.filter_text)
            last = time.monotonic()
            if entered is not None:
                try:
                    view.set_filter(entered)
                except FilterError as error:
                    message = f" {error}"


def run(flows: list[Flow], title: str, initial_filter: str = "") -> None:
    """Open the interactive replay for ``flows``."""
    view = ReplayView(flows)
    if initial_filter:
        view.set_filter(initial_filter)
    curses.wrapper(_loop, view, title)
