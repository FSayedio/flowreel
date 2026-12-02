"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from flowreel import __version__
from flowreel.filters import FilterError, compile_filter
from flowreel.flows import Flow, FlowFormatError, load_flows, map_columns
from flowreel.formatting import clock, endpoint, fit, human_bytes
from flowreel.ndpi import NdpiError, classify_capture


def _read_flows(source: str) -> list[Flow]:
    """Load flows from an ndpiReader CSV, or classify a capture first."""
    path = Path(source)
    if not path.is_file():
        raise NdpiError(f"file not found: {source}")
    if path.suffix.lower() == ".csv":
        return load_flows(path)
    with tempfile.TemporaryDirectory(prefix="flowreel-") as directory:
        csv_path = classify_capture(path, Path(directory) / "flows.csv")
        return load_flows(csv_path)


NO_FLOWS = "The capture contains no flows."


def _no_flows() -> int:
    """Report an empty capture the same way in every command."""
    print(NO_FLOWS, file=sys.stderr)
    return 1


def _filtered(flows: list[Flow], text: str) -> list[Flow]:
    predicate = compile_filter(text)
    return [flow for flow in flows if predicate(flow)]


def _command_replay(arguments: argparse.Namespace) -> int:
    flows = _read_flows(arguments.source)
    if not flows:
        return _no_flows()
    if arguments.filter:
        compile_filter(arguments.filter)
    if not sys.stdout.isatty():
        print(
            "replay needs an interactive terminal. Use 'flowreel list' for plain output.",
            file=sys.stderr,
        )
        return 2
    from flowreel import tui

    tui.run(flows, title=Path(arguments.source).name, initial_filter=arguments.filter)
    return 0


def _command_feed(arguments: argparse.Namespace) -> int:
    from flowreel import feed

    flows = _read_flows(arguments.source)
    if not flows:
        return _no_flows()
    if arguments.every <= 0 or arguments.speed <= 0:
        print("flowreel: --every and --speed must be greater than zero", file=sys.stderr)
        return 2
    predicate = compile_filter(arguments.filter)
    terminal = sys.stdout.isatty()
    if arguments.color == "auto":
        colour = terminal and not os.environ.get("NO_COLOR")
    else:
        colour = arguments.color == "always"
    try:
        feed.run(
            flows,
            arguments.every,
            sys.stdout,
            predicate=predicate,
            speed=arguments.speed,
            wait=terminal and not arguments.no_wait,
            width=shutil.get_terminal_size((120, 24)).columns if terminal else None,
            colour=colour,
        )
    except KeyboardInterrupt:
        print()
        return 130
    return 0


def _command_list(arguments: argparse.Namespace) -> int:
    flows = _read_flows(arguments.source)
    if not flows:
        return _no_flows()
    flows = _filtered(flows, arguments.filter)
    if arguments.sort == "bytes":
        flows.sort(key=lambda flow: flow.total_bytes, reverse=True)
    elif arguments.sort == "app":
        flows.sort(key=lambda flow: (flow.app.lower(), flow.first_seen))
    else:
        flows.sort(key=lambda flow: flow.first_seen)
    if arguments.limit:
        flows = flows[: arguments.limit]

    start = min((flow.first_seen for flow in flows), default=0.0)
    columns = [("START", 9), ("CLIENT", 24), ("SERVER", 24), ("L4", 5), ("APPLICATION", 22)]
    columns += [("BYTES", 10), ("NAME", 0)]
    print(" ".join(name if size == 0 else fit(name, size) for name, size in columns))
    for flow in flows:
        cells = [
            clock(flow.first_seen - start),
            endpoint(flow.client_ip, flow.client_port),
            endpoint(flow.server_ip, flow.server_port),
            flow.transport,
            flow.app,
            human_bytes(flow.total_bytes),
            flow.server_name,
        ]
        line = " ".join(
            cell if size == 0 else fit(cell, size)
            for cell, (_, size) in zip(cells, columns, strict=True)
        )
        print(line.rstrip())
    return 0


def _command_summary(arguments: argparse.Namespace) -> int:
    flows = _read_flows(arguments.source)
    if not flows:
        return _no_flows()
    flows = _filtered(flows, arguments.filter)
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for flow in flows:
        totals[flow.app][0] += 1
        totals[flow.app][1] += flow.total_bytes
    grand_total = sum(byte_count for _, byte_count in totals.values()) or 1

    print(f"{fit('APPLICATION', 26)} {fit('FLOWS', 7)} {fit('BYTES', 11)} SHARE")
    ranked = sorted(totals.items(), key=lambda item: item[1][1], reverse=True)
    for app, (flow_count, byte_count) in ranked:
        share = 100.0 * byte_count / grand_total
        print(
            f"{fit(app, 26)} {fit(str(flow_count), 7)} "
            f"{fit(human_bytes(byte_count), 11)} {share:5.1f}%"
        )
    print(f"\n{len(flows)} flows, {human_bytes(sum(flow.total_bytes for flow in flows))}")
    return 0


def _command_columns(arguments: argparse.Namespace) -> int:
    path = Path(arguments.source)
    if not path.is_file():
        raise NdpiError(f"file not found: {arguments.source}")
    header_line = path.read_text(encoding="utf-8", errors="replace").splitlines()[0]
    delimiter = max((",", "|", ";", "\t"), key=header_line.count)
    header = header_line.split(delimiter)
    mapping = map_columns(header)
    print(f"{len(header)} columns found. flowreel reads these fields:")
    for field_name in sorted(mapping):
        print(f"  {fit(field_name, 14)} <- {mapping[field_name]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flowreel",
        description="Replay a packet capture and see which application each flow belongs to.",
    )
    parser.add_argument("--version", action="version", version=f"flowreel {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    def add_source(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("source", help="a capture file, or a flow CSV written by 'ndpiReader -C'")
        sub.add_argument("-f", "--filter", default="", help="only flows matching this filter")

    replay = commands.add_parser("replay", help="open the interactive replay")
    add_source(replay)
    replay.set_defaults(handler=_command_replay)

    feed_parser = commands.add_parser(
        "feed", help="print active flows every N seconds, each interval below the last"
    )
    add_source(feed_parser)
    feed_parser.add_argument(
        "--every", type=float, default=30.0, help="seconds of replay per interval (default 30)"
    )
    feed_parser.add_argument(
        "--speed", type=float, default=1.0, help="replay faster than real time, e.g. 10"
    )
    feed_parser.add_argument(
        "--no-wait", action="store_true", help="print every interval at once, without pacing"
    )
    feed_parser.add_argument(
        "--color", choices=("auto", "always", "never"), default="auto", help="colour output"
    )
    feed_parser.set_defaults(handler=_command_feed)

    listing = commands.add_parser("list", help="print the flows as a table")
    add_source(listing)
    listing.add_argument("--sort", choices=("time", "bytes", "app"), default="time")
    listing.add_argument("--limit", type=int, default=0, help="print at most this many flows")
    listing.set_defaults(handler=_command_list)

    summary = commands.add_parser("summary", help="print traffic totals per application")
    add_source(summary)
    summary.set_defaults(handler=_command_summary)

    columns = commands.add_parser("columns", help="show how a flow CSV's columns are read")
    columns.add_argument("source", help="a flow CSV written by 'ndpiReader -C'")
    columns.set_defaults(handler=_command_columns)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    try:
        return arguments.handler(arguments)
    except (NdpiError, FlowFormatError, FilterError) as error:
        print(f"flowreel: {error}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0
