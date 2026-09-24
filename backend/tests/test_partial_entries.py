"""BUG-014 (CR-005 delta 11): a handler that raises after Tx has written
leaves its writes on disk; the log must not lag disk, so `apply` records
them as a partial entry — and undoing it is the rollback."""

from __future__ import annotations

import errno
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.commands import FILE_HANDLERS, CreateProject, WriteFile
from wocai.store.history import LogFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    return store


def _write_then_raise(tx, cmd):
    tx.write_text(cmd.path, cmd.text)
    raise PathError("name_conflict", "pretend the second half failed")


async def test_a_handler_that_raises_after_writing_leaves_a_partial_entry(store, monkeypatch):
    monkeypatch.setitem(FILE_HANDLERS, WriteFile, _write_then_raise)
    events = []

    async def on_change(project_id, info):
        events.append(info)

    store.on_change = on_change
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert exc.value.code == "name_conflict"
    root = store.project_root("demo")
    assert (root / "files" / "a.md").read_text() == "two"  # the write happened
    entry = store.history("demo").entries[-1]
    assert entry.command == "WriteFile"
    assert entry.failed is not None and "pretend" in entry.failed
    assert entry.files[0].path == "files/a.md" and entry.reversible
    assert "failed after writing 1 change(s)" in entry.summary
    assert events[-1]["entry"]["id"] == entry.id  # history.changed was raised
    monkeypatch.undo()  # the real WriteFile handler is back for the undo
    await store.undo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "one"


async def test_a_handler_that_raises_before_writing_leaves_no_entry(store, monkeypatch):
    def raise_first(tx, cmd):
        raise PathError("invalid_name", "nothing written")

    monkeypatch.setitem(FILE_HANDLERS, WriteFile, raise_first)
    before = len(store.history("demo").entries)
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert len(store.history("demo").entries) == before


async def test_the_original_error_wins_when_the_log_append_fails(store, monkeypatch):
    monkeypatch.setitem(FILE_HANDLERS, WriteFile, _write_then_raise)

    def broken_append(self, entry):
        raise OSError("disk full")

    monkeypatch.setattr(LogFile, "append", broken_append)
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert exc.value.code == "name_conflict"


async def test_a_failure_names_files_by_their_project_relative_path(store, monkeypatch):
    """Security Mn1: an OSError's absolute container path never reaches the log."""
    root = store.project_root("demo")

    def write_then_os_error(tx, cmd):
        tx.write_text(cmd.path, cmd.text)
        raise OSError(errno.EACCES, "denied", str(root / "files" / "a.md"))

    monkeypatch.setitem(FILE_HANDLERS, WriteFile, write_then_os_error)
    with pytest.raises(OSError):
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    entry = store.history("demo").entries[-1]
    assert entry.failed == "PermissionError: denied (files/a.md)"
    assert str(root) not in entry.failed and str(root) not in entry.summary
