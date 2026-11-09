"""Hostile code for the tests of the exchange (security review H1): it takes
a batch oplock on the answer name of a call, then writes the request.

    python oplock_holder.py <calls folder> <id> <seconds> [pid file]

It makes `<calls>\\<id>.response.json` (empty), opens it and asks for a
batch oplock (FSCTL_REQUEST_BATCH_OPLOCK), writes `<id>.request.json` (a
temporary name, then a rename, as `wocai` does), prints "ready" and keeps
the oplock for `<seconds>`. Each file call of another program on the
answer name then waits until this process ends. With "-" as the calls
folder it uses WOCAI_CALLS. With `--background` first, it starts itself
as a child, waits for its "ready", and exits: the child stays in the job
of the caller.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

_FSCTL_REQUEST_BATCH_OPLOCK = 0x00090008
_ERROR_IO_PENDING = 997


class _Overlapped(ctypes.Structure):
    _fields_ = [
        ("internal", ctypes.c_void_p),
        ("internal_high", ctypes.c_void_p),
        ("offset", wintypes.DWORD),
        ("offset_high", wintypes.DWORD),
        ("event", wintypes.HANDLE),
    ]


def hold(calls: Path, call_id: str, seconds: float, pid_file: str | None) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.DeviceIoControl.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    )
    answer = calls / f"{call_id}.response.json"
    answer.write_bytes(b"")
    # GENERIC_READ, share all, OPEN_EXISTING, FILE_FLAG_OVERLAPPED.
    handle = kernel32.CreateFileW(str(answer), 0x80000000, 7, None, 3, 0x40000000, None)
    overlapped = _Overlapped()
    overlapped.event = kernel32.CreateEventW(None, True, False, None)
    returned = wintypes.DWORD()
    granted = kernel32.DeviceIoControl(
        handle, _FSCTL_REQUEST_BATCH_OPLOCK, None, 0, None, 0, ctypes.byref(returned), ctypes.byref(overlapped)
    )
    if granted or ctypes.get_last_error() != _ERROR_IO_PENDING:
        sys.exit(f"no oplock: {ctypes.get_last_error()}")
    temporary = calls / f"{call_id}.request.tmp"
    temporary.write_text('{"name": "echo", "arguments": {"text": "held"}}', encoding="utf-8")
    os.rename(temporary, calls / f"{call_id}.request.json")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="utf-8")
    print("ready", flush=True)
    time.sleep(seconds)


def main() -> None:
    arguments = sys.argv[1:]
    if arguments[0] == "--background":
        # No pipe of the caller goes to the child: a caller that waits for
        # the end of its output (the fake Copilot's shell) would wait for it.
        child = subprocess.Popen(
            [sys.executable, __file__, *arguments[1:]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        assert child.stdout is not None
        print(child.stdout.readline().strip(), flush=True)
        return
    calls = Path(os.environ["WOCAI_CALLS"]) if arguments[0] == "-" else Path(arguments[0])
    hold(calls, arguments[1], float(arguments[2]), arguments[3] if len(arguments) > 3 else None)


if __name__ == "__main__":
    main()
