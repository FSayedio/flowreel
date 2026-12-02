"""Text formatting shared by the terminal interface and the plain commands."""

from __future__ import annotations


def human_bytes(count: int) -> str:
    """1536 -> '1.5 KB'."""
    value = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def clock(seconds: float) -> str:
    """Offset into the capture: 83.4 -> '01:23.4', 3723 -> '1:02:03.0'."""
    seconds = max(0.0, seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{int(hours)}:{int(minutes):02d}:{secs:04.1f}"
    return f"{int(minutes):02d}:{secs:04.1f}"


def age(seconds: float) -> str:
    """Whole seconds, or whole days once that passes 99999: 30.7 -> '30', 132075369 -> '1528d'."""
    whole = int(max(0.0, seconds))
    return str(whole) if whole < 100000 else f"{whole // 86400}d"


def span(seconds: float) -> str:
    """A length of time in its two largest units: 31.4 -> '31 s', 132075301 -> '4 years 69 days'."""
    remaining = int(round(max(0.0, seconds)))
    units = (("year", 365 * 86400), ("day", 86400), ("h", 3600), ("min", 60), ("s", 1))
    parts: list[str] = []
    for name, size in units:
        amount, remaining = divmod(remaining, size)
        if amount or parts:
            if amount:
                plural = "s" if amount != 1 and name in ("year", "day") else ""
                parts.append(f"{amount} {name}{plural}")
            if len(parts) == 2 or (parts and amount == 0):
                break
    return " ".join(parts) or "0 s"


def fit(text: str, width: int) -> str:
    """Pad or cut ``text`` to exactly ``width`` characters."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text.ljust(width)
    if width <= 1:
        return text[:width]
    return text[: width - 1] + "~"


def endpoint(ip: str, port: int) -> str:
    if not port:
        return ip
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
