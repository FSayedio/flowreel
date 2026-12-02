"""Starts the real interface in a pseudo-terminal and drives it with keys."""

import contextlib
import os
import select
import sys
import time

import pytest

pty = pytest.importorskip("pty")

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")


def _read_until(descriptor: int, wanted: bytes, timeout: float = 10.0) -> bytes:
    seen = b""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready, _, _ = select.select([descriptor], [], [], 0.2)
        if not ready:
            continue
        try:
            chunk = os.read(descriptor, 65536)
        except OSError:
            break
        if not chunk:
            break
        seen += chunk
        if wanted in seen:
            break
    return seen


def test_interface_starts_responds_and_quits(new_csv):
    environment = dict(os.environ, TERM="xterm", LINES="30", COLUMNS="120")
    source_root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    environment["PYTHONPATH"] = source_root + os.pathsep + environment.get("PYTHONPATH", "")

    process_id, descriptor = pty.fork()
    if process_id == 0:
        os.execvpe(
            sys.executable,
            [sys.executable, "-m", "flowreel", "replay", str(new_csv)],
            environment,
        )

    try:
        screen = _read_until(descriptor, b"DNS")
        assert b"flowreel" in screen
        assert b"PAUSE" in screen
        assert b"DNS" in screen

        os.write(descriptor, b"G")
        screen = _read_until(descriptor, b"TLS.ExampleVideo")
        assert b"TLS.ExampleVideo" in screen

        os.write(descriptor, b"/app:quic\n")
        # Colour codes can sit between "filter:" and the filter text.
        screen = _read_until(descriptor, b"app:quic")
        assert b"app:quic" in screen

        os.write(descriptor, b"q")
        deadline = time.monotonic() + 10
        status = None
        while time.monotonic() < deadline:
            finished, status = os.waitpid(process_id, os.WNOHANG)
            if finished:
                break
            _read_until(descriptor, b"\x00never", timeout=0.2)
        else:
            pytest.fail("the interface did not quit after 'q'")
        assert os.waitstatus_to_exitcode(status) == 0
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(process_id, 9)
        os.close(descriptor)
