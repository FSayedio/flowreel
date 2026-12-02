# flowreel

Replay a packet capture in your terminal and see which application each flow
belongs to.

flowreel hands a capture to [nDPI](https://github.com/ntop/nDPI), the open
source traffic classification library from ntop, and turns the result into a
timeline you can play, pause and step through. As the replay advances, each
new flow appears at the top of the list with the application nDPI detected, so
the oldest flow is at the bottom.

The title bar shows whether the replay is playing, the replay clock and the
speed. The progress bar marks each collapsed idle gap with `┊`. Each row starts
with `●` for a flow still active at the replay position or `○` for one that has
ended, and the panel below the table shows the selected flow in full. Colours
follow your terminal's palette, and with `NO_COLOR` set or no colour support
the same information is carried by symbols, bold and reverse video. Terminals
that are not UTF-8 get plain ASCII symbols. On a narrow terminal the TOTAL,
DOMAIN and L4 columns are hidden in that order; the screen needs at least
80 x 16.

AGE is how many seconds ago each flow started, at the current replay position
(shown in days, such as `1528d`, past 99999 seconds). CLIENT is the side that
started the connection and SERVER is the side it connected to. UP is what the
client sent and DOWN is what it received.

nDPI names whichever side it saw first as the client, which is backwards for a
connection that was already open when the capture began. flowreel turns such
flows round: when the "client" uses a well-known port (below 1024) and the
"server" a high one, or when ports do not decide and the "client" is a public
address talking to a private one. The detail panel says when a flow was turned
round.

```
 flowreel · sample.pcap                                                      ‖ PAUSED  00:11.0 / 00:32.5  ·  ×1
 ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━─────────────────────────────────────────────────────────────────┊──────
 / filter: (none)    sort newest    4 of 5 flows

     AGE │ CLIENT IP   PORT │ SERVER IP      PORT │ L4  APPLICATION      │      UP    DOWN   TOTAL │ DOMAIN
     ────┼──────────────────┼─────────────────────┼──────────────────────┼─────────────────────────┼───────────
 ▸ ●   1 │ 192.0.2.11 52000 │ 198.51.100.40    80 │ TCP HTTP             │   700 B  4.0 KB  4.7 KB │ plain.exa…
   ●   6 │ 192.0.2.10 51002 │ 203.0.113.30    443 │ UDP QUIC             │  5.9 KB 23.4 KB 29.3 KB │ chat.exam…
   ●  10 │ 192.0.2.10 51001 │ 198.51.100.20   443 │ TCP TLS.ExampleVideo │  8.8 KB  1.0 MB  1.0 MB │ video.exa…
   ○  11 │ 192.0.2.10 51000 │ 192.0.2.1        53 │ UDP DNS              │    74 B    90 B   164 B │ video.exa…

 ── HTTP ──────────────────────────────────────────────────────────────────────────────────────────────────────
   client  192.0.2.11:52000              server  198.51.100.40:80  TCP       lasted  2.0 s
   domain  plain.example                                                     risk    Clear-Text Credentials
   up      700 B · 6 pkts                down    4.0 KB · 5 pkts
 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ● active  ○ ended  │  space play  ←→ step  [ ] flow  / filter  s sort  a all  ? help  q quit
```

## Status

Early. The interface, filters and replay logic are covered by automated tests.
The reader for nDPI's output has been checked against nDPI 6.0 (installed with
Homebrew), using captures from nDPI's own test suite. nDPI 6.0's flow CSV has
no category or risk columns, so with 6.0 those details are blank and the
`cat:` and `risk:` filters match nothing. Other nDPI releases have not been
checked yet. If flowreel misreads a file from your version,
`flowreel columns <file.csv>` shows what it understood, and an issue with that
output is very welcome.

## Requirements

- Python 3.10 or newer. flowreel has no other Python dependencies.
- nDPI, built so that its `ndpiReader` program is on your `PATH`. See the
  [nDPI README](https://github.com/ntop/nDPI) for build instructions.
- macOS or Linux. On Windows, use WSL.

## Install

```
git clone https://github.com/FSayedio/flowreel.git
cd flowreel
python -m pip install -e .
```

## Use

```
flowreel replay capture.pcap      # interactive replay
flowreel feed capture.pcap        # active flows every 30 seconds, one table below the other
flowreel summary capture.pcap     # traffic totals per application
flowreel list capture.pcap        # every flow as a plain table
```

### Feed

`flowreel feed` prints the flows that were active in each interval, the way a
live DPI engine reports, and adds each new table below the last instead of
redrawing the screen. Earlier intervals stay in your scrollback.

```
╭─ 00:00 → 00:10 · 3 active · 3 new · 1 ended ──────────────────────────────────────────────────────────────╮
 AGE │ CLIENT IP   PORT │ SERVER IP     PORT │ L4  APPLICATION      │     UP    DOWN   TOTAL │ DOMAIN
 ────┼──────────────────┼────────────────────┼──────────────────────┼────────────────────────┼──────────────
   5 │ 192.0.2.10 51002 │ 203.0.113.30   443 │ UDP QUIC             │ 5.9 KB 23.4 KB 29.3 KB │ chat.example
   9 │ 192.0.2.10 51001 │ 198.51.100.20  443 │ TCP TLS.ExampleVideo │ 8.8 KB  1.0 MB  1.0 MB │ video.example
  10 │ 192.0.2.10 51000 │ 192.0.2.1       53 │ UDP DNS              │   74 B    90 B   164 B │ video.example
```

Each interval lists every flow active during it, newest first, with flows that
ended during it dimmed. AGE is measured at the end of the interval. Idle time
is skipped as in the replay, and the title notes when it was.

| Option | Effect |
| --- | --- |
| `--every 10` | seconds of replay per interval (default 30) |
| `--speed 10` | replay ten times faster than real time |
| `--no-wait` | print every interval at once |
| `--color never` | plain text (colour is on in a terminal unless `NO_COLOR` is set) |
| `-f app:tls` | the usual filters |

When the output goes to a file or another program, every interval is printed
at once, without colour.

The byte columns are each flow's totals for the whole capture, because that is
what nDPI's flow CSV contains. A long flow therefore shows the same totals in
every interval it appears in, not only the bytes sent during that interval.

If `ndpiReader` is installed somewhere unusual, point to it:

```
export FLOWREEL_NDPIREADER=/path/to/ndpiReader
```

You can also run nDPI yourself and open its output directly:

```
ndpiReader -i capture.pcap -C flows.csv
flowreel replay flows.csv
```

### Keys

| Key | Action |
| --- | --- |
| `space` | play or pause |
| `left` `right` | step one second |
| `[` `]` | jump to the previous or next flow start |
| `g` `G` | jump to the start or end |
| `+` `-` | replay faster or slower |
| `up` `down` | select a flow |
| `/` | filter |
| `c` | clear the filter |
| `s` | change sort order: newest first, bytes, application |
| `a` | show all flows, or only those started so far |
| `?` | help |
| `q` | quit |

### Filters

A filter is a list of terms, and a flow must match all of them.

| Filter | Shows |
| --- | --- |
| `video` | flows mentioning "video" in the application, category, name or addresses |
| `app:tls` | flows whose application contains "tls" |
| `host:example` | flows whose server name contains "example" |
| `ip:192.0.2.10` | flows to or from that address |
| `port:443` | flows using that port |
| `proto:udp` | UDP flows |
| `risk:yes` | flows nDPI attached a risk to |
| `ip:192.0.2.10 !app:dns` | everything that host did except DNS |

`cat:` and `risk:` depend on your nDPI version. They only match when nDPI's
flow CSV has category or risk columns, and nDPI 6.0's does not.

The same filters work on the command line with `--filter`.

## How it works

flowreel does no packet inspection of its own. It runs `ndpiReader -i <capture>
-C <csv>`, reads the per-flow CSV that nDPI writes, and builds a timeline from
each flow's first and last packet times. nDPI's column names have changed
between releases, so columns are matched by name from a list of known
spellings.

Idle time is skipped. Any stretch longer than 5 seconds in which no flow is
active replays as 1 second, and the footer says how much real time was
skipped. The progress bar and the elapsed and total clock use this replay
time. The START column still shows each flow's real offset from the first
packet.

## A note on captures

Packet captures contain real traffic and often personal data. This repository
ignores capture files by default, and its test data is written by hand using
addresses and names reserved for documentation. Please do not attach real
captures to issues.

## Development

```
python -m pip install -e ".[dev]"
ruff check .
pytest
```

## Credits

Classification is done entirely by [nDPI](https://github.com/ntop/nDPI) from
[ntop](https://www.ntop.org/). flowreel is an independent project and is not
affiliated with ntop.
