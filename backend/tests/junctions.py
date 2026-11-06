"""A directory junction for the tests of the link refusal (copilot-local
design §11). A junction needs no privilege on Windows, a symbolic link
does, so the tests make junctions. Also the 8.3 name of a path, the other
name that NTFS accepts for it."""

from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path


def make_junction(link: Path, target: Path) -> None:
    """`link` becomes a junction to the folder `target`."""
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def short_name(path: Path) -> str | None:
    """The 8.3 name of `path`, or None when this volume makes no such name."""
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer)):
        return None
    name = Path(buffer.value).name
    return None if name == path.name else name
