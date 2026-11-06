"""A directory junction for the tests of the link refusal (copilot-local
design §11). A junction needs no privilege on Windows, a symbolic link
does, so the tests make junctions. Also the 8.3 name of a path, the other
name that NTFS accepts for it, and a file that nothing else can open."""

from __future__ import annotations

import ctypes
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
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


@contextmanager
def held_exclusively(path: Path) -> Iterator[None]:
    """`path` stays open with share mode 0, so no other open of it succeeds,
    also not for a read. Python's `open` shares read and write, so it cannot
    do this."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    generic_read, open_existing, attribute_normal = 0x80000000, 3, 0x80
    handle = kernel32.CreateFileW(str(path), generic_read, 0, None, open_existing, attribute_normal, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        kernel32.CloseHandle(handle)
