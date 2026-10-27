"""A directory junction for the tests of the link refusal (copilot-local
design §11). A junction needs no privilege on Windows, a symbolic link
does, so the tests make junctions."""

from __future__ import annotations

import subprocess
from pathlib import Path


def make_junction(link: Path, target: Path) -> None:
    """`link` becomes a junction to the folder `target`."""
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
