"""Tests for the ndpiReader wrapper, using a stand-in program.

The real ndpiReader is not available in CI, so these tests check how flowreel
calls it and handles its results, not what nDPI itself detects.
"""

import shutil
import stat
import sys

import pytest

from flowreel.cli import main
from flowreel.ndpi import NdpiError, classify_capture, find_ndpireader

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="uses a shell script stand-in")


def _fake_reader(tmp_path, body: str):
    script = tmp_path / "ndpiReader"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


@pytest.fixture
def capture(tmp_path):
    path = tmp_path / "sample.pcap"
    path.write_bytes(b"\x00")
    return path


def test_runs_reader_with_capture_and_csv_arguments(tmp_path, capture, new_csv, monkeypatch):
    # The stand-in checks its arguments, then copies a fixture to the -C path.
    script = _fake_reader(
        tmp_path,
        f'[ "$1" = "-i" ] && [ "$3" = "-C" ] || exit 9\ncp "{new_csv}" "$4"\n',
    )
    monkeypatch.setenv("FLOWREEL_NDPIREADER", str(script))
    output = classify_capture(capture, tmp_path / "out.csv")
    assert output.read_text() == new_csv.read_text()


def test_capture_is_classified_end_to_end(tmp_path, capture, new_csv, monkeypatch, capsys):
    script = _fake_reader(tmp_path, f'cp "{new_csv}" "$4"\n')
    monkeypatch.setenv("FLOWREEL_NDPIREADER", str(script))
    assert main(["summary", str(capture)]) == 0
    assert "TLS.ExampleVideo" in capsys.readouterr().out


def test_reader_failure_is_reported(tmp_path, capture, monkeypatch):
    script = _fake_reader(tmp_path, 'echo "bad capture" >&2\nexit 3\n')
    monkeypatch.setenv("FLOWREEL_NDPIREADER", str(script))
    with pytest.raises(NdpiError, match="status 3: bad capture"):
        classify_capture(capture, tmp_path / "out.csv")


def test_reader_writing_nothing_is_reported(tmp_path, capture, monkeypatch):
    script = _fake_reader(tmp_path, "exit 0\n")
    monkeypatch.setenv("FLOWREEL_NDPIREADER", str(script))
    with pytest.raises(NdpiError, match="wrote no flow data"):
        classify_capture(capture, tmp_path / "out.csv")


def test_missing_capture_is_reported(tmp_path):
    with pytest.raises(NdpiError, match="capture file not found"):
        classify_capture(tmp_path / "nope.pcap", tmp_path / "out.csv")


def test_override_must_exist(tmp_path, monkeypatch):
    monkeypatch.setenv("FLOWREEL_NDPIREADER", str(tmp_path / "missing"))
    with pytest.raises(NdpiError, match="does not exist"):
        find_ndpireader()


def test_reader_is_found_on_path(tmp_path, monkeypatch):
    script = _fake_reader(tmp_path, "exit 0\n")
    monkeypatch.delenv("FLOWREEL_NDPIREADER", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert find_ndpireader() == shutil.which("ndpiReader") == str(script)
