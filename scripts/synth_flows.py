"""Write a synthetic flow CSV in the format ndpiReader -C produces (nDPI 6.0).

For testing flowreel on large inputs without real traffic. Every address comes
from the ranges reserved for documentation (RFC 5737) and every name ends in
.example (RFC 2606). The header is the real nDPI 6.0 header kept in
tests/data/flows_ndpi_6_0.csv.

    python scripts/synth_flows.py 100000 big.csv
    python scripts/synth_flows.py 20000 big.csv --seconds 600 --seed 7
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

HEADER_SOURCE = Path(__file__).resolve().parent.parent / "tests/data/flows_ndpi_6_0.csv"

CLIENT_NETWORK = "192.0.2."
SERVER_NETWORKS = ("198.51.100.", "203.0.113.")
# (application, transport number, server port, typical seconds, typical bytes down)
APPLICATIONS = [
    ("DNS", 17, 53, 0.05, 200),
    ("TLS.ExampleVideo", 6, 443, 60.0, 4_000_000),
    ("QUIC.ExampleVideo", 17, 443, 45.0, 6_000_000),
    ("TLS.ExampleChat", 6, 443, 120.0, 40_000),
    ("QUIC.ExampleSocial", 17, 443, 20.0, 900_000),
    ("HTTP", 6, 80, 2.0, 30_000),
    ("TLS", 6, 443, 10.0, 60_000),
    ("NTP", 17, 123, 0.1, 90),
]
NAMES = {
    "DNS": "resolver.example",
    "TLS.ExampleVideo": "video.example",
    "QUIC.ExampleVideo": "cdn.video.example",
    "TLS.ExampleChat": "chat.example",
    "QUIC.ExampleSocial": "social.example",
    "HTTP": "plain.example",
    "TLS": "",
    "NTP": "time.example",
}


def generate(count: int, seconds: float, seed: int, start: float = 1764650000.0):
    """Yield (column -> value) rows for ``count`` flows spread over ``seconds``."""
    rng = random.Random(seed)
    for number in range(1, count + 1):
        app, transport, port, typical, down = rng.choice(APPLICATIONS)
        first = start + rng.uniform(0, seconds)
        duration = rng.expovariate(1 / typical)
        down_bytes = max(60, int(rng.expovariate(1 / down)))
        up_bytes = max(60, down_bytes // rng.randint(5, 40))
        yield {
            "flow_id": str(number),
            "protocol": str(transport),
            "first_seen": f"{first:.3f}",
            "last_seen": f"{first + duration:.3f}",
            "duration": f"{duration:.3f}",
            "src_ip": f"{CLIENT_NETWORK}{rng.randint(1, 254)}",
            "src_port": str(rng.randint(32768, 60999)),
            "dst_ip": f"{rng.choice(SERVER_NETWORKS)}{rng.randint(1, 254)}",
            "dst_port": str(port),
            "ndpi_proto": app,
            "proto_stack": app,
            "proto_by_ip": "Unknown",
            "server_name_sni": NAMES[app],
            "c_to_s_pkts": str(max(1, up_bytes // 120)),
            "c_to_s_bytes": str(up_bytes),
            "s_to_c_pkts": str(max(1, down_bytes // 1200)),
            "s_to_c_bytes": str(down_bytes),
        }


def write(path: Path, count: int, seconds: float, seed: int) -> None:
    header = HEADER_SOURCE.read_text().splitlines()[0].split("|")
    columns = [name.lstrip("#") for name in header]
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="|", lineterminator="\n")
        writer.writerow(header)
        for row in generate(count, seconds, seed):
            writer.writerow(row.get(column, "") for column in columns)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("count", type=int, help="number of flows")
    parser.add_argument("output", type=Path, help="CSV file to write")
    parser.add_argument(
        "--seconds", type=float, help="capture length (default: one flow per 10 ms, at least 60 s)"
    )
    parser.add_argument("--seed", type=int, default=1, help="random seed, for repeatable files")
    arguments = parser.parse_args()
    seconds = arguments.seconds or max(60.0, arguments.count / 100)
    write(arguments.output, arguments.count, seconds, arguments.seed)


if __name__ == "__main__":
    main()
