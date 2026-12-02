# flowreel

[![CI](https://github.com/FSayedio/flowreel/actions/workflows/ci.yml/badge.svg)](https://github.com/FSayedio/flowreel/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/FSayedio/flowreel/blob/main/LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

**Replay a packet capture in your terminal and see which application every flow
belongs to.**

flowreel hands a capture to [nDPI](https://github.com/ntop/nDPI), ntop's open
source traffic classification library, and turns the result into a timeline you
can play, pause and step through, or a feed that prints one table per interval
and appends each below the last, so earlier intervals stay in your scrollback.

![The flowreel replay screen](https://raw.githubusercontent.com/FSayedio/flowreel/main/docs/screenshots/replay.svg)

## Features

- **Interactive replay.** Flows appear newest first as the capture plays, each
  with its client, server, protocol, application, bytes up and down, and domain.
  Active flows are marked `●` and finished ones `○`, and the panel below the
  table shows the selected flow in full.
- **Interval feed.** `flowreel feed` prints the flows active in each interval as
  its own table, one below the other, so history stays in your scrollback and
  can be saved or searched.
- **Idle time skipped.** Stretches with no traffic longer than 5 seconds replay
  as 1 second, so a capture with a gap of hours, or years, still plays in
  seconds. The progress bar marks each skipped gap.
- **Client and server the right way round.** When a capture starts partway
  through a connection, nDPI can name the server as the client. flowreel turns
  those flows round using ports and private or public addresses.
- **Filters** such as `app:tls ip:192.0.2.10 !app:dns`, in the replay and on the
  command line.
- **No dependencies beyond Python and nDPI.** Works in any terminal from 80 x 16
  up, with colour, without colour (`NO_COLOR`), and without UTF-8.

## Quick start

You need Python 3.10 or newer and nDPI's `ndpiReader` program.

```bash
# 1. nDPI (macOS with Homebrew; on Linux see "Installing nDPI" below)
brew install ndpi

# 2. flowreel
pipx install git+https://github.com/FSayedio/flowreel.git

# 3. A sample capture from nDPI's own test suite
curl -LO https://raw.githubusercontent.com/ntop/nDPI/6.0/tests/cfgs/default/pcap/instagram.pcap

# 4. Replay it
flowreel replay instagram.pcap
```

Press `space` to play, `↑` `↓` to pick a flow, `/` to filter, `?` for help and
`q` to quit. Without pipx,
`python -m pip install git+https://github.com/FSayedio/flowreel.git` works too.

## Commands

```bash
flowreel replay capture.pcap        # interactive replay
flowreel feed capture.pcap          # active flows every 30 seconds, one table below the other
flowreel summary capture.pcap       # traffic per application
flowreel list capture.pcap          # every flow as a plain table
flowreel columns flows.csv          # how flowreel reads an nDPI flow CSV
```

Every command accepts a capture (`.pcap`, `.pcapng`) or a flow CSV you wrote
yourself with `ndpiReader -i capture.pcap -C flows.csv`, and every command
except `columns` takes `-f` / `--filter`.

## The replay

| Part of the screen | What it shows |
| --- | --- |
| Title bar | the file, `▶ PLAYING`, `‖ PAUSED` or `■ END`, the replay clock and the speed |
| Progress bar | how far the replay has got; `┊` marks each skipped idle gap |
| Filter bar | the filter, sort order, flows shown, and a note when idle time was skipped |
| Table | one flow per row, newest first; `▸` is the selection, `●` active, `○` ended |
| Detail panel | the selected flow: endpoints, duration, domain, TLS version, packets each way |
| Key bar | a legend and the main keys |

| Key | Action |
| --- | --- |
| `space` | play or pause |
| `←` `→` | step one second |
| `[` `]` | jump to the previous or next flow start |
| `g` `G` | jump to the start or end |
| `+` `-` | replay faster or slower |
| `↑` `↓` or `j` `k` | select a flow |
| `/` | filter |
| `c` | clear the filter |
| `s` | sort by newest, bytes or application |
| `a` | show all flows, or only those started so far |
| `?` | help |
| `q` | quit |

On a narrow terminal the TOTAL, DOMAIN and L4 columns are hidden in that order
(the detail panel still shows them), and below 80 x 16 flowreel asks for a
larger window.

## The feed

![flowreel feed printing one table per interval](https://raw.githubusercontent.com/FSayedio/flowreel/main/docs/screenshots/feed.svg)

Each interval lists every flow active during it, newest first, with flows that
ended during it dimmed and AGE measured at the end of the interval. In a
terminal each table appears once its interval has passed; piped to a file or
another program, everything is printed at once without colour.

| Option | Effect |
| --- | --- |
| `--every 10` | seconds of replay per interval (default 30) |
| `--speed 10` | play ten times faster than real time |
| `--no-wait` | print every interval at once |
| `--color never` | plain text (colour is on in a terminal unless `NO_COLOR` is set) |
| `-f app:tls` | only matching flows |

## Reading the table

| Column | Meaning |
| --- | --- |
| AGE | seconds since the flow started, at the replay position (days past 99999 s, such as `1528d`) |
| CLIENT IP, PORT | the side that started the connection |
| SERVER IP, PORT | the side it connected to |
| L4 | TCP, UDP, ICMP and so on |
| APPLICATION | what nDPI detected, such as `TLS.YouTube`: the carrying protocol, then the application |
| UP, DOWN | bytes sent by the client, and by the server |
| TOTAL | both directions together |
| DOMAIN | the server name from DNS, TLS or QUIC, when there is one |

**Direction fix.** nDPI calls whichever side it saw first the client, which is
backwards for a connection already open when the capture began. flowreel swaps
the two sides, and their counts, when the "client" uses a well-known port
(1 to 1023) and the "server" a higher one, or when the ports do not decide and
the "client" is a public address talking to a private one. The detail panel
says when a flow was turned round.

## Filters

A filter is a list of terms, and a flow must match all of them.

| Filter | Shows |
| --- | --- |
| `video` | flows mentioning "video" in the application, category, domain or addresses |
| `app:tls` | flows whose application contains "tls" |
| `host:example` | flows whose domain contains "example" |
| `ip:192.0.2.10` | flows to or from that address |
| `port:443` | flows using that port |
| `proto:udp` | UDP flows |
| `cat:web` | flows in that nDPI category |
| `risk:yes` | flows nDPI attached a risk to |
| `ip:192.0.2.10 !app:dns` | everything that host did except DNS |

`cat:` and `risk:` only match when nDPI's flow CSV includes category and risk
columns. nDPI 6.0's does not.

## Installing nDPI

flowreel runs nDPI's `ndpiReader` program, which must be on your `PATH`.

- **macOS:** `brew install ndpi`
- **Linux:** check your distribution's packages for nDPI, or build it from
  source as described in the [nDPI README](https://github.com/ntop/nDPI).
- **Windows:** use WSL and follow the Linux steps.

If `ndpiReader` is somewhere unusual, point flowreel to it:

```bash
export FLOWREEL_NDPIREADER=/path/to/ndpiReader
```

## How it works

flowreel does no packet inspection of its own. It runs
`ndpiReader -i <capture> -C <csv>`, reads the per-flow CSV that nDPI writes, and
builds a timeline from each flow's first and last packet. Columns are matched
by name from a list of known spellings, because they have changed between nDPI
releases; `flowreel columns flows.csv` shows what it understood.

The replay clock skips idle time: any stretch longer than 5 seconds with no
active flow plays as 1 second. Playback, stepping, the progress bar and the
clock use this replay time, while AGE and the detail panel use real time.

## Status and limitations

- Early, but tested: the replay, feed, filters and parsing are covered by
  automated tests, run on macOS and Linux with Python 3.10 and 3.13.
- Checked against nDPI 6.0. Other releases may name columns differently; an
  issue with the output of `flowreel columns` is very welcome.
- nDPI 6.0's flow CSV has no category or risk columns, so those details are
  blank with 6.0.
- Byte counts are each flow's totals for the whole capture, because that is
  what nDPI's flow CSV contains. In the feed, a long flow shows the same totals
  in every interval it appears in.
- No native Windows support, because Python's `curses` is not available there.
  Use WSL.

## Captures and privacy

Packet captures contain real traffic and often personal data: addresses,
device names, the sites a device looked up and sometimes unencrypted content.
This repository ignores capture files, and its test data is written by hand
with addresses and names reserved for documentation. The screenshots use nDPI's
public sample captures. Please do not attach captures of your own traffic to
issues.

## Development

```bash
git clone https://github.com/FSayedio/flowreel.git
cd flowreel
python -m pip install -e ".[dev]"
ruff check .
pytest
```

The animated screenshots are drawn from flowreel's own screen output. To
redraw them after changing the interface, run them on nDPI's public sample:

```bash
curl -LO https://raw.githubusercontent.com/ntop/nDPI/6.0/tests/cfgs/default/pcap/instagram.pcap
python scripts/make_screenshots.py instagram.pcap docs/screenshots
```

Design decisions and their reasons are recorded in [DECISIONS.md](https://github.com/FSayedio/flowreel/blob/main/DECISIONS.md).

## Credits

Classification is done entirely by [nDPI](https://github.com/ntop/nDPI) from
[ntop](https://www.ntop.org/). flowreel is an independent project and is not
affiliated with ntop. The replay screen's design follows the guidance in
[tui-design-skill](https://github.com/pageton/tui-design-skill).

## License

[MIT](https://github.com/FSayedio/flowreel/blob/main/LICENSE)
