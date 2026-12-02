import pytest

from flowreel.cli import main


def test_list_prints_every_flow(new_csv, capsys):
    assert main(["list", str(new_csv)]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("START")
    assert len(lines) == 6
    assert "192.0.2.10:51001" in lines[2]
    assert "TLS.ExampleVideo" in lines[2]
    assert lines[2].endswith("video.example")


def test_list_filter_sort_and_limit(new_csv, capsys):
    assert main(["list", str(new_csv), "-f", "proto:tcp", "--sort", "bytes", "--limit", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    assert "TLS.ExampleVideo" in lines[1]
    assert "HTTP" in lines[2]


def test_summary_totals_per_application(new_csv, capsys):
    assert main(["summary", str(new_csv)]) == 0
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert lines[1].startswith("TLS.ExampleVideo")
    assert "1.0 MB" in lines[1]
    assert lines[-1].startswith("5 flows")


def test_columns_shows_the_mapping(old_csv, capsys):
    assert main(["columns", str(old_csv)]) == 0
    out = capsys.readouterr().out
    assert "17 columns found" in out
    assert "c2s_bytes" in out and "src2dst_bytes" in out


def test_bad_filter_is_reported(new_csv, capsys):
    assert main(["list", str(new_csv), "-f", "colour:blue"]) == 1
    assert "unknown filter key" in capsys.readouterr().err


def test_missing_file_is_reported(tmp_path, capsys):
    assert main(["list", str(tmp_path / "nope.csv")]) == 1
    assert "file not found" in capsys.readouterr().err


def test_wrong_kind_of_csv_is_reported(tmp_path, capsys):
    path = tmp_path / "people.csv"
    path.write_text("name,age\nA,1\n")
    assert main(["list", str(path)]) == 1
    assert "does not look like" in capsys.readouterr().err


def test_replay_refuses_without_a_terminal(new_csv, capsys):
    assert main(["replay", str(new_csv)]) == 2
    assert "interactive terminal" in capsys.readouterr().err


def test_capture_without_ndpireader_explains_what_to_install(tmp_path, monkeypatch, capsys):
    capture = tmp_path / "sample.pcap"
    capture.write_bytes(b"\x00")
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("FLOWREEL_NDPIREADER", raising=False)
    assert main(["list", str(capture)]) == 1
    assert "ndpiReader was not found" in capsys.readouterr().err


@pytest.fixture
def empty_csv(tmp_path):
    # What ndpiReader writes for a capture with no packets: a header and no rows.
    path = tmp_path / "empty.csv"
    path.write_text("#flow_id|protocol|first_seen|last_seen|src_ip|dst_ip|ndpi_proto\n")
    return path


@pytest.mark.parametrize("command", ["summary", "list", "feed"])
def test_empty_capture_is_reported_the_same_way(command, empty_csv, capsys):
    assert main([command, str(empty_csv)]) == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == "The capture contains no flows."
    assert captured.out == ""


@pytest.mark.parametrize("command", ["summary", "list"])
def test_a_filter_matching_nothing_is_not_an_empty_capture(command, new_csv, capsys):
    assert main([command, str(new_csv), "-f", "app:nothing-matches"]) == 0
    assert "no flows" not in capsys.readouterr().err
