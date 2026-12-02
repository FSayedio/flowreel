"""Flow records, read from the per-flow CSV that nDPI's ndpiReader writes.

Each flow is oriented so the client is the side that started the connection:
nDPI names whichever side it saw first, which is wrong for connections already
open when the capture began, so ``parse_flows`` swaps sides when the ports or
addresses show the "client" is really the server.

ndpiReader's column names have changed between nDPI releases (for example
``src2dst_bytes`` became ``c_to_s_bytes``). Columns are therefore looked up by
a list of known names rather than by position, and any column this module does
not recognise is kept in ``Flow.extra`` so nothing is lost.
"""

from __future__ import annotations

import csv
import ipaddress
from dataclasses import dataclass, field
from pathlib import Path


class FlowFormatError(ValueError):
    """The file does not look like an ndpiReader flow CSV."""


# Field name -> column names it may appear under, in order of preference.
#
# The first spelling of each field below is confirmed against the CSV written by
# ``ndpiReader -C`` from nDPI 6.0 (pipe-delimited, header starting ``#flow_id``,
# ``protocol`` as an IP protocol number, times in epoch seconds with millisecond
# decimals). nDPI 6.0 writes no category or risk column, so ``category`` and
# ``risk`` stay empty for its output. The other spellings are unconfirmed and
# kept for other releases.
_ALIASES: dict[str, tuple[str, ...]] = {
    "flow_id": ("flow_id", "id"),
    "transport": ("protocol", "proto", "l4_proto"),
    "first_seen": ("first_seen", "first_seen_ms", "first_seen_sec"),
    "last_seen": ("last_seen", "last_seen_ms", "last_seen_sec"),
    "client_ip": ("src_ip", "client_ip", "c_ip"),
    "client_port": ("src_port", "client_port", "c_port"),
    "server_ip": ("dst_ip", "server_ip", "s_ip"),
    "server_port": ("dst_port", "server_port", "s_port"),
    "app": ("ndpi_proto", "ndpi_protocol", "l7_proto", "application"),
    "category": ("category", "ndpi_category", "proto_category"),
    "server_name": ("server_name_sni", "host_server_name", "server_name", "sni", "server_info"),
    "c2s_packets": ("c_to_s_pkts", "src2dst_packets", "src2dst_pkts"),
    "c2s_bytes": ("c_to_s_bytes", "src2dst_bytes"),
    "s2c_packets": ("s_to_c_pkts", "dst2src_packets", "dst2src_pkts"),
    "s2c_bytes": ("s_to_c_bytes", "dst2src_bytes"),
    "risk": ("flow_risk", "risk", "risks", "ndpi_risk"),
}

_REQUIRED = ("client_ip", "server_ip", "app")

_TRANSPORT_NUMBERS = {"1": "ICMP", "6": "TCP", "17": "UDP", "58": "ICMPV6"}

# Epoch timestamps above this value are milliseconds, not seconds.
_MILLISECONDS_THRESHOLD = 1e11


@dataclass(frozen=True)
class Flow:
    """One bidirectional conversation, as classified by nDPI."""

    flow_id: str
    transport: str
    first_seen: float
    last_seen: float
    client_ip: str
    client_port: int
    server_ip: str
    server_port: int
    app: str
    category: str = ""
    server_name: str = ""
    c2s_packets: int = 0
    c2s_bytes: int = 0
    s2c_packets: int = 0
    s2c_bytes: int = 0
    risk: str = ""
    swapped: bool = field(default=False, compare=False)
    extra: dict[str, str] = field(default_factory=dict, compare=False, hash=False)

    @property
    def total_bytes(self) -> int:
        return self.c2s_bytes + self.s2c_bytes

    @property
    def total_packets(self) -> int:
        return self.c2s_packets + self.s2c_packets

    @property
    def duration(self) -> float:
        return max(0.0, self.last_seen - self.first_seen)

    @property
    def master(self) -> str:
        """The carrying protocol: ``TLS`` in ``TLS.YouTube``."""
        return self.app.split(".", 1)[0]

    @property
    def application(self) -> str:
        """The application: ``YouTube`` in ``TLS.YouTube``, or the protocol itself."""
        return self.app.rsplit(".", 1)[-1]

    @property
    def has_risk(self) -> bool:
        return self.risk.strip() not in ("", "0", "none", "None")


def _to_int(value: str) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _to_seconds(value: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number > _MILLISECONDS_THRESHOLD:
        number /= 1000.0
    return number


_WELL_KNOWN_PORTS = range(1, 1024)


def _is_private(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_private
    except ValueError:
        return False


def _looks_reversed(client_ip: str, client_port: int, server_ip: str, server_port: int) -> bool:
    """True when nDPI's client is probably the side that answered, not the one that called.

    nDPI calls whichever side sent the first packet it saw the client. A capture
    that starts partway through a connection can therefore see the server first.
    """
    client_well_known = client_port in _WELL_KNOWN_PORTS
    server_well_known = server_port in _WELL_KNOWN_PORTS
    if client_well_known != server_well_known and client_port and server_port:
        return client_well_known
    return not _is_private(client_ip) and _is_private(server_ip)


def _normalise_header(name: str) -> str:
    return name.strip().lstrip("#").strip().lower()


def _detect_delimiter(header_line: str) -> str:
    counts = {delimiter: header_line.count(delimiter) for delimiter in (",", "|", ";", "\t")}
    best = max(counts, key=lambda delimiter: counts[delimiter])
    return best if counts[best] > 0 else ","


def map_columns(header: list[str]) -> dict[str, str]:
    """Return which column each flow field will be read from, for this header."""
    available = {_normalise_header(name) for name in header}
    mapping: dict[str, str] = {}
    for field_name, candidates in _ALIASES.items():
        for candidate in candidates:
            if candidate in available:
                mapping[field_name] = candidate
                break
    return mapping


def parse_flows(lines: list[str]) -> list[Flow]:
    """Parse the lines of an ndpiReader flow CSV into flows."""
    lines = [line for line in lines if line.strip()]
    if not lines:
        raise FlowFormatError("the file is empty")

    delimiter = _detect_delimiter(lines[0])
    reader = csv.reader(lines, delimiter=delimiter)
    header = [_normalise_header(name) for name in next(reader)]
    mapping = map_columns(header)

    missing = [name for name in _REQUIRED if name not in mapping]
    if missing:
        wanted = ", ".join(" or ".join(_ALIASES[name][:2]) for name in missing)
        raise FlowFormatError(
            f"no column found for: {wanted}. "
            "This does not look like the flow CSV written by 'ndpiReader -C'."
        )

    used_columns = set(mapping.values())
    flows: list[Flow] = []
    for number, row in enumerate(reader, start=1):
        record = dict(zip(header, (cell.strip() for cell in row), strict=False))

        def get(name: str, record: dict[str, str] = record) -> str:
            column = mapping.get(name)
            return record.get(column, "") if column else ""

        client = (get("client_ip"), _to_int(get("client_port")))
        server = (get("server_ip"), _to_int(get("server_port")))
        c2s = (_to_int(get("c2s_packets")), _to_int(get("c2s_bytes")))
        s2c = (_to_int(get("s2c_packets")), _to_int(get("s2c_bytes")))
        swapped = _looks_reversed(*client, *server)
        if swapped:
            client, server, c2s, s2c = server, client, s2c, c2s

        transport = get("transport").upper()
        transport = _TRANSPORT_NUMBERS.get(transport, transport)
        first_seen = _to_seconds(get("first_seen"))
        last_seen = max(first_seen, _to_seconds(get("last_seen")))
        extra = {
            key: value
            for key, value in record.items()
            if key and key not in used_columns and value not in ("", "0", "0.0", "0.000")
        }
        flows.append(
            Flow(
                flow_id=get("flow_id") or str(number),
                transport=transport or "?",
                first_seen=first_seen,
                last_seen=last_seen,
                client_ip=client[0],
                client_port=client[1],
                server_ip=server[0],
                server_port=server[1],
                app=get("app") or "Unknown",
                category=get("category"),
                server_name=get("server_name"),
                c2s_packets=c2s[0],
                c2s_bytes=c2s[1],
                s2c_packets=s2c[0],
                s2c_bytes=s2c[1],
                risk=get("risk"),
                swapped=swapped,
                extra=extra,
            )
        )
    return flows


def load_flows(path: str | Path) -> list[Flow]:
    """Read an ndpiReader flow CSV from disk."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_flows(text.splitlines())
