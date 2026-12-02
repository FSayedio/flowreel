import pytest

from flowreel.filters import FilterError, compile_filter


def ids(flows, text):
    predicate = compile_filter(text)
    return [flow.flow_id for flow in flows if predicate(flow)]


def test_empty_filter_matches_everything(flows):
    assert ids(flows, "") == ["1", "2", "3", "4", "5"]


def test_bare_word_searches_all_text_fields(flows):
    assert ids(flows, "video") == ["1", "2"]
    assert ids(flows, "QUIC") == ["3"]
    assert ids(flows, "198.51.100.20") == ["2", "5"]


def test_key_restricts_the_field(flows):
    assert ids(flows, "app:tls") == ["2", "5"]
    assert ids(flows, "host:video") == ["1", "2"]
    assert ids(flows, "proto:udp") == ["1", "3"]
    assert ids(flows, "port:80") == ["4"]
    assert ids(flows, "ip:192.0.2.11") == ["4", "5"]


def test_ip_key_is_an_exact_match(flows):
    assert ids(flows, "ip:192.0.2.1") == ["1"]


def test_terms_are_combined_and_negated(flows):
    assert ids(flows, "ip:192.0.2.10 !app:dns") == ["2", "3"]
    assert ids(flows, "proto:tcp !port:443") == ["4"]


def test_risk(flows):
    assert ids(flows, "risk:yes") == ["4"]
    assert ids(flows, "risk:no") == ["1", "2", "3", "5"]
    assert ids(flows, "risk:credentials") == ["4"]


def test_ipv6_text_is_not_mistaken_for_a_key(flows):
    assert ids(flows, "2001:db8::1") == []


@pytest.mark.parametrize("text", ["colour:blue", "app:", "!", "port:http"])
def test_invalid_filters_are_rejected(text):
    with pytest.raises(FilterError):
        compile_filter(text)
