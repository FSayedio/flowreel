"""Answers "which flows exist at this moment of the capture?".

Positions are real capture times (epoch seconds). The replay clock is different:
any stretch longer than ``IDLE_THRESHOLD`` seconds in which no flow is active is
collapsed to ``COLLAPSED_GAP`` seconds, so a capture with a multi-year gap still
replays in seconds. ``to_replay`` and ``to_real`` convert between the two.
"""

from __future__ import annotations

from bisect import bisect_right

from flowreel.flows import Flow

IDLE_THRESHOLD = 5.0
COLLAPSED_GAP = 1.0


class Timeline:
    """Flows ordered by start time, with lookups by position in the capture."""

    def __init__(self, flows: list[Flow]) -> None:
        self.flows = sorted(flows, key=lambda flow: flow.first_seen)
        self._starts = [flow.first_seen for flow in self.flows]
        self.start = self._starts[0] if self.flows else 0.0
        self.end = max((flow.last_seen for flow in self.flows), default=self.start)
        self.gaps = self._find_gaps()

    def _find_gaps(self) -> list[tuple[float, float]]:
        """Real (start, end) of each idle stretch long enough to collapse."""
        gaps: list[tuple[float, float]] = []
        covered_until = self.start
        for flow in self.flows:
            if flow.first_seen - covered_until > IDLE_THRESHOLD:
                gaps.append((covered_until, flow.first_seen))
            covered_until = max(covered_until, flow.last_seen)
        return gaps

    @property
    def real_duration(self) -> float:
        """Seconds from the first packet to the last, idle time included."""
        return self.end - self.start

    @property
    def duration(self) -> float:
        """Length of the replay, with idle stretches collapsed."""
        return self.to_replay(self.end)

    def to_replay(self, position: float) -> float:
        """Replay clock reading, in seconds, for a real capture time."""
        position = self.clamp(position)
        removed = 0.0
        for gap_start, gap_end in self.gaps:
            if position <= gap_start:
                break
            if position < gap_end:
                into_gap = (position - gap_start) / (gap_end - gap_start) * COLLAPSED_GAP
                return gap_start - self.start - removed + into_gap
            removed += gap_end - gap_start - COLLAPSED_GAP
        return position - self.start - removed

    def to_real(self, replay: float) -> float:
        """Real capture time for a replay clock reading."""
        replay = max(0.0, replay)
        removed = 0.0
        for gap_start, gap_end in self.gaps:
            replay_gap_start = gap_start - self.start - removed
            if replay <= replay_gap_start:
                break
            if replay < replay_gap_start + COLLAPSED_GAP:
                fraction = (replay - replay_gap_start) / COLLAPSED_GAP
                return gap_start + fraction * (gap_end - gap_start)
            removed += gap_end - gap_start - COLLAPSED_GAP
        return self.clamp(self.start + replay + removed)

    def idle_skipped(self, before: float, after: float) -> float:
        """Real idle seconds collapsed in the gaps entered moving from ``before`` to ``after``."""
        return sum(end - start for start, end in self.gaps if before <= start < after)

    def clamp(self, position: float) -> float:
        return min(self.end, max(self.start, position))

    def started_count(self, position: float) -> int:
        """How many flows have begun at or before ``position``."""
        return bisect_right(self._starts, position)

    def started_by(self, position: float) -> list[Flow]:
        """Flows that have begun at or before ``position``, oldest first."""
        return self.flows[: self.started_count(position)]

    def active_at(self, position: float) -> list[Flow]:
        """Flows that have begun and not yet ended at ``position``."""
        return [flow for flow in self.started_by(position) if flow.last_seen >= position]

    def next_start_after(self, position: float) -> float:
        """Start time of the first flow beginning after ``position``, or the end."""
        index = bisect_right(self._starts, position)
        return self._starts[index] if index < len(self._starts) else self.end

    def previous_start_before(self, position: float) -> float:
        """Start time of the last flow beginning before ``position``, or the start."""
        earlier = [start for start in self._starts if start < position]
        return earlier[-1] if earlier else self.start
