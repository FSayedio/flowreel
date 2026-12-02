# flowreel

Replay a packet capture in your terminal and see which application each flow
belongs to.

flowreel hands a capture to [nDPI](https://github.com/ntop/nDPI), the open
source traffic classification library from ntop, and turns the result into a
timeline you can play, pause and step through. As the replay advances, flows
appear in the order they started, each with the application nDPI detected.

```
 flowreel  sample.pcap
 PAUSE [==========--------------------------] 00:11.0 / 00:32.5   x1   4 of 5 flows   sort: time
START     CLIENT               SERVER               L4    APPLICATION          BYTES     NAME
00:00.0   192.0.2.10:51000     192.0.2.1:53         UDP   DNS                  164 B     video.example
00:00.5   192.0.2.10:51001     198.51.100.20:443    TCP   TLS.ExampleVideo     1.0 MB    video.example
00:05.0   192.0.2.10:51002     203.0.113.30:443     UDP   QUIC                 29.3 KB   chat.example
00:10.0   192.0.2.11:52000     198.51.100.40:80     TCP   HTTP                 4.7 KB    plain.example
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
flowreel summary capture.pcap     # traffic totals per application
flowreel list capture.pcap        # every flow as a plain table
```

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
| `s` | change sort order |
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
