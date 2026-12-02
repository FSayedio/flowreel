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

## 2026-12-02: A feed command, printed interval by interval

`flowreel feed` prints the flows active in each interval (30 seconds by
default) as a table, and appends each interval below the last instead of
redrawing the screen.

- Why: appended output keeps history in the scrollback, and it can be saved,
  searched with grep, or pasted into a ticket, which the full-screen replay
  cannot do.
- Layout: the grouped table style, with dividers between field groups (age,
  client, server, protocol and application, bytes, domain). It was
  chosen over a full grid, which is too wide, and over plain columns, which are
  harder to scan by group. Column widths are fixed for the whole capture so
  every interval lines up with the one above it.
- Intervals use replay time, so idle stretches are skipped as in the replay.
- Known limit: bytes are per-flow totals for the whole capture, because that is
  all nDPI 6.0's flow CSV contains. `ndpiReader -m <seconds>` may give
  per-interval counts and should be checked before changing this.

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

## 2026-12-02: Client and server, turned round when nDPI has them backwards

Tables name the two sides CLIENT and SERVER, with UP (client to server) and
DOWN (server to client) bytes, rather than local and remote.

- Why: client and server are what nDPI reports. Local and remote need to know
  which addresses belong to the local network, which flowreel cannot tell for
  every capture (a home capture, a server-side capture and a capture taken at a
  network provider all differ, and two private hosts have no remote side). A
  local and remote view can come later as an option that names the local
  address ranges.
- nDPI names whichever side it saw first as the client. For a connection that
  was open before the capture started, that is often the server. The flow
  reader therefore swaps the two sides, and their packet and byte counts, when
  the "client" uses a well-known port (1 to 1023) and the "server" a higher
  one, or when the ports do not decide and the "client" is a public address
  talking to a private one. Swapped flows are marked, and the replay's detail
  panel says so.
- On nDPI's `instagram.pcap` this turns round exactly the five flows that were
  backwards (four HTTP, one TLS), and nothing in `quic.pcap` or the test data.
- Known limit: a protocol whose server really does connect out from a
  well-known port, such as active-mode FTP data, will be shown the other way
  round. For a flow viewer, showing the user's machine as the client is the
  more useful reading.

## 2026-12-02: Replay screen redesign, guided by tui-design-skill

The replay screen was redesigned following the principles and the "redesign an
existing TUI" workflow in pageton/tui-design-skill
(https://github.com/pageton/tui-design-skill, MIT licence), used as a design
guide only; none of its code is included.

- Changes: a title bar with play state, replay clock and speed; a progress bar
  that marks collapsed idle gaps; a filter bar with the filter, sort, flow count
  and idle-skip note; the grouped table used by `flowreel feed`; `●` and `○`
  markers so active and ended flows are not told apart by colour alone; a
  detail panel of labelled values; and a key-hint bar with a legend.
- Colour: four colours (blue for state and focus, green for applications,
  yellow for bytes, red for notes) on the terminal's own background, falling
  back to bold, dim and reverse video without colour or with `NO_COLOR`.
  Non-UTF-8 terminals get ASCII symbols.
- Narrow terminals hide TOTAL, then DOMAIN, then L4, then shorten APPLICATION.
  Below 80 x 16 a "terminal too small" message is shown instead.
- Structure: `compose` builds the screen as styled text without curses, and a
  separate step paints it, so the layout is tested headless.
- Framework: curses was kept rather than moving to Textual, which the guide
  suggests for Python data tools, to keep flowreel free of dependencies. The
  replay logic does not depend on curses, so a later move would replace only
  `tui.py`.

## 2026-12-02: Large captures

flowreel was measured on synthetic flow CSVs of 1,000, 20,000 and 100,000
flows, written by `scripts/synth_flows.py` with documentation addresses and
`.example` names only. Measured on an Apple-silicon Mac with Python 3.13. A
redraw is one replay frame (advancing the clock and composing a 120 x 40
screen); writing it to the terminal with curses is not included, and only
touches the visible rows.

| Flows | Load | Peak memory | Redraw before (busy / all started) | Redraw after (busy / all started) | `feed --no-wait` |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 0.02 s | 1.5 MB | 2.3 / 2.3 ms | 0.3 / 0.3 ms | 0.10 s |
| 20,000 | 0.32 s | 29 MB | 36 / 53 ms | 0.6 / 0.2 ms | 0.81 s |
| 100,000 | 1.6 s | 145 MB | 222 / 243 ms | 2.9 / 0.2 ms | 4.8 s |

Redraw times are medians; "busy" is the middle of the period in which flows
start, "all started" is later in the replay. The slowest frame after the fix
was 10.5 ms, at 100,000 flows.

- Cause: every frame measured every flow to size the columns (formatting
  three byte counts per flow), and rebuilt, filtered and sorted the row list
  three times.
- Fix: column widths that depend on the data are worked out once per capture,
  before the screen opens, and only fitted to the terminal width per frame.
  The byte column width formats only the largest count in each unit. The row
  list is cached until the number of started flows, the filter, the sort or
  "show all" changes, so it is rebuilt at most once per frame while flows are
  starting and not at all otherwise.
- Tests count work instead of timing it: rows are not rebuilt on unchanged
  frames, are rebuilt when an input changes and match a fresh build, and the
  capture is measured once.
- Not changed: loading is dominated by parsing the CSV (about 16 µs per flow),
  memory is about 1.5 KB per flow, and `feed` checks every flow for each
  interval. These are acceptable at 100,000 flows and can be revisited if much
  larger captures matter.

## 2026-12-03: Animated screenshots, drawn from flowreel itself

The README's two screenshots are animated SVGs made by
`scripts/make_screenshots.py`, which plays nDPI's public `instagram.pcap`
through the real replay and feed code and records each frame.

- Why SVG and not a recorded GIF: no recording tools to install, sharp at any
  size, and a fraction of the size (about 450 KB and 30 KB). They play inside
  an ordinary image on GitHub and PyPI.
- How: each distinct line of the screen is stored once, with the windows of the
  loop in which it shows, using CSS animations. Each run of characters is
  stretched to its exact grid width, so columns line up in any monospace font.
  With "reduce motion" set, viewers see one still frame.
- The replay clip plays the busy start, pauses at the moment with the most
  active flows, moves the selection to an active flow, types `app:tls`, then
  plays on across the collapsed idle gaps. The feed clip appends three
  10-second interval tables.
- Limit: this is flowreel's screen output drawn as an image, not a recording
  of a terminal, so terminal-specific details such as the cursor are drawn by
  the script.
