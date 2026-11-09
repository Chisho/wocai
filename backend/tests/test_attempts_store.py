"""The attempt folders and the file side of the exchange (sandbox design
§4.1, §5.1): `wocai.store.attempts`."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest

from tests.junctions import make_junction
from wocai.store import attempts as attempts_module
from wocai.store.attempts import REQUEST_MAX_BYTES, AttemptStore, RequestRefused

ID_A = "a" * 32
ID_B = "b" * 32


@pytest.fixture
def attempts(tmp_path: Path) -> AttemptStore:
    return AttemptStore(tmp_path / "config")


def request(folder, call_id: str, data: bytes = b'{"name": "echo", "arguments": {}}') -> Path:
    path = folder.calls / f"{call_id}.request.json"
    path.write_bytes(data)
    return path


async def test_make_gives_a_new_folder_with_calls_taken_and_the_hold(attempts):
    first = attempts.make()
    second = attempts.make()
    try:
        assert first.path != second.path
        assert first.path.parent == attempts.root
        assert attempts.root.is_absolute()
        for folder in (first, second):
            assert folder.calls.is_dir() and folder.taken.is_dir()
            assert (folder.path / "held").is_file()
        assert sorted(attempts.folders()) == sorted([first.path.name, second.path.name])
    finally:
        await attempts.remove(first)
        await attempts.remove(second)
    assert attempts.folders() == []


async def test_make_refuses_an_attempts_folder_that_is_a_junction(attempts, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    attempts.root.parent.mkdir()
    make_junction(attempts.root, target)
    with pytest.raises(OSError):
        attempts.make()
    assert list(target.iterdir()) == []


async def test_remove_is_a_log_line_when_a_file_stays_held(attempts, monkeypatch, caplog):
    monkeypatch.setattr(attempts_module, "_REMOVE_DELAY_S", 0)
    folder = attempts.make()
    held = open(folder.calls / "held-by-another-program.txt", "w")
    try:
        with caplog.at_level(logging.WARNING, logger="wocai.store.attempts"):
            await attempts.remove(folder)
        assert folder.path.exists()
        assert "stays" in caplog.text
    finally:
        held.close()
    await attempts.remove(folder)
    assert not folder.path.exists()


async def test_the_sweep_removes_old_folders_and_skips_a_folder_in_use(attempts, tmp_path):
    live = attempts.make()
    old = attempts.make()
    old.hold.close()  # a crash: the app that made it is gone
    (old.calls / "x.request.json").write_text("{}", encoding="utf-8")
    swept_before = attempts.root / f"{'c' * 16}.0123abcd.gone"
    (swept_before / "calls").mkdir(parents=True)
    other = attempts.root / "notes"
    other.mkdir()
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")
    make_junction(attempts.root / ("d" * 16), target)
    try:
        assert attempts.sweep() == 2
        assert sorted(attempts.folders()) == sorted([live.path.name, "notes", "d" * 16])
        # The folder of the attempt that lives still works.
        assert live.calls.is_dir() and live.taken.is_dir()
        assert (target / "keep.txt").read_text(encoding="utf-8") == "keep"
    finally:
        await attempts.remove(live)


def test_the_sweep_of_no_folder_is_nothing(attempts):
    assert attempts.sweep() == 0


async def test_pending_takes_only_regular_files_with_a_request_name(attempts, tmp_path):
    folder = attempts.make()
    try:
        request(folder, ID_A)
        (folder.calls / f"{ID_B}.request.json").mkdir()
        target = tmp_path / "target"
        target.mkdir()
        make_junction(folder.calls / f"{'c' * 32}.request.json", target)
        (folder.calls / f"{'d' * 32}.request.tmp").write_text("{}", encoding="utf-8")
        (folder.calls / f"{'E' * 32}.request.json").write_text("{}", encoding="utf-8")
        (folder.calls / "tools.json").write_text("[]", encoding="utf-8")
        assert attempts.pending(folder, limit=10) == [ID_A]
    finally:
        await attempts.remove(folder)


async def test_pending_gives_at_most_the_limit(attempts):
    folder = attempts.make()
    try:
        for digit in "0123456789":
            request(folder, digit * 32)
        assert len(attempts.pending(folder, limit=3)) == 3
    finally:
        await attempts.remove(folder)


async def test_take_moves_a_request_one_time(attempts):
    folder = attempts.make()
    try:
        request(folder, ID_A)
        assert attempts.take(folder, ID_A)
        assert not attempts.take(folder, ID_A)
        assert (folder.taken / f"{ID_A}.request.json").is_file()
        # A replay of the same name is never taken: the name was used.
        request(folder, ID_A)
        assert not attempts.take(folder, ID_A)
        assert (folder.calls / f"{ID_A}.request.json").is_file()
    finally:
        await attempts.remove(folder)


async def test_take_refuses_a_name_that_is_not_an_id(attempts):
    folder = attempts.make()
    try:
        with pytest.raises(ValueError):
            attempts.take(folder, "..\\..\\x")
    finally:
        await attempts.remove(folder)


async def test_read_request_reads_to_the_cap_only(attempts):
    folder = attempts.make()
    try:
        request(folder, ID_A, b" " * REQUEST_MAX_BYTES)
        request(folder, ID_B, b" " * (REQUEST_MAX_BYTES + 1))
        for call_id in (ID_A, ID_B):
            assert attempts.take(folder, call_id)
        assert len(attempts.read_request(folder, ID_A)) == REQUEST_MAX_BYTES
        with pytest.raises(RequestRefused, match="larger than 32 MiB"):
            attempts.read_request(folder, ID_B)
    finally:
        await attempts.remove(folder)


async def test_read_request_refuses_a_hard_link(attempts, tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_text('{"name": "echo", "arguments": {"text": "secret"}}', encoding="utf-8")
    folder = attempts.make()
    try:
        os.link(secret, folder.calls / f"{ID_A}.request.json")
        assert attempts.take(folder, ID_A)
        with pytest.raises(RequestRefused, match="not a plain file"):
            attempts.read_request(folder, ID_A)
    finally:
        await attempts.remove(folder)
    assert "secret" in secret.read_text(encoding="utf-8")


async def test_an_answer_goes_into_calls_and_a_gone_folder_is_accepted(attempts):
    folder = attempts.make()
    attempts.answer(folder, ID_A, json.dumps({"outcome": "done", "content": "ş"}))
    answer = folder.calls / f"{ID_A}.response.json"
    assert json.loads(answer.read_text(encoding="utf-8")) == {"outcome": "done", "content": "ş"}
    assert list(folder.taken.iterdir()) == []
    await attempts.remove(folder)
    attempts.answer(folder, ID_B, "{}")  # no error: nobody waits for it
