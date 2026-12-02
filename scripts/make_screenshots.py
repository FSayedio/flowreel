"""Render the README's animated screenshots from flowreel's own screen output.

    python scripts/make_screenshots.py instagram.pcap docs/screenshots

The capture (or an ndpiReader flow CSV) is played through the real replay and
feed code, and each frame is written into an animated SVG: replay.svg and
feed.svg. Use a public capture, such as nDPI's tests/cfgs/default/pcap/
instagram.pcap, never one of your own traffic.

How the SVGs are built:

- Each frame is a group shown for its slice of the loop by a CSS animation, so
  the file plays inside an ordinary <img> on GitHub and PyPI.
- Lines that are the same in every frame are stored once, outside the frames.
- Every run of characters is stretched to its exact grid width, so columns
  line up whichever monospace font the viewer has.
- With "reduce motion" switched on, viewers see a single still frame.
"""

from __future__ import annotations

import argparse
import html
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from flowreel import feed, tui
from flowreel.flows import Flow, load_flows
from flowreel.ndpi import classify_capture
from flowreel.timeline import Timeline
from flowreel.view import ReplayView

Segment = tuple[str, str]
Line = list[Segment]

COLOURS = {
    "plain": ("#d3d1c7", False),
    "head": ("#ffffff", True),
    "dim": ("#7a7974", False),
    "rule": ("#5f5e5a", False),
    "accent": ("#85b7eb", True),
    "app": ("#5dcaa5", False),
    "bytes": ("#fac775", False),
    "note": ("#f0997b", False),
    "selected": ("#e6f1fb", True),
    "prompt": ("#97c459", True),
}
SELECTED_BACKGROUND = "#185fa5"
_ROLE_CLASS = {role: f"c{number}" for number, role in enumerate(COLOURS)}
CHAR_WIDTH, LINE_HEIGHT, FONT_SIZE, PAD, TOP = 7.8, 18.0, 13, 18, 40
FONT = "SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"


@dataclass
class Frame:
    lines: list[Line]
    seconds: float


def load(source: Path) -> list[Flow]:
    if source.suffix.lower() == ".csv":
        return load_flows(source)
    with tempfile.TemporaryDirectory(prefix="flowreel-shots-") as directory:
        return load_flows(classify_capture(source, Path(directory) / "flows.csv"))


# --- SVG ---------------------------------------------------------------------------


def _line_svg(line: Line, row: int) -> str:
    """One screen line as SVG: exact-width runs of non-space text, and highlights."""
    y = TOP + PAD + row * LINE_HEIGHT
    parts: list[str] = []
    column = 0
    for text, role in line:
        if not text:
            continue
        if role == "selected":
            parts.append(
                f'<rect x="{PAD + column * CHAR_WIDTH:.1f}" y="{y - 13:.1f}" '
                f'width="{len(text) * CHAR_WIDTH:.1f}" height="{LINE_HEIGHT:.1f}" '
                f'fill="{SELECTED_BACKGROUND}"/>'
            )
        css = _ROLE_CLASS.get(role, _ROLE_CLASS["plain"])
        for match in re.finditer(r"\S+", text):
            run = match.group()
            x = PAD + (column + match.start()) * CHAR_WIDTH
            parts.append(
                f'<text class="{css}" x="{x:.1f}" y="{y:.0f}" '
                f'textLength="{len(run) * CHAR_WIDTH:.1f}">{html.escape(run)}</text>'
            )
        column += len(text)
    return "".join(parts)


def animated_svg(frames: list[Frame], columns: int, title: str, poster: int = 0) -> str:
    """An SVG that loops through ``frames``; ``poster`` is the still for reduced motion.

    Each row's distinct lines are stored once, with the windows of the loop in
    which they show, so a line that stays put for many frames costs one copy.
    """
    rows = max(len(frame.lines) for frame in frames)
    width = PAD * 2 + columns * CHAR_WIDTH
    height = TOP + PAD + rows * LINE_HEIGHT
    total = sum(frame.seconds for frame in frames)
    starts = [sum(frame.seconds for frame in frames[:n]) for n in range(len(frames))]
    padded = [frame.lines + [[]] * (rows - len(frame.lines)) for frame in frames]

    style = [
        f"text{{font-family:{FONT};font-size:{FONT_SIZE}px;white-space:pre}}",
        *(
            f".{_ROLE_CLASS[role]}{{fill:{colour}{';font-weight:bold' if bold else ''}}}"
            for role, (colour, bold) in COLOURS.items()
        ),
        ".v{opacity:0;animation-iteration-count:infinite;animation-timing-function:step-end;"
        f"animation-duration:{total:.2f}s}}",
        ".s{opacity:1}",
        "@media (prefers-reduced-motion:reduce){.v{animation:none}}",
    ]
    animations: dict[tuple[tuple[int, int], ...], str] = {}
    static: list[str] = []
    variants: list[str] = []
    for row in range(rows):
        shown_in: dict[tuple[Segment, ...], list[int]] = {}
        for number, lines in enumerate(padded):
            shown_in.setdefault(tuple(lines[row]), []).append(number)
        for line, numbers in shown_in.items():
            if not line:
                continue
            body = _line_svg(list(line), row)
            if len(numbers) == len(frames):
                static.append(body)
                continue
            windows: list[tuple[int, int]] = []
            for number in numbers:
                if windows and windows[-1][1] == number:
                    windows[-1] = (windows[-1][0], number + 1)
                else:
                    windows.append((number, number + 1))
            key = tuple(windows)
            if key not in animations:
                name = f"k{len(animations)}"
                animations[key] = name
                steps = ["0%{opacity:0}"]
                for first, last in windows:
                    begin = starts[first] / total * 100
                    end = (starts[last] if last < len(frames) else total) / total * 100
                    steps.append(f"{begin:.2f}%{{opacity:1}}")
                    if end < 100:
                        steps.append(f"{end:.2f}%{{opacity:0}}")
                if windows[0][0] == 0:
                    steps[0] = "0%{opacity:1}"
                    steps.pop(1)
                style.append(
                    f"@keyframes {name}{{{''.join(steps)}}}.{name}{{animation-name:{name}}}"
                )
            still = " s" if poster in numbers else ""
            variants.append(f'<g class="v {animations[key]}{still}">{body}</g>')

    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" '
            f'viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="{html.escape(title)}">',
            f"<title>{html.escape(title)}</title>",
            f"<style>{''.join(style)}</style>",
            '<rect width="100%" height="100%" rx="10" fill="#1b1b1a"/>',
            '<circle cx="20" cy="20" r="6" fill="#ff5f57"/>'
            '<circle cx="40" cy="20" r="6" fill="#febc2e"/>'
            '<circle cx="60" cy="20" r="6" fill="#28c840"/>',
            f'<text x="{width / 2:.0f}" y="24" fill="#7a7974" text-anchor="middle" '
            'style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:12px">'
            f"{html.escape(title)}</text>",
            "".join(static),
            *variants,
            "</svg>",
        ]
    )


# --- the replay clip ---------------------------------------------------------------


def _busiest_offset(view: ReplayView, step: float, before: float) -> float:
    """The replay offset, on the frame grid, with the most active flows before ``before``."""
    timeline = view.timeline
    best, best_count = step, -1
    offset = step
    while offset < before:
        position = timeline.to_real(offset)
        count = sum(1 for flow in timeline.started_by(position) if flow.last_seen >= position)
        if count > best_count:
            best, best_count = offset, count
        offset += step
    return best


def replay_frames(
    flows: list[Flow], name: str, columns: int = 120, rows: int = 24
) -> tuple[list[Frame], int]:
    """Play, pause at the busiest moment, move the selection, type a filter, play on.

    Returns the frames and the index of the still frame for reduced motion.
    """
    view = ReplayView(flows)
    step = 0.4  # replay seconds per playing frame: x2 speed, 0.2 s per frame

    def shot(seconds: float, **options: object) -> Frame:
        return Frame(tui.compose(view, name, columns, rows, **options), seconds)

    first_gap = view.timeline.to_replay(view.timeline.gaps[0][0]) if view.timeline.gaps else 10.0
    pause_at = _busiest_offset(view, step, first_gap)

    frames = [shot(1.4)]
    view.speed = 2.0
    view.toggle_play()
    while view.offset < pause_at - 1e-6:
        view.tick(step / view.speed)
        frames.append(shot(0.2))
    view.toggle_play()
    frames.append(shot(1.0))
    # Walk the selection down to an active flow with a domain, one row at a time.
    rows_now = view.rows()
    target = next(
        (i for i, f in enumerate(rows_now) if i >= 2 and view.is_active(f) and f.server_name),
        min(3, len(rows_now) - 1),
    )
    for _ in range(target):
        view.move(1)
        frames.append(shot(0.3))
    still = len(frames) - 1
    typed = ""
    for character in "app:tls":
        typed += character
        lines = tui.compose(view, name, columns, rows)
        lines[2] = [(" / filter: ", "head"), (typed, "plain"), ("█", "accent")]
        frames.append(Frame(lines, 0.18))
    view.set_filter(typed)
    view.selected = 0
    frames.append(shot(1.2))
    # Play on with the filter, across the collapsed idle gaps.
    view.toggle_play()
    last_gap = view.timeline.to_replay(view.timeline.gaps[-1][1]) if view.timeline.gaps else 0.0
    while view.playing and view.offset < last_gap + 0.5 and len(frames) < 120:
        view.tick(step / view.speed)
        frames.append(shot(0.2))
    frames[-1].seconds = 2.5
    return frames, still


# --- the feed clip -----------------------------------------------------------------


class _Marked(feed.Style):
    """Marks styled text so it can be turned back into (text, role) segments."""

    def __init__(self) -> None:
        super().__init__(colour=True)

    def __call__(self, kind: str, text: str) -> str:
        return f"\x00{kind}\x01{text}\x02" if text else text


_FEED_ROLES = {
    "rule": "rule",
    "title": "accent",
    "head": "head",
    "app": "app",
    "bytes": "bytes",
    "ended": "dim",
    "note": "note",
}


def _segments(marked: str) -> Line:
    line: Line = []
    position = 0
    for match in re.finditer(r"\x00(\w+)\x01(.*?)\x02", marked):
        if match.start() > position:
            line.append((marked[position : match.start()], "plain"))
        line.append((match.group(2), _FEED_ROLES[match.group(1)]))
        position = match.end()
    if position < len(marked):
        line.append((marked[position:], "plain"))
    return line


def feed_frames(
    flows: list[Flow], name: str, every: float = 10, columns: int = 150, shown: int = 3
) -> list[Frame]:
    """The command, then one interval table after another, each appended below."""
    timeline = Timeline(flows)
    table = feed.FeedTable(timeline, width=columns, style=_Marked())
    command = f"flowreel feed {name} --every {every:g} --speed 10"
    output: list[Line] = [[("$ ", "prompt"), (command, "plain")], []]
    frames = [Frame(list(output) + [[("█", "plain")]], 1.0)]
    for number, interval in enumerate(feed.intervals(timeline, every)):
        if number == shown:
            break
        if number:
            output.append([])
        rendered = table.render(interval)
        kept = rendered[:9]
        if len(rendered) > 9:
            kept.append(f"\x00ended\x01   ⋮ {len(rendered) - 9} more flows\x02")
        output.extend(_segments(line) for line in kept)
        frames.append(Frame(list(output), 1.6))
    frames[-1].seconds = 4.0
    return frames


# --- command line ------------------------------------------------------------------


def write_all(source: Path, out: Path) -> Iterable[Path]:
    flows = load(source)
    out.mkdir(parents=True, exist_ok=True)
    replay, poster = replay_frames(flows, source.name)
    path = out / "replay.svg"
    path.write_text(animated_svg(replay, 120, f"flowreel replay {source.name}", poster=poster))
    yield path
    frames = feed_frames(flows, source.name)
    path = out / "feed.svg"
    path.write_text(
        animated_svg(frames, 150, f"flowreel feed {source.name}", poster=len(frames) - 1)
    )
    yield path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="a public capture or an ndpiReader flow CSV")
    parser.add_argument("out", type=Path, help="folder to write replay.svg and feed.svg into")
    arguments = parser.parse_args()
    for path in write_all(arguments.source, arguments.out):
        print(f"{path}  {path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
