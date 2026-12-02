"""Runs nDPI's ndpiReader on a capture and returns the flow CSV it writes.

flowreel does no packet inspection of its own. All classification is done by
nDPI (https://github.com/ntop/nDPI), which must be installed separately.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


class NdpiError(RuntimeError):
    """ndpiReader is missing, failed, or produced no output."""


def find_ndpireader() -> str:
    """Locate the ndpiReader program, honouring the FLOWREEL_NDPIREADER override."""
    override = os.environ.get("FLOWREEL_NDPIREADER")
    if override:
        if not Path(override).is_file():
            raise NdpiError(f"FLOWREEL_NDPIREADER points to '{override}', which does not exist")
        return override
    found = shutil.which("ndpiReader")
    if not found:
        raise NdpiError(
            "ndpiReader was not found on your PATH. Install nDPI, or set "
            "FLOWREEL_NDPIREADER to the full path of the ndpiReader program."
        )
    return found


def classify_capture(capture: str | Path, output_csv: str | Path, timeout: float = 600.0) -> Path:
    """Run ndpiReader over ``capture`` and write its per-flow CSV to ``output_csv``."""
    capture = Path(capture)
    output_csv = Path(output_csv)
    if not capture.is_file():
        raise NdpiError(f"capture file not found: {capture}")

    command = [find_ndpireader(), "-i", str(capture), "-C", str(output_csv)]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise NdpiError(f"ndpiReader did not finish within {timeout:.0f} seconds") from error

    if result.returncode != 0:
        detail = (result.stderr or "").strip().splitlines()[-1:] or ["no error message"]
        raise NdpiError(f"ndpiReader exited with status {result.returncode}: {detail[0]}")
    if not output_csv.is_file() or output_csv.stat().st_size == 0:
        raise NdpiError("ndpiReader ran but wrote no flow data. Is the capture empty?")
    return output_csv
