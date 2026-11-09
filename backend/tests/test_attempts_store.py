"""The attempt folders and the file side of the exchange (sandbox design
§4.1, §5.1): `wocai.store.attempts`."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import pytest

from tests.copilot_helpers import attempt_folders
from tests.junctions import held_exclusively, make_junction
from wocai.store import attempts as attempts_module
from wocai.store.attempts import REQUEST_MAX_BYTES, AttemptStore, CallsFolderRefused, RequestRefused

ID_A = "a" * 32
ID_B = "b" * 32


@pytest.fixture
def attempts(tmp_path: Path) -> AttemptStore:
    return AttemptStore(tmp_path / "config")


@pytest.fixture
def folder(attempts):
    made = attempts.make()
    yield made
    attempts.remove(made)


def request(folder, call_id: str, data: bytes = b'{"name": "echo", "arguments": {}}') -> Path:
    path = folder.calls / f"{call_id}.request.json"
    path.write_bytes(data)
    return path


def test_make_gives_a_new_folder_with_calls_taken_and_the_hold(attempts):
    first = attempts.make()
    second = attempts.make()
    try:
        assert first.path != second.path
        assert first.path.parent == attempts.root
        assert attempts.root.is_absolute()
        for made in (first, second):
            assert made.calls.is_dir() and made.taken.is_dir()
            assert (made.path / "held").is_file()
        assert attempt_folders(attempts) == sorted([first.path.name, second.path.name])
    finally:
        attempts.remove(first)
        attempts.remove(second)
    assert attempt_folders(attempts) == []


def test_make_tries_a_new_name_when_a_sweep_takes_the_new_folder(attempts, monkeypatch):
    """A sweep of a second app can remove the folder between its mkdir and
    the open of `held`: the open then fails with "access denied" (a delete
    waits) or "not found", and `make` tries a new name."""
    real_open = open
    failures = [PermissionError(13, "Access is denied"), FileNotFoundError(2, "No such file")]

    def flaky_open(path, mode="r", *args, **kwargs):
        if Path(path).name == "held" and failures:
            raise failures.pop(0)
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(attempts_module, "open", flaky_open, raising=False)
    made = attempts.make()
    try:
        assert failures == []
        assert made.calls.is_dir() and (made.path / "held").is_file()
    finally:
        attempts.remove(made)


def test_make_refuses_an_attempts_folder_that_is_a_junction(attempts, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    attempts.root.parent.mkdir()
    make_junction(attempts.root, target)
    with pytest.raises(OSError):
        attempts.make()
    assert list(target.iterdir()) == []


def test_remove_is_a_log_line_when_a_file_stays_held(attempts, monkeypatch, caplog):
    monkeypatch.setattr(attempts_module, "_REMOVE_DELAY_S", 0)
    made = attempts.make()
    held = open(made.calls / "held-by-another-program.txt", "w")
    try:
        with caplog.at_level(logging.WARNING, logger="wocai.store.attempts"):
            attempts.remove(made)
        assert made.path.exists()
        assert "stays" in caplog.text
    finally:
        held.close()
    attempts.remove(made)
    assert not made.path.exists()


def test_the_sweep_removes_old_folders_and_skips_a_folder_in_use(attempts, tmp_path):
    live = attempts.make()
    old = attempts.make()
    old.close()  # a crash: the app that made it is gone
    (old.calls / "x.request.json").write_text("{}", encoding="utf-8")
    swept_before = attempts.root / f"{'c' * 16}.0123abcd.gone"
    (swept_before / "calls").mkdir(parents=True)
    (attempts.root / "notes").mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    make_junction(attempts.root / ("d" * 16), target)
    try:
        assert attempts.sweep() == 2
        assert attempt_folders(attempts) == sorted([live.path.name, "notes", "d" * 16])
        # The folder of the attempt that lives still works.
        assert live.calls.is_dir() and live.taken.is_dir()
        assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        attempts.remove(live)


def test_the_sweep_of_no_folder_is_nothing(attempts):
    assert attempts.sweep() == 0


def test_tools_json_stays_open_so_calls_cannot_become_a_junction(attempts, folder, tmp_path):
    """M1: with tools.json open in the app, it cannot be deleted or renamed,
    so `calls` is never empty, and Windows refuses to make it a junction.
    `wocai` can still read the file."""
    attempts.write_tools(folder, '[{"name": "echo"}]')
    tools = folder.calls / "tools.json"
    for change in (lambda: os.remove(tools), lambda: os.rename(tools, folder.calls / "x.json")):
        with pytest.raises(PermissionError):
            change()
    assert json.loads(tools.read_text(encoding="utf-8")) == [{"name": "echo"}]
    target = tmp_path / "target"
    target.mkdir()
    with pytest.raises(OSError):
        _set_mount_point(folder.calls, target)
    assert list(target.iterdir()) == []


def test_no_answer_goes_through_a_calls_folder_that_is_a_link(attempts, folder, tmp_path):
    """M1: each move into or out of `calls` checks that it is a plain
    folder."""
    request(folder, ID_A)
    assert attempts.take(folder, ID_A) == "taken"
    target = tmp_path / "target"
    target.mkdir()
    os.rmdir(folder.calls)
    make_junction(folder.calls, target)
    (target / f"{ID_B}.request.json").write_text("{}", encoding="utf-8")
    with pytest.raises(CallsFolderRefused):
        attempts.answer(folder, ID_A, "{}")
    with pytest.raises(CallsFolderRefused):
        attempts.pending(folder, 10, ())
    with pytest.raises(CallsFolderRefused):
        attempts.take(folder, ID_B)
    assert sorted(path.name for path in target.iterdir()) == [f"{ID_B}.request.json"]
    os.rmdir(folder.calls)  # the junction only


def test_pending_gives_only_regular_files_with_a_request_name(attempts, folder, tmp_path):
    request(folder, ID_A)
    (folder.calls / f"{ID_B}.request.json").mkdir()
    target = tmp_path / "target"
    target.mkdir()
    make_junction(folder.calls / f"{'c' * 32}.request.json", target)
    (folder.calls / f"{'d' * 32}.request.tmp").write_text("{}", encoding="utf-8")
    (folder.calls / f"{'E' * 32}.request.json").write_text("{}", encoding="utf-8")
    (folder.calls / "tools.json").write_text("[]", encoding="utf-8")
    assert attempts.pending(folder, 10, ()) == [ID_A]


def test_pending_gives_at_most_the_limit_and_skips_the_ids_seen(attempts, folder):
    """S1: an id that was seen, and an entry that is dropped, do not count
    toward the limit, so they cannot starve a new request."""
    for digit in "0123456789":
        request(folder, digit * 32)
    assert len(attempts.pending(folder, 3, ())) == 3
    for name in ("1" * 32, "2" * 32):
        (folder.calls / f"{name}x.request.json").mkdir()
    seen = {digit * 32 for digit in "012345678"}
    assert attempts.pending(folder, 1, seen) == ["9" * 32]


def test_take_moves_a_request_one_time(attempts, folder):
    request(folder, ID_A)
    assert attempts.take(folder, ID_A) == "taken"
    assert attempts.take(folder, ID_A) == "refused"
    assert (folder.taken / f"{ID_A}.request.json").is_file()
    # A replay of the same name is never taken: the name was used.
    request(folder, ID_A)
    assert attempts.take(folder, ID_A) == "refused"
    assert (folder.calls / f"{ID_A}.request.json").is_file()


def test_take_of_a_held_request_is_held(attempts, folder):
    path = request(folder, ID_A)
    with held_exclusively(path):
        assert attempts.take(folder, ID_A) == "held"
    assert attempts.take(folder, ID_A) == "taken"


def test_take_refuses_a_name_that_is_not_an_id(attempts, folder):
    with pytest.raises(ValueError):
        attempts.take(folder, "..\\..\\x")


def test_read_request_reads_to_the_cap_only(attempts, folder):
    request(folder, ID_A, b" " * REQUEST_MAX_BYTES)
    request(folder, ID_B, b" " * (REQUEST_MAX_BYTES + 1))
    for call_id in (ID_A, ID_B):
        assert attempts.take(folder, call_id) == "taken"
    assert len(attempts.read_request(folder, ID_A)) == REQUEST_MAX_BYTES
    with pytest.raises(RequestRefused, match="larger than 32 MiB"):
        attempts.read_request(folder, ID_B)


def test_read_request_refuses_a_hard_link(attempts, folder, tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_text('{"name": "echo", "arguments": {"text": "secret"}}', encoding="utf-8")
    os.link(secret, folder.calls / f"{ID_A}.request.json")
    assert attempts.take(folder, ID_A) == "taken"
    with pytest.raises(RequestRefused, match="not a plain file"):
        attempts.read_request(folder, ID_A)
    assert "secret" in secret.read_text(encoding="utf-8")


def test_an_answer_goes_into_calls_and_a_gone_folder_is_accepted(attempts):
    made = attempts.make()
    attempts.answer(made, ID_A, json.dumps({"outcome": "done", "content": "ş"}))
    answer = made.calls / f"{ID_A}.response.json"
    assert json.loads(answer.read_text(encoding="utf-8")) == {"outcome": "done", "content": "ş"}
    assert list(made.taken.iterdir()) == []
    attempts.remove(made)
    attempts.answer(made, ID_B, "{}")  # no error: nobody waits for it


def test_an_answer_that_is_held_for_a_moment_is_tried_again(attempts, folder):
    """Rule 6: a virus scanner can hold the staged answer for a moment."""
    staged = folder.taken / f"{ID_A}.response.json"
    staged.write_text("old", encoding="utf-8")
    opened = threading.Event()

    def hold_for_a_moment() -> None:
        with held_exclusively(staged):
            opened.set()
            time.sleep(0.15)

    holder = threading.Thread(target=hold_for_a_moment)
    holder.start()
    assert opened.wait(5)
    attempts.answer(folder, ID_A, '{"outcome": "done", "content": "late"}')
    holder.join()
    assert json.loads((folder.calls / f"{ID_A}.response.json").read_text(encoding="utf-8"))["content"] == "late"


def test_an_answer_that_stays_held_raises_after_three_tries(attempts, folder):
    staged = folder.taken / f"{ID_A}.response.json"
    staged.write_text("old", encoding="utf-8")
    started = time.monotonic()
    with held_exclusively(staged), pytest.raises(PermissionError):
        attempts.answer(folder, ID_A, "{}")
    assert 0.15 <= time.monotonic() - started < 2


def _set_mount_point(folder: Path, target: Path) -> None:
    """Make `folder` a junction to `target` in place, as code that can write
    in its parent can (FSCTL_SET_REPARSE_POINT). Raises OSError when Windows
    refuses."""
    import ctypes
    import struct
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    kernel32.DeviceIoControl.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    )
    substitute = ("\\??\\" + str(target)).encode("utf-16-le")
    printed = str(target).encode("utf-16-le")
    data = struct.pack("<HHHH", 0, len(substitute), len(substitute) + 2, len(printed))
    data += substitute + b"\0\0" + printed + b"\0\0"
    buffer = struct.pack("<IHH", 0xA0000003, len(data), 0) + data
    # FILE_WRITE_ATTRIBUTES, share all, OPEN_EXISTING, backup semantics and
    # open the reparse point.
    handle = kernel32.CreateFileW(str(folder), 0x100, 7, None, 3, 0x02200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        returned = wintypes.DWORD()
        if not kernel32.DeviceIoControl(handle, 0x900A4, buffer, len(buffer), None, 0, ctypes.byref(returned), None):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel32.CloseHandle(handle)
