"""A feed of flows, printed one interval at a time like a live DPI engine.

Every ``every`` seconds of replay time (idle stretches collapsed, as in the
replay) the feed prints the flows that were active during that interval, as a
table with dividers between field groups. Each interval is printed below the
previous one, so earlier intervals stay in the terminal's scrollback.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TextIO

from flowreel.filters import Predicate
from flowreel.flows import Flow
from flowreel.formatting import age, human_bytes, span
from flowreel.timeline import Timeline


@dataclass(frozen=True)
class Interval:
    """The flows active during one stretch of replay time."""

    replay_start: float
    replay_end: float
    flows: list[Flow]
    new: int
    ended: int
    idle_skipped: float
    real_end: float


def intervals(
    timeline: Timeline, every: float, predicate: Predicate = lambda flow: True
) -> Iterator[Interval]:
    """Split the replay into intervals of ``every`` seconds, newest flow first in each."""
    if every <= 0:
        raise ValueError("the interval must be longer than zero seconds")
    replay_start = 0.0
    duration = timeline.duration
    while True:
        replay_end = min(replay_start + every, duration)
        last = replay_end >= duration
        real_start = timeline.to_real(replay_start)
        real_end = timeline.end if last else timeline.to_real(replay_end)
        flows = [
            flow
            for flow in timeline.flows
            if (flow.first_seen <= real_end if last else flow.first_seen < real_end)
            and flow.last_seen >= real_start
            and predicate(flow)
        ]
        flows.sort(key=lambda flow: flow.first_seen, reverse=True)
        first = replay_start == 0.0
        yield Interval(
            replay_start=replay_start,
            replay_end=replay_end,
            flows=flows,
            new=sum(1 for flow in flows if first or flow.first_seen >= real_start),
            ended=sum(1 for flow in flows if flow.last_seen < real_end),
            idle_skipped=timeline.idle_skipped(real_start, real_end),
            real_end=real_end,
        )
        if last:
            return
        replay_start = replay_end


class Style:
    """ANSI colours for a terminal, or plain text."""

    _CODES = {
        "rule": "2;37",
        "title": "34",
        "head": "1",
        "app": "32",
        "bytes": "33",
        "ended": "2",
        "note": "31",
    }

    def __init__(self, colour: bool) -> None:
        self.colour = colour

    def __call__(self, kind: str, text: str) -> str:
        if not self.colour or not text:
            return text
        return f"\x1b[{self._CODES[kind]}m{text}\x1b[0m"


# Field groups, in order: (title, align) for each column in the group.
_GROUPS: list[list[tuple[str, str]]] = [
    [("AGE", ">")],
    [("CLIENT IP", "<"), ("PORT", ">")],
    [("SERVER IP", "<"), ("PORT", ">")],
    [("L4", "<"), ("APPLICATION", "<")],
    [("UP", ">"), ("DOWN", ">"), ("TOTAL", ">")],
    [("DOMAIN", "<")],
]


def _cells(flow: Flow, real_end: float) -> list[str]:
    return [
        age(real_end - flow.first_seen),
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


def _stamp(seconds: float) -> str:
    """Replay time as mm:ss, or h:mm:ss past an hour."""
    whole = int(round(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class FeedTable:
    """Draws intervals with the same column widths, so they line up down the screen."""

    def __init__(self, timeline: Timeline, width: int | None = None, style: Style | None = None):
        self.style = style or Style(colour=False)
        titles = [title for group in _GROUPS for title, _ in group]
        self.align = [align for group in _GROUPS for _, align in group]
        samples = [_cells(flow, timeline.end) for flow in timeline.flows]
        samples.append([age(timeline.real_duration)] + [""] * (len(titles) - 1))
        self.widths = [
            max([len(title), *(len(row[index]) for row in samples)])
            for index, title in enumerate(titles)
        ]
        self.widths[6] = min(self.widths[6], 24)
        if width is not None:
            # Narrow terminal: give up application width first, then domain width.
            others = len(self._join(titles, plain=True)) - self.widths[-1]
            room = width - 1 - others
            if room < self.widths[-1]:
                shrink = min(self.widths[-1] - room, self.widths[6] - len("APPLICATION"))
                self.widths[6] -= max(0, shrink)
                room += max(0, shrink)
            self.widths[-1] = max(len("DOMAIN"), min(self.widths[-1], room))
        self.titles = titles

    def _fit(self, text: str, index: int) -> str:
        size = self.widths[index]
        if len(text) > size:
            text = text[: size - 1] + "~"
        return text.rjust(size) if self.align[index] == ">" else text.ljust(size)

    def _join(self, cells: list[str], plain: bool = False, kinds: list[str] | None = None) -> str:
        parts: list[str] = []
        index = 0
        for group in _GROUPS:
            texts = []
            for _ in group:
                text = self._fit(cells[index], index)
                if kinds and not plain:
                    text = self.style(kinds[index], text) if kinds[index] else text
                texts.append(text)
                index += 1
            parts.append(" ".join(texts))
        divider = " │ " if plain else self.style("rule", " │ ")
        return " " + divider.join(parts)

    def _rule_under_header(self) -> str:
        parts: list[str] = []
        index = 0
        for group in _GROUPS:
            size = sum(self.widths[index : index + len(group)]) + len(group) - 1
            parts.append("─" * size)
            index += len(group)
        return self.style("rule", " " + "─┼─".join(parts))

    def render(self, interval: Interval) -> list[str]:
        full_width = len(self._join(self.titles, plain=True))
        summary = (
            f"{_stamp(interval.replay_start)} → {_stamp(interval.replay_end)} · "
            f"{len(interval.flows)} active · {interval.new} new · {interval.ended} ended"
        )
        note = f" · skipped {span(interval.idle_skipped)} idle" if interval.idle_skipped else ""
        filler = max(3, full_width - len(summary) - len(note) - 4)
        lines = [
            self.style("rule", "╭─ ")
            + self.style("title", summary)
            + self.style("note", note)
            + self.style("rule", " " + "─" * filler + "╮")
        ]
        if not interval.flows:
            lines.append(self.style("ended", "   no active flows"))
            return lines
        lines.append(self._join(self.titles, kinds=["head"] * len(self.titles)))
        lines.append(self._rule_under_header())
        live = ["", "", "", "", "", "", "app", "bytes", "bytes", "bytes", ""]
        for flow in interval.flows:
            cells = _cells(flow, interval.real_end)
            if flow.last_seen < interval.real_end:
                lines.append(self.style("ended", self._join(cells, plain=True)))
            else:
                lines.append(self._join(cells, kinds=live))
        return [line.rstrip() for line in lines]


def run(
    flows: list[Flow],
    every: float,
    out: TextIO,
    *,
    predicate: Predicate = lambda flow: True,
    speed: float = 1.0,
    wait: bool = True,
    width: int | None = None,
    colour: bool = False,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Print the feed. With ``wait``, each interval appears once its time has passed."""
    timeline = Timeline(flows)
    table = FeedTable(timeline, width=width, style=Style(colour))
    count = 0
    for interval in intervals(timeline, every, predicate):
        if wait:
            sleep((interval.replay_end - interval.replay_start) / speed)
        if count:
            out.write("\n")
        out.write("\n".join(table.render(interval)) + "\n")
        out.flush()
        count += 1
    return count
