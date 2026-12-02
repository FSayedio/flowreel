"""A small filter language for flows.

A filter is a list of terms separated by spaces, and a flow must satisfy all of
them. A bare word matches anywhere in the flow's application, category, server
name or addresses. ``key:value`` restricts the match to one field. A leading
``!`` negates a term.

    youtube                 anything mentioning youtube
    app:tls proto:tcp       TLS flows over TCP
    ip:192.0.2.10 !app:dns  everything that host did except DNS
    risk:yes                flows nDPI attached a risk to
"""

from __future__ import annotations

from collections.abc import Callable

from flowreel.flows import Flow

Predicate = Callable[[Flow], bool]


class FilterError(ValueError):
    """The filter text could not be understood."""


def _contains(needle: str, haystack: str) -> bool:
    return needle in haystack.lower()


def _match_any(value: str) -> Predicate:
    return lambda flow: any(
        _contains(value, text)
        for text in (flow.app, flow.category, flow.server_name, flow.client_ip, flow.server_ip)
    )


def _match_risk(value: str) -> Predicate:
    if value in ("yes", "y", "true", "1"):
        return lambda flow: flow.has_risk
    if value in ("no", "n", "false", "0"):
        return lambda flow: not flow.has_risk
    return lambda flow: _contains(value, flow.risk)


def _match_port(value: str) -> Predicate:
    if not value.isdigit():
        raise FilterError(f"port must be a number, got '{value}'")
    port = int(value)
    return lambda flow: port in (flow.client_port, flow.server_port)


_KEYS: dict[str, Callable[[str], Predicate]] = {
    "app": lambda value: lambda flow: _contains(value, flow.app),
    "cat": lambda value: lambda flow: _contains(value, flow.category),
    "host": lambda value: lambda flow: _contains(value, flow.server_name),
    "ip": lambda value: lambda flow: value in (flow.client_ip.lower(), flow.server_ip.lower()),
    "port": _match_port,
    "proto": lambda value: lambda flow: flow.transport.lower() == value,
    "risk": _match_risk,
}


def _compile_term(term: str) -> Predicate:
    negate = term.startswith("!")
    if negate:
        term = term[1:]
    if not term:
        raise FilterError("'!' must be followed by something to exclude")

    key, separator, value = term.partition(":")
    if separator and key.lower() in _KEYS:
        if not value:
            raise FilterError(f"'{key}:' needs a value")
        predicate = _KEYS[key.lower()](value.lower())
    elif separator and key.isalpha():
        known = ", ".join(sorted(_KEYS))
        raise FilterError(f"unknown filter key '{key}'. Known keys: {known}")
    else:
        predicate = _match_any(term.lower())

    if negate:
        return lambda flow: not predicate(flow)
    return predicate


def compile_filter(text: str) -> Predicate:
    """Turn filter text into a function that says whether a flow matches."""
    predicates = [_compile_term(term) for term in text.split()]
    return lambda flow: all(predicate(flow) for predicate in predicates)
