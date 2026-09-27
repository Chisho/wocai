"""The environment's files as the store reads them (Phase 8C)."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from wocai.store.commands import (
    Author,
    CreateProject,
    DeleteEnvironmentLog,
    ReconcileDiskChange,
    WriteEnvironmentLog,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author(kind="user", id="local")


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


@pytest.fixture
async def project(store: ProjectStore) -> str:
    await store.apply(CreateProject(name="demo"), USER)
    return "demo"


async def test_read_environment_reports_hashes_header_and_logs(store, project):
    root = store.project_root(project)
    in_text = "tinyprint\n"
    (root / "environment/requirements.in").write_text(in_text)
    in_sha = hashlib.sha256(in_text.encode()).hexdigest()
    pins = f"# wocai: requirements.in sha256={in_sha}\ntinyprint==2.0\n"
    (root / "environment/requirements.txt").write_text(pins)
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log",
                                          text=f"# wocai: sync ok in={in_sha} txt=x\nline\n"), USER)
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101600-update.log",
                                          text="# wocai: update failed in=- txt=-\nboom\n"), USER)
    env = store.read_environment(project)
    assert env.in_sha256 == in_sha
    assert env.txt_sha256 == hashlib.sha256(pins.encode()).hexdigest()
    assert env.txt_in_sha256 == in_sha
    assert [(log.name, log.mode, log.ok) for log in env.logs] == [
        ("20260927-101600-update.log", "update", False), ("20260927-101500-sync.log", "sync", True)]
    assert env.logs[0].path == "environment/logs/20260927-101600-update.log"


async def test_a_new_project_reads_its_default_requirements_and_no_pins(store, project):
    env = store.read_environment(project)
    default = b"numpy\npandas\nopenpyxl\npillow\npypdf\n"
    assert env.in_sha256 == hashlib.sha256(default).hexdigest()
    assert env.txt_sha256 is None and env.txt_in_sha256 is None and env.logs == []


async def test_a_missing_requirements_in_and_a_headerless_pins_file_read_as_none(store, project):
    root = store.project_root(project)
    (root / "environment/requirements.in").unlink()
    (root / "environment/requirements.txt").write_text("tinyprint==2.0\n")
    env = store.read_environment(project)
    assert env.in_sha256 is None and env.txt_in_sha256 is None and env.txt_sha256 is not None


async def test_a_log_whose_first_line_does_not_parse_is_listed_as_failed(store, project):
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-install.log", text="hello\n"), USER)
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-2-sync.log", text="# wocai: sync ok\n"), USER)
    assert [(log.name, log.mode, log.ok) for log in store.read_environment(project).logs] == [
        ("20260927-101500-2-sync.log", "sync", True), ("20260927-101500-install.log", "install", False)]


async def test_a_log_write_is_recorded_but_never_undoable(store, project):
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log", text="# wocai: sync ok in=- txt=-\n"), USER)
    entry = store.history(project).entries[-1]
    assert entry.command == "WriteEnvironmentLog" and not entry.reversible


async def test_a_log_name_outside_the_pattern_is_refused(store, project):
    for bad in ("../x.log", "notes.txt", "20260927-101500-sync.log/x"):
        with pytest.raises(PathError):
            await store.apply(WriteEnvironmentLog(project=project, name=bad, text=""), USER)
    assert not (store.project_root(project) / "environment/logs").exists()


async def test_a_log_name_that_exists_is_refused(store, project):
    name = "20260927-101500-sync.log"
    await store.apply(WriteEnvironmentLog(project=project, name=name, text="one\n"), USER)
    with pytest.raises(PathError) as info:
        await store.apply(WriteEnvironmentLog(project=project, name=name, text="two\n"), USER)
    assert info.value.code == "name_conflict"


async def test_delete_environment_log_removes_it(store, project):
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log", text="# wocai: sync ok in=- txt=-\n"), USER)
    await store.apply(DeleteEnvironmentLog(project=project, name="20260927-101500-sync.log"), USER)
    assert store.read_environment(project).logs == []
    entry = store.history(project).entries[-1]
    assert entry.command == "DeleteEnvironmentLog" and not entry.reversible


async def test_deleting_a_log_that_is_not_there_is_refused(store, project):
    with pytest.raises(PathError) as info:
        await store.apply(DeleteEnvironmentLog(project=project, name="20260927-101500-sync.log"), USER)
    assert info.value.code == "not_found"


async def test_the_scaffolds_requirements_in_is_mirrored_so_its_echo_is_no_edit(store, project):
    """The app wrote requirements.in when it made the project: the watcher's
    event for that write must not read as a disk edit."""
    assert "environment/requirements.in" in store.mirror(project).state
    before = len(store.history(project).entries)
    result = await store.apply(
        ReconcileDiskChange(project=project, paths=["environment/requirements.in"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert result.noop and len(store.history(project).entries) == before
