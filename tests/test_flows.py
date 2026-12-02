from pathlib import Path

import pytest

from flowreel.flows import FlowFormatError, load_flows, map_columns, parse_flows

DATA = Path(__file__).parent / "data"


def test_reads_every_flow(flows):
    assert len(flows) == 5
    assert [flow.flow_id for flow in flows] == ["1", "2", "3", "4", "5"]


def test_millisecond_timestamps_become_seconds(flows):
    dns = flows[0]
    assert dns.first_seen == pytest.approx(1764650000.0)
    assert dns.last_seen == pytest.approx(1764650000.04)
    assert flows[1].duration == pytest.approx(30.0)


def test_addresses_ports_and_counters(flows):
    video = flows[1]
    assert (video.client_ip, video.client_port) == ("192.0.2.10", 51001)
    assert (video.server_ip, video.server_port) == ("198.51.100.20", 443)
    assert video.transport == "TCP"
    assert video.c2s_bytes == 9000
    assert video.s2c_bytes == 1048576
    assert video.total_bytes == 1057576
    assert video.total_packets == 920


def test_application_is_split_from_carrying_protocol(flows):
    video = flows[1]
    assert video.app == "TLS.ExampleVideo"
    assert video.master == "TLS"
    assert video.application == "ExampleVideo"
    assert flows[0].master == flows[0].application == "DNS"


def test_risk_and_extra_columns(flows):
    http = flows[3]
    assert http.has_risk
    assert http.risk == "Clear-Text Credentials"
    assert not flows[0].has_risk
    assert flows[1].extra["tls_version"] == "TLSv1.3"
    assert "c_to_s_bytes" not in flows[1].extra


def test_old_column_names_and_numeric_protocols(old_csv):
    flows = load_flows(old_csv)
    assert [flow.transport for flow in flows] == ["UDP", "TCP"]
    assert flows[1].c2s_bytes == 1000
    assert flows[1].s2c_bytes == 50000
    assert flows[1].first_seen == pytest.approx(1700000002.0)
    assert flows[1].server_name == "media.example"


def test_other_delimiters_are_detected():
    flows = parse_flows(
        [
            "src_ip|dst_ip|ndpi_proto|c_to_s_bytes",
            "192.0.2.1|192.0.2.2|DNS|10",
        ]
    )
    assert flows[0].app == "DNS"
    assert flows[0].c2s_bytes == 10
    assert flows[0].flow_id == "1"


def test_short_rows_do_not_crash():
    flows = parse_flows(["src_ip,dst_ip,ndpi_proto,c_to_s_bytes", "192.0.2.1,192.0.2.2,DNS"])
    assert flows[0].c2s_bytes == 0


def test_rejects_files_that_are_not_flow_csv():
    with pytest.raises(FlowFormatError, match="does not look like"):
        parse_flows(["name,age", "a,1"])
    with pytest.raises(FlowFormatError, match="empty"):
        parse_flows([])


def test_map_columns_reports_what_is_read():
    mapping = map_columns(["#flow_id", "src_ip", "dst_ip", "ndpi_proto", "src2dst_bytes"])
    assert mapping["flow_id"] == "flow_id"
    assert mapping["c2s_bytes"] == "src2dst_bytes"
    assert "s2c_bytes" not in mapping


NDPI_6_0_HEADER = (DATA / "flows_ndpi_6_0.csv").read_text().splitlines()[0]


def test_real_ndpi_6_0_header_maps_every_field_it_writes():
    header = NDPI_6_0_HEADER.split("|")
    assert len(header) == 82
    assert map_columns(header) == {
        "flow_id": "flow_id",
        "transport": "protocol",
        "first_seen": "first_seen",
        "last_seen": "last_seen",
        "client_ip": "src_ip",
        "client_port": "src_port",
        "server_ip": "dst_ip",
        "server_port": "dst_port",
        "app": "ndpi_proto",
        "server_name": "server_name_sni",
        "c2s_packets": "c_to_s_pkts",
        "c2s_bytes": "c_to_s_bytes",
        "s2c_packets": "s_to_c_pkts",
        "s2c_bytes": "s_to_c_bytes",
    }


def test_real_ndpi_6_0_rows():
    flows = load_flows(DATA / "flows_ndpi_6_0.csv")
    assert [flow.flow_id for flow in flows] == ["1", "2", "3"]
    assert [flow.transport for flow in flows] == ["UDP", "TCP", "UDP"]

    http = flows[1]
    assert http.first_seen == pytest.approx(1436720942.530)
    assert http.duration == pytest.approx(0.091)
    assert (http.client_ip, http.client_port) == ("192.0.2.10", 51001)
    assert (http.server_ip, http.server_port) == ("198.51.100.20", 80)
    assert http.app == "HTTP.ExamplePhotos"
    assert http.server_name == "photos.example"
    assert (http.c2s_packets, http.c2s_bytes) == (37, 2702)
    assert (http.s2c_packets, http.s2c_bytes) == (38, 54537)
    assert http.extra["proto_stack"] == "HTTP.ExamplePhotos"
    assert http.extra["http_user_agent"] == "ExamplePhotos 1.0"

    # nDPI 6.0 writes no category or risk column.
    assert all(flow.category == "" and not flow.has_risk for flow in flows)


HEADER = (
    "src_ip,src_port,dst_ip,dst_port,ndpi_proto,c_to_s_pkts,c_to_s_bytes,s_to_c_pkts,s_to_c_bytes"
)


def _one(row: str):
    (flow,) = parse_flows([HEADER, row])
    return flow


def test_server_seen_first_is_turned_round():
    # The capture began mid-connection: nDPI saw the web server's packet first.
    flow = _one("198.51.100.20,80,192.0.2.10,40855,HTTP,30,36000,20,1500")
    assert flow.swapped
    assert (flow.client_ip, flow.client_port) == ("192.0.2.10", 40855)
    assert (flow.server_ip, flow.server_port) == ("198.51.100.20", 80)
    assert (flow.c2s_packets, flow.c2s_bytes) == (20, 1500)
    assert (flow.s2c_packets, flow.s2c_bytes) == (30, 36000)
    assert flow.total_bytes == 37500


def test_normal_flows_are_left_alone():
    flow = _one("192.0.2.10,51000,198.51.100.20,443,TLS,5,900,6,8000")
    assert not flow.swapped
    assert flow.client_port == 51000
    assert flow.c2s_bytes == 900


def test_ports_that_do_not_decide_are_left_alone():
    # Both high ports (Dropbox LAN sync) and both well-known ports (NTP).
    assert not _one("192.0.2.10,17500,192.0.2.255,17500,Dropbox,1,145,0,0").swapped
    assert not _one("192.0.2.10,123,203.0.113.30,123,NTP,1,90,1,90").swapped


def test_public_client_and_private_server_are_turned_round_when_ports_do_not_decide():
    flow = _one("8.8.8.8,0,10.0.0.5,0,ICMP,1,98,1,98")
    assert flow.swapped
    assert (flow.client_ip, flow.server_ip) == ("10.0.0.5", "8.8.8.8")


def test_real_ndpi_6_0_rows_are_not_turned_round():
    assert not any(flow.swapped for flow in load_flows(DATA / "flows_ndpi_6_0.csv"))
