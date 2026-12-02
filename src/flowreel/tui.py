"""The interactive terminal interface. All state lives in ReplayView.

The screen is built in two steps. ``compose`` turns the view into lines of
(text, role) segments without touching curses, so the whole layout can be
tested headless. ``_paint`` then maps each role to a curses attribute: a colour
where the terminal has colours, and bold, dim or reverse where it does not.
"""

from __future__ import annotations

import contextlib
import curses
import functools
import locale
import os
import time
from dataclasses import dataclass

from flowreel.filters import FilterError
from flowreel.flows import Flow
from flowreel.formatting import age, clock, endpoint, human_bytes
from flowreel.timeline import Timeline
from flowreel.view import ReplayView

Segment = tuple[str, str]
Line = list[Segment]

MIN_WIDTH = 80
MIN_HEIGHT = 16

_TICK_MILLISECONDS = 100
_TOP_LINES = 6  # title, progress, filter bar, blank, table header, header rule
_BOTTOM_LINES = 6  # detail rule, three detail lines, rule, key hints

HELP = [
    ("space", "play or pause the replay"),
    ("← →", "step one second back or forward"),
    ("[ ]", "jump to the previous or next flow start"),
    ("g G", "jump to the start or end of the capture"),
    ("+ -", "replay faster or slower"),
    ("↑ ↓", "select a flow (also j and k)"),
    ("/", "filter flows, for example: app:tls ip:192.0.2.10 !app:dns"),
    ("c", "clear the filter"),
    ("s", "change sort order: newest first, bytes, application"),
    ("a", "show all flows, or only those started so far"),
    ("?", "show or hide this help"),
    ("q", "quit"),
]

_KEYS = [
    ("space", "play"),
    ("←→", "step"),
    ("[ ]", "flow"),
    ("/", "filter"),
    ("s", "sort"),
    ("a", "all"),
    ("?", "help"),
    ("q", "quit"),
]

_SORT_NAMES = {"time": "newest", "bytes": "bytes", "app": "application"}


@dataclass(frozen=True)
class Glyphs:
    """Symbols used on screen, with a plain-ASCII set for terminals without UTF-8."""

    play: str
    pause: str
    stop: str
    active: str
    ended: str
    pending: str
    pointer: str
    bar_done: str
    bar_todo: str
    gap: str
    divider: str
    cross: str
    rule: str
    skip: str
    dot: str
    times: str
    arrows: str


UNICODE = Glyphs(
    "▶", "‖", "■", "●", "○", "·", "▸", "━", "─", "┊", "│", "┼", "─", "»", "·", "×", "←→"
)
ASCII = Glyphs(
    ">", "=", "#", "*", "o", ".", ">", "=", "-", ":", "|", "+", "-", ">>", "-", "x", "<>"
)


def glyphs_for_terminal() -> Glyphs:
    encoding = locale.getpreferredencoding(False).lower().replace("-", "")
    return UNICODE if encoding == "utf8" and os.environ.get("TERM") != "dumb" else ASCII


# --- table layout ---------------------------------------------------------------

_RIGHT = ">"
_LEFT = "<"
_TITLES = [
    "AGE",
    "CLIENT IP",
    "PORT",
    "SERVER IP",
    "PORT",
    "L4",
    "APPLICATION",
    "UP",
    "DOWN",
    "TOTAL",
    "DOMAIN",
]
_ALIGN = [_RIGHT, _LEFT, _RIGHT, _LEFT, _RIGHT, _LEFT, _LEFT, _RIGHT, _RIGHT, _RIGHT, _LEFT]
# Column index ranges of the field groups: age | client | server | protocol | bytes | domain.
_GROUPS = [(0, 1), (1, 3), (3, 5), (5, 7), (7, 10), (10, 11)]
_PREFIX = 5  # space, pointer, space, state marker, space
_APP = 6
_TOTAL = 9
_DOMAIN = 10
_L4 = 5
_UP = 7
_DOWN = 8
# Columns hidden at each step as the terminal gets narrower.
_NARROW_LAYOUTS: list[tuple[int, ...]] = [
    (),
    (_TOTAL,),
    (_TOTAL, _DOMAIN),
    (_TOTAL, _DOMAIN, _L4),
    (_DOMAIN, _L4, _UP, _DOWN),
]


def _columns(width: int, timeline: Timeline) -> list[int]:
    """Column widths for this capture that fit ``width``. A width of 0 hides the column.

    On a narrow terminal the layouts in ``_NARROW_LAYOUTS`` are tried in turn:
    TOTAL is hidden first, then DOMAIN, then L4, then UP and DOWN give way to
    TOTAL alone. The detail panel still shows everything. Only then is
    APPLICATION shortened, to no less than 6 characters.
    """
    limit = width - 1
    full = list(_natural_widths(timeline))
    for hidden in _NARROW_LAYOUTS:
        widths = [0 if index in hidden else size for index, size in enumerate(full)]
        if _table_width(widths) <= limit:
            break
    over = _table_width(widths) - limit
    if over > 0:
        widths[_APP] -= max(0, min(over, widths[_APP] - 6))
    if widths[_DOMAIN]:
        widths[_DOMAIN] = 0
        widths[_DOMAIN] = max(9, limit - _table_width(widths) - 3)
    return widths


@functools.lru_cache(maxsize=8)
def _natural_widths(timeline: Timeline) -> tuple[int, ...]:
    """Each column's width for this capture's data, before fitting the terminal.

    Measuring every flow is slow on large captures (about a tenth of a second
    at 100,000 flows), and the result only depends on the capture, so it is
    worked out once per timeline rather than on every frame.
    """
    flows = timeline.flows

    def widest(values: list[str], index: int, cap: int) -> int:
        return min(cap, max([len(_TITLES[index]), *map(len, values)]))

    bytes_width = min(9, max(len("TOTAL"), _bytes_width(flows)))
    return (
        widest([age(timeline.real_duration)], 0, 12),
        widest([f.client_ip for f in flows], 1, 39),
        5,
        widest([f.server_ip for f in flows], 3, 39),
        5,
        widest([f.transport for f in flows], 5, 6),
        widest([f.app for f in flows], _APP, 24),
        bytes_width,
        bytes_width,
        bytes_width,
        9,
    )


def _bytes_width(flows: list[Flow]) -> int:
    """Length of the longest formatted byte count, without formatting every count.

    Within one unit (B, KB, MB, GB) a larger number never formats shorter, so
    only the largest count in each unit needs formatting.
    """
    largest: dict[int, int] = {}
    for flow in flows:
        for count in (flow.c2s_bytes, flow.s2c_bytes, flow.total_bytes):
            unit = min(3, max(0, count.bit_length() - 1) // 10)
            if count > largest.get(unit, -1):
                largest[unit] = count
    return max((len(human_bytes(count)) for count in largest.values()), default=0)


def _visible_groups(widths: list[int]) -> list[list[int]]:
    groups = []
    for start, end in _GROUPS:
        shown = [index for index in range(start, end) if widths[index]]
        if shown:
            groups.append(shown)
    return groups


def _table_width(widths: list[int]) -> int:
    groups = _visible_groups(widths)
    inside = sum(sum(widths[i] for i in group) + len(group) - 1 for group in groups)
    return _PREFIX + inside + 3 * (len(groups) - 1)


def _cell(text: str, width: int, align: str) -> str:
    if len(text) > width:
        return text[: max(0, width - 1)] + "…" if width > 1 else text[:width]
    return text.rjust(width) if align == _RIGHT else text.ljust(width)


def _grouped(cells: list[str], widths: list[int], roles: list[str], glyphs: Glyphs) -> Line:
    """One table row as segments, with a divider between field groups."""
    line: Line = []
    for number, group in enumerate(_visible_groups(widths)):
        if number:
            line.append((f" {glyphs.divider} ", "rule"))
        for position, index in enumerate(group):
            if position:
                line.append((" ", "plain"))
            line.append((_cell(cells[index], widths[index], _ALIGN[index]), roles[index]))
    return line


def _row_cells(flow: Flow, view: ReplayView) -> list[str]:
    return [
        age(view.position - flow.first_seen) if view.has_started(flow) else "",
        flow.client_ip,
        str(flow.client_port) if flow.client_port else "",
        flow.server_ip,
        str(flow.server_port) if flow.server_port else "",
        flow.transport,
        flow.app,
        human_bytes(flow.c2s_bytes),
        human_bytes(flow.s2c_bytes),
        human_bytes(flow.total_bytes),
        flow.server_name,
    ]


_LIVE_ROLES = (
    ["plain", "plain", "plain", "plain", "plain", "plain", "app"] + ["bytes"] * 3 + ["plain"]
)


# --- screen sections --------------------------------------------------------------


def _text(line: Line) -> str:
    return "".join(text for text, _ in line)


def _spread(left: Line, right: Line, width: int) -> Line:
    gap = max(1, width - 1 - len(_text(left)) - len(_text(right)))
    return [*left, (" " * gap, "plain"), *right]


def _title_line(view: ReplayView, title: str, width: int, g: Glyphs) -> Line:
    if view.at_end and not view.playing:
        state: Segment = (f"{g.stop} END", "dim")
    elif view.playing:
        state = (f"{g.play} PLAYING", "accent")
    else:
        state = (f"{g.pause} PAUSED", "head")
    left: Line = [(" ", "plain"), ("flowreel", "head"), (f" {g.dot} ", "rule"), (title, "plain")]
    right: Line = [
        state,
        ("  ", "plain"),
        (clock(view.offset), "head"),
        (" / ", "rule"),
        (clock(view.timeline.duration), "plain"),
        (f"  {g.dot}  ", "rule"),
        (f"{g.times}{view.speed:g}", "plain"),
    ]
    return _spread(left, right, width)


def _progress_line(view: ReplayView, width: int, g: Glyphs) -> Line:
    timeline = view.timeline
    size = max(10, width - 3)
    fraction = view.offset / timeline.duration if timeline.duration else 1.0
    done = int(round(max(0.0, min(1.0, fraction)) * size))
    cells = [(g.bar_done, "accent") if i < done else (g.bar_todo, "rule") for i in range(size)]
    if timeline.duration:
        for gap_start, _ in timeline.gaps:
            at = int(timeline.to_replay(gap_start) / timeline.duration * size)
            cells[min(size - 1, max(0, at))] = (g.gap, "note")
    line: Line = [(" ", "plain")]
    for char, role in cells:
        if line and line[-1][1] == role:
            line[-1] = (line[-1][0] + char, role)
        else:
            line.append((char, role))
    return line


def _filter_line(view: ReplayView, shown: int, width: int, g: Glyphs, message: str) -> Line:
    line: Line = [
        (" / ", "head"),
        ("filter: ", "dim"),
        (view.filter_text, "accent") if view.filter_text else ("(none)", "dim"),
        ("    sort ", "dim"),
        (_SORT_NAMES.get(view.sort, view.sort), "plain"),
        ("    ", "plain"),
        (str(shown), "head"),
        (f" of {len(view.timeline.flows)} flows", "dim"),
    ]
    if view.show_all:
        line.append(("    all flows", "accent"))
    if message:
        line.append((f"    {message.strip()}", "note"))
    elif view.skip_note:
        # Use the long note if it fits, then a shorter one, else leave it out.
        short = view.skip_note.removesuffix(" of idle time")
        for note in (f"    {g.skip} {view.skip_note}", f"  {g.skip} {short}"):
            if len(_text(line)) + len(note) <= width - 1:
                line.append((note, "note"))
                break
    return line


def _header_lines(widths: list[int], g: Glyphs) -> list[Line]:
    titles = list(_TITLES)
    if widths[_APP] < len(titles[_APP]):
        titles[_APP] = "APP"
    header: Line = [(" " * _PREFIX, "plain")]
    header += _grouped(titles, widths, ["head"] * len(titles), g)
    parts = []
    for group in _visible_groups(widths):
        parts.append(g.rule * (sum(widths[i] for i in group) + len(group) - 1))
    rule = " " * _PREFIX + f"{g.rule}{g.cross}{g.rule}".join(parts)
    return [header, [(rule, "rule")]]


def _table_lines(view: ReplayView, widths: list[int], height: int, g: Glyphs) -> list[Line]:
    rows = view.rows()
    if not rows:
        if view.filter_text:
            hint = f"No flows match {view.filter_text}. Press c to clear the filter."
        else:
            hint = "No flows yet. Press space to play."
        return [[], [(f"    {hint}", "dim")]]

    view.selected = max(0, min(view.selected, len(rows) - 1))
    first = max(0, min(view.selected - height + 1, len(rows) - height))
    first = min(first, view.selected)
    lines: list[Line] = []
    for index, flow in enumerate(rows[first : first + height], start=first):
        cells = _row_cells(flow, view)
        if not view.has_started(flow):
            marker, live = g.pending, False
        elif view.is_active(flow):
            marker, live = g.active, True
        else:
            marker, live = g.ended, False
        if index == view.selected:
            text = f" {g.pointer} {marker} " + _text(_grouped(cells, widths, _LIVE_ROLES, g))
            lines.append([(text, "selected")])
        elif live:
            lines.append([("   ", "plain"), (marker, "accent"), (" ", "plain")])
            lines[-1] += _grouped(cells, widths, _LIVE_ROLES, g)
        else:
            text = f"   {marker} " + _text(_grouped(cells, widths, _LIVE_ROLES, g))
            lines.append([(text, "dim")])
    return lines


def _detail_lines(flow: Flow | None, width: int, g: Glyphs) -> list[Line]:
    """A rule naming the flow's application, then three lines of labelled values."""
    if flow is None:
        return [[(f" {g.rule * 2} no flow selected ", "dim"), (g.rule * (width - 22), "rule")]]
    title = f" {g.rule * 2} "
    rule: Line = [(title, "rule"), (flow.app, "app"), (" ", "plain")]
    rule.append((g.rule * max(0, width - 2 - len(title) - len(flow.app)), "rule"))

    columns = (0, 38, 74) if width >= 110 else (0, 34, 66)

    def pairs(*items: tuple[str, str, str] | None) -> Line:
        line: Line = [("   ", "plain")]
        for column, item in zip(columns, items, strict=False):
            if item is None:
                continue
            label, value, role = item
            used = len(_text(line))
            pad = max(2, column + 3 - used) if used > 3 else 0
            if used + pad + 8 + len(value) > width - 1 and used > 3:
                continue
            if pad:
                line.append((" " * pad, "plain"))
            line += [(f"{label:<6}  ", "dim"), (value, role)]
        return line

    extras = [
        f"{key.split('_')[0]} {flow.extra[key]}"
        for key in ("tls_version", "quic_version", "negotiated_alpn")
        if flow.extra.get(key)
    ]
    first = pairs(
        ("client", endpoint(flow.client_ip, flow.client_port), "plain"),
        ("server", f"{endpoint(flow.server_ip, flow.server_port)}  {flow.transport}", "plain"),
        ("lasted", f"{flow.duration:.1f} s", "plain"),
    )
    second = pairs(
        ("domain", flow.server_name or "-", "plain" if flow.server_name else "dim"),
        ("category", flow.category, "plain") if flow.category else None,
        ("risk", flow.risk, "note") if flow.has_risk else None,
    )
    if extras and not flow.category:
        second = pairs(
            ("domain", flow.server_name or "-", "plain" if flow.server_name else "dim"),
            (extras[0].split(" ", 1)[0], extras[0].split(" ", 1)[1], "plain"),
            ("risk", flow.risk, "note") if flow.has_risk else None,
        )
    third = pairs(
        ("up", f"{human_bytes(flow.c2s_bytes)} {g.dot} {flow.c2s_packets} pkts", "plain"),
        ("down", f"{human_bytes(flow.s2c_bytes)} {g.dot} {flow.s2c_packets} pkts", "plain"),
        ("note", "client/server swapped", "dim") if flow.swapped else None,
    )
    return [rule, first, second, third]


def _keys_line(width: int, g: Glyphs) -> Line:
    line: Line = [
        (" ", "plain"),
        (g.active, "accent"),
        (" active  ", "dim"),
        (f"{g.ended} ended", "dim"),
        (f"  {g.divider}  ", "rule"),
    ]
    for key, label in _KEYS:
        shown = g.arrows if key == "←→" else key
        if len(_text(line)) + len(shown) + 1 + len(label) > width - 1:
            break
        line += [(shown, "head"), (f" {label}  ", "dim")]
    return line


def _too_small(width: int, height: int) -> list[Line]:
    lines: list[Line] = [[] for _ in range(height)]
    text = [
        ("Terminal too small", "head"),
        (f"flowreel needs at least {MIN_WIDTH} x {MIN_HEIGHT}, this is {width} x {height}.", "dim"),
        ("Make the window larger, or press q to quit.", "dim"),
    ]
    top = max(0, height // 2 - 1)
    for offset, (message, role) in enumerate(text):
        if top + offset < height:
            pad = max(0, (width - len(message)) // 2)
            lines[top + offset] = [(" " * pad + message, role)]
    return lines


def compose(
    view: ReplayView,
    title: str,
    width: int,
    height: int,
    *,
    message: str = "",
    help_on: bool = False,
    glyphs: Glyphs = UNICODE,
) -> list[Line]:
    """The whole screen as ``height`` lines of (text, role) segments."""
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        return _too_small(width, height)
    g = glyphs
    widths = _columns(width, view.timeline)
    table_height = height - _TOP_LINES - _BOTTOM_LINES
    rows = view.rows()

    lines: list[Line] = [
        _title_line(view, title, width, g),
        _progress_line(view, width, g),
        _filter_line(view, len(rows), width, g, message),
        [],
        *_header_lines(widths, g),
    ]
    if help_on:
        body: list[Line] = [[]]
        for key, label in HELP:
            shown = key.replace("←", g.arrows[0]).replace("→", g.arrows[-1])
            shown = shown.replace("↑", "up").replace("↓", "down") if g is ASCII else shown
            body.append([("      ", "plain"), (f"{shown:<8}", "head"), (label, "plain")])
        body.append([])
        body.append([("      press ? to go back", "dim")])
    else:
        body = _table_lines(view, widths, table_height, g)
    body = (body + [[]] * table_height)[:table_height]
    lines += body
    lines += _detail_lines(view.selected_flow(), width, g)
    lines.append([(" " + g.rule * (width - 3), "rule")])
    lines.append(_keys_line(width, g))
    return lines[:height]


def screen_text(lines: list[Line]) -> list[str]:
    """The composed screen as plain text, for tests and previews."""
    return [_text(line).rstrip() for line in lines]


# --- drawing with curses ------------------------------------------------------------


def _palette(colour: bool) -> dict[str, int]:
    """Curses attributes for each role: colours when available, else weight and reverse."""
    mono = {
        "plain": curses.A_NORMAL,
        "head": curses.A_BOLD,
        "dim": curses.A_DIM,
        "rule": curses.A_DIM,
        "accent": curses.A_BOLD,
        "app": curses.A_NORMAL,
        "bytes": curses.A_NORMAL,
        "note": curses.A_BOLD,
        "selected": curses.A_REVERSE,
    }
    if not colour:
        return mono
    pairs = {
        "accent": (1, curses.COLOR_BLUE, -1),
        "app": (2, curses.COLOR_GREEN, -1),
        "bytes": (3, curses.COLOR_YELLOW, -1),
        "note": (4, curses.COLOR_RED, -1),
        "selected": (5, curses.COLOR_WHITE, curses.COLOR_BLUE),
    }
    palette = dict(mono)
    for role, (number, foreground, background) in pairs.items():
        curses.init_pair(number, foreground, background)
        palette[role] = curses.color_pair(number)
    palette["accent"] |= curses.A_BOLD
    palette["selected"] |= curses.A_BOLD
    return palette


def _put(screen: curses.window, row: int, column: int, text: str, attribute: int = 0) -> None:
    """Write text, cut to the screen width, ignoring writes that fall off the screen."""
    height, width = screen.getmaxyx()
    if row < 0 or row >= height or column >= width - 1:
        return
    with contextlib.suppress(curses.error):
        screen.addnstr(row, column, text, max(0, width - column - 1), attribute)


def _paint(screen: curses.window, lines: list[Line], palette: dict[str, int]) -> None:
    screen.erase()
    for row, line in enumerate(lines):
        column = 0
        for text, role in line:
            _put(screen, row, column, text, palette.get(role, 0))
            column += len(text)
    screen.refresh()


def _read_line(screen: curses.window, row: int, prompt: str, initial: str) -> str | None:
    """Read one line of text on ``row``. Returns None if cancelled with Escape."""
    text = initial
    screen.timeout(-1)
    with contextlib.suppress(curses.error):
        curses.curs_set(1)
    try:
        while True:
            _, width = screen.getmaxyx()
            screen.move(row, 0)
            screen.clrtoeol()
            _put(screen, row, 0, prompt, curses.A_BOLD)
            _put(screen, row, len(prompt), text)
            screen.move(row, min(width - 2, len(prompt) + len(text)))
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
    colour = False
    with contextlib.suppress(curses.error):
        curses.curs_set(0)
    if curses.has_colors() and not os.environ.get("NO_COLOR"):
        with contextlib.suppress(curses.error):
            curses.start_color()
            curses.use_default_colors()
            colour = True
    palette = _palette(colour)
    glyphs = glyphs_for_terminal()
    screen.keypad(True)
    screen.timeout(_TICK_MILLISECONDS)

    message = ""
    help_on = False
    last = time.monotonic()
    while True:
        now = time.monotonic()
        view.tick(now - last)
        last = now
        height, width = screen.getmaxyx()
        lines = compose(view, title, width, height, message=message, help_on=help_on, glyphs=glyphs)
        _paint(screen, lines, palette)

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
            entered = _read_line(screen, 2, " / filter: ", view.filter_text)
            last = time.monotonic()
            if entered is not None:
                try:
                    view.set_filter(entered)
                except FilterError as error:
                    message = str(error)


def run(flows: list[Flow], title: str, initial_filter: str = "") -> None:
    """Open the interactive replay for ``flows``."""
    locale.setlocale(locale.LC_ALL, "")
    view = ReplayView(flows)
    if initial_filter:
        view.set_filter(initial_filter)
    _natural_widths(view.timeline)  # measure the capture before the screen opens
    curses.wrapper(_loop, view, title)
