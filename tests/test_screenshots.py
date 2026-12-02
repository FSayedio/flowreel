"""The animated screenshot generator in scripts/make_screenshots.py."""

import importlib.util
import re
import sys
import xml.dom.minidom
from pathlib import Path

import pytest

pytest.importorskip("flowreel.tui")

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def shots():
    spec = importlib.util.spec_from_file_location(
        "make_screenshots", ROOT / "scripts/make_screenshots.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_screenshots"] = module
    spec.loader.exec_module(module)
    yield module
    del sys.modules["make_screenshots"]


@pytest.fixture(scope="module")
def written(shots, tmp_path_factory):
    out = tmp_path_factory.mktemp("shots")
    paths = list(shots.write_all(DATA / "flows_new.csv", out))
    return {path.stem: path.read_text() for path in paths}


def test_both_clips_are_written_as_valid_svg(written):
    assert set(written) == {"replay", "feed"}
    for text in written.values():
        root = xml.dom.minidom.parseString(text).documentElement
        assert root.tagName == "svg"
        assert root.getAttribute("role") == "img" and root.getAttribute("aria-label")


def test_clips_animate_and_respect_reduced_motion(written):
    for text in written.values():
        assert re.search(r"animation-duration:\d+(\.\d+)?s", text)
        assert "@keyframes k0" in text
        assert "@media (prefers-reduced-motion:reduce){.v{animation:none}}" in text
        # The still for reduced motion: some lines are marked to stay visible.
        assert ' s">' in text


def test_every_animated_line_has_its_keyframes(written):
    for text in written.values():
        used = set(re.findall(r'class="v (k\d+)', text))
        defined = set(re.findall(r"@keyframes (k\d+)", text))
        assert used and used <= defined


def test_replay_frames_tell_the_story(shots):
    from flowreel import tui
    from flowreel.flows import load_flows

    frames, still = shots.replay_frames(load_flows(DATA / "flows_new.csv"), "sample.csv")
    first, last = (tui.screen_text(frames[i].lines) for i in (0, -1))
    paused = tui.screen_text(frames[still].lines)
    assert "PAUSED" in first[0]
    assert "PAUSED" in paused[0] and any(line.startswith(" ▸") for line in paused)
    assert any(" / filter: app:tls█" in tui.screen_text(f.lines)[2] for f in frames)
    assert "filter: app:tls" in last[2]
    assert all(frame.seconds > 0 for frame in frames)


def test_feed_frames_append_one_table_after_another(shots):
    from flowreel.flows import load_flows

    frames = shots.feed_frames(load_flows(DATA / "flows_new.csv"), "sample.csv", every=10)
    heights = [len(frame.lines) for frame in frames]
    assert heights == sorted(heights) and len(set(heights)) == len(heights)
    titles = [sum(1 for line in f.lines if line and line[0][0] == "╭─ ") for f in frames]
    assert titles == list(range(len(frames)))


def test_clips_contain_no_local_paths(written):
    for text in written.values():
        assert "/Users/" not in text and "/home/" not in text and "\x1b" not in text
