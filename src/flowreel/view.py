"""The state of a replay session, kept apart from drawing so it can be tested."""

from __future__ import annotations

from flowreel.filters import Predicate, compile_filter
from flowreel.flows import Flow
from flowreel.formatting import span
from flowreel.timeline import Timeline

SORTS = ("time", "bytes", "app")
SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0, 128.0)

# How long, in seconds of wall time, the "skipped idle time" note stays up.
SKIP_NOTE_SECONDS = 3.0


class ReplayView:
    """Where the replay is, what is shown, and which flow is selected."""

    def __init__(self, flows: list[Flow]) -> None:
        self.timeline = Timeline(flows)
        self._replay = 0.0
        self.skip_note = ""
        self._skip_note_left = 0.0
        self.playing = False
        self.speed = 1.0
        self.sort = "time"
        self.show_all = False
        self.filter_text = ""
        self._predicate: Predicate = lambda flow: True
        self.selected = 0
        # rows() is cached until one of its inputs changes. The position only
        # matters through how many flows have started, so during playback the
        # list is rebuilt when a new flow starts, not on every frame.
        self._rows_key: tuple[object, ...] | None = None
        self._rows: list[Flow] = []
        self.rows_built = 0

    # --- what is on screen -------------------------------------------------

    def rows(self) -> list[Flow]:
        """Flows to list, after the replay position, filter and sort are applied.

        The list is shared between calls until it changes; callers must not modify it.
        """
        count = self.timeline.started_count(self.position)
        key = (count, self.filter_text, self.sort, self.show_all)
        if key != self._rows_key:
            self._rows = self._build_rows(count)
            self._rows_key = key
            self.rows_built += 1
        return self._rows

    def _build_rows(self, count: int) -> list[Flow]:
        started = self.timeline.flows[:count]
        not_started = self.timeline.flows[count:] if self.show_all else []
        # Newest first, so the oldest flow sits at the bottom. Flows that have
        # not started yet (shown with "a") come after, soonest first.
        source = list(reversed(started)) + not_started
        flows = [flow for flow in source if self._predicate(flow)]
        if self.sort == "bytes":
            flows.sort(key=lambda flow: flow.total_bytes, reverse=True)
        elif self.sort == "app":
            flows.sort(key=lambda flow: (flow.app.lower(), flow.first_seen))
        return flows

    def selected_flow(self) -> Flow | None:
        rows = self.rows()
        if not rows:
            return None
        self.selected = min(self.selected, len(rows) - 1)
        return rows[self.selected]

    def is_active(self, flow: Flow) -> bool:
        return flow.first_seen <= self.position <= flow.last_seen

    def has_started(self, flow: Flow) -> bool:
        return flow.first_seen <= self.position

    @property
    def position(self) -> float:
        """The real capture time the replay has reached."""
        return self.timeline.to_real(self._replay)

    @position.setter
    def position(self, value: float) -> None:
        self._set_replay(self.timeline.to_replay(value))

    def _set_replay(self, replay: float) -> None:
        """Move the replay clock, keeping the selection on the same flow.

        On the top row the selection stays on the top row, so it follows the
        newest flow as flows arrive.
        """
        keep = self.selected_flow() if self.selected > 0 else None
        self._replay = replay
        if keep is None:
            return
        rows = self.rows()
        index = next((i for i, flow in enumerate(rows) if flow is keep), None)
        self.selected = index if index is not None else max(0, min(self.selected, len(rows) - 1))

    @property
    def offset(self) -> float:
        """Replay clock reading: seconds since the start, with idle stretches collapsed."""
        return self._replay

    @property
    def at_end(self) -> bool:
        return self._replay >= self.timeline.duration

    # --- moving through the capture ----------------------------------------

    def _go_to_replay(self, replay: float) -> None:
        """Move the replay clock, noting any idle time skipped on the way forward."""
        before = self.position
        self._set_replay(min(self.timeline.duration, max(0.0, replay)))
        skipped = self.timeline.idle_skipped(before, self.position)
        if skipped:
            self.skip_note = f"skipped {span(skipped)} of idle time"
            self._skip_note_left = SKIP_NOTE_SECONDS

    def _go_to(self, position: float) -> None:
        self._go_to_replay(self.timeline.to_replay(position))

    def tick(self, elapsed: float) -> None:
        """Advance the replay by ``elapsed`` seconds of wall time, if playing."""
        if self.skip_note:
            self._skip_note_left -= elapsed
            if self._skip_note_left <= 0:
                self.skip_note = ""
        if not self.playing:
            return
        self._go_to_replay(self._replay + elapsed * self.speed)
        if self.at_end:
            self.playing = False

    def toggle_play(self) -> None:
        if self.at_end:
            self.position = self.timeline.start
        self.playing = not self.playing

    def step(self, seconds: float) -> None:
        """Move by ``seconds`` of replay time; a collapsed gap counts as one second."""
        self._go_to_replay(self._replay + seconds)

    def jump_start(self) -> None:
        self.position = self.timeline.start

    def jump_end(self) -> None:
        self._go_to(self.timeline.end)
        self.playing = False

    def jump_next_flow(self) -> None:
        self._go_to(self.timeline.next_start_after(self.position))

    def jump_previous_flow(self) -> None:
        self.position = self.timeline.previous_start_before(self.position)

    def faster(self) -> None:
        self.speed = next((speed for speed in SPEEDS if speed > self.speed), SPEEDS[-1])

    def slower(self) -> None:
        self.speed = next((speed for speed in reversed(SPEEDS) if speed < self.speed), SPEEDS[0])

    # --- list controls ------------------------------------------------------

    def move(self, delta: int) -> None:
        count = len(self.rows())
        self.selected = max(0, min(count - 1, self.selected + delta)) if count else 0

    def cycle_sort(self) -> None:
        self.sort = SORTS[(SORTS.index(self.sort) + 1) % len(SORTS)]
        self.selected = 0

    def toggle_show_all(self) -> None:
        self.show_all = not self.show_all
        self.selected = 0

    def set_filter(self, text: str) -> None:
        """Apply filter text. Raises FilterError and keeps the old filter if invalid."""
        text = text.strip()
        self._predicate = compile_filter(text)
        self.filter_text = text
        self.selected = 0
