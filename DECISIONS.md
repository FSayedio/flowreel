# Decisions

A short record of design decisions and where each idea came from. Every entry
is based on public documentation or on general engineering practice.

## 2026-12-02: Use nDPI through its ndpiReader program

flowreel runs `ndpiReader -i <capture> -C <csv>` and reads the per-flow CSV.
It does not link against the library or modify it.

- Why: no C code to maintain, no fork to keep in sync, and it works with
  whichever nDPI release the user has installed.
- Source: ntop's article "How to use nDPI from CLI to analyse network traffic"
  (https://www.ntop.org/ndpi/how-to-use-ndpi-from-cli-to-analyse-network-traffic/),
  which documents the `-C` option and the kind of columns it writes.

## 2026-12-02: Match CSV columns by name, with known alternatives

Columns are found by name from a list of spellings, not by position. Unknown
columns are kept and shown as extra detail.

- Why: ndpiReader's CSV header differs between nDPI releases.
- Source: the header shown in the ntop article above uses `src2dst_` style
  names. Other spellings in the list are best guesses and must be confirmed
  against real output from current nDPI releases.
- Open item: validate against at least two real nDPI releases.

## 2026-12-02: Checked against nDPI 6.0

`ndpiReader -C` from nDPI 6.0 (installed with Homebrew) was run on captures
from nDPI's own test suite (`instagram.pcap` and `quic.pcap`).

- Result: the first spelling of every field flowreel reads matches the real
  header. The file is pipe-delimited, starts with `#flow_id`, gives `protocol`
  as a number, and gives times in epoch seconds with millisecond decimals.
- nDPI 6.0's flow CSV has no category or risk columns, so those fields stay
  empty and the `cat:` and `risk:` filters match nothing. The interface hides
  them when empty.
- The real header is kept in `tests/data/flows_ndpi_6_0.csv`, with the traffic
  values replaced by reserved documentation values.
- Still open: a second nDPI release.

## 2026-12-02: Skip idle time in the replay

Any stretch longer than 5 seconds in which no flow is active is collapsed to
1 second of replay time. Playback, stepping, the progress bar and the elapsed
and total clock use this replay time. Crossing a collapsed stretch shows a
footer note with how much real time was skipped. The START column keeps real
offsets from the first packet, and filters and flow lookups still use real
capture times.

- Why: nDPI's `instagram.pcap` sample has flows dated about four years apart,
  so the replay took 36687 hours. With idle time collapsed it takes 32 seconds.
  Captures often have shorter idle stretches too, such as a laptop asleep.
- Choice of numbers: 5 seconds keeps the ordinary pauses between requests in
  real time. 1 second keeps a gap visible on the progress bar without making
  anyone wait for it.
- Captures with no idle stretch longer than 5 seconds replay exactly as before.

## 2026-12-02: A flows-first replay, not a packet viewer

The interface lists flows and replays them along the capture's timeline.

- Why: packet-level terminal viewers already exist. The gap is seeing which
  application each flow belongs to, in the order things happened.
- Prior work looked at: termshark (https://github.com/gcla/termshark), a
  terminal interface for tshark, and babyshark, a flows-first capture viewer.
  Neither is built on nDPI's application detection, as far as their public
  descriptions show.

## 2026-12-02: Standard library only

The interface uses Python's built-in `curses` module. There are no third-party
runtime dependencies.

- Why: simple to install and audit. The cost is no native Windows support.

## 2026-12-02: Keep interface state separate from drawing

`ReplayView` holds position, filter, sort and selection. `tui.py` only draws
it and maps keys to its methods.

- Why: the logic can be tested without a terminal. One additional test starts
  the real interface in a pseudo-terminal and drives it with keys.

## 2026-12-02: No real traffic in the repository

Capture files are ignored by git. Test data is written by hand.

- Why: captures contain personal data.
- Source for the reserved values used in test data: RFC 5737 (documentation
  IPv4 ranges) and RFC 2606 (the `.example` name).
