"""Security C1 (Phase 8B final review): the store checks a path and then
opens it. A script in the worker controls the project folders at the same
time, so it can put a symlink on the path between the check and the open.
Every store read and write of a project path walks the path with O_NOFOLLOW
from the project folder, so a symlink at any component fails closed.

The race is made deterministic here: the check step (`resolve_in_project`
in the caller's module) is wrapped so that, once it has passed, the folder
on the path is swapped for a symlink to a "config" folder that holds a
`models.json` with a key."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from wocai.store import paths as paths_module
from wocai.store.author import Author
from wocai.store.commands import CreateProject, ReconcileDiskChange, WriteFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

pytestmark = pytest.mark.skipif(os.name != "posix", reason="symlinks need a privilege on Windows")

USER = Author()
DISK = Author(kind="disk_edit", id="watcher")
FAKE_KEY = b"sk-FAKE-0123456789abcdefghij"
CONFIG_TEXT = b'{"models": [{"label": "m", "api_key": "' + FAKE_KEY + b'"}]}'


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    config = tmp_path / "config"
    config.mkdir()
    (config / "models.json").write_bytes(CONFIG_TEXT)
    store = ProjectStore(projects_root=projects)
    await store.apply(CreateProject(name="demo"), USER)
    root = projects / "demo"
    (root / "files" / "sub").mkdir()
    (root / "files" / "sub" / "models.json").write_bytes(b'{"decoy": true}')
    return store, root, config


def swap_after_check(monkeypatch, module, folder: Path, config: Path) -> None:
    """Wrap `module.resolve_in_project`: after the real check passes, the
    folder is replaced by a symlink to `config` — the attack's winning order."""
    real = paths_module.resolve_in_project

    def check_then_swap(root, relpath):
        resolved = real(root, relpath)
        if not folder.is_symlink():
            folder.rename(folder.with_name(folder.name + "-real"))
            folder.symlink_to(config, target_is_directory=True)
        return resolved

    monkeypatch.setattr(module, "resolve_in_project", check_then_swap)


def no_byte_of_the_key_is_stored(root: Path) -> None:
    for file in (root / "history").rglob("*"):
        if file.is_file() and not file.is_symlink():
            assert FAKE_KEY not in file.read_bytes(), f"the key landed in {file}"


def config_is_untouched(config: Path) -> None:
    assert sorted(p.name for p in config.iterdir()) == ["models.json"]
    assert (config / "models.json").read_bytes() == CONFIG_TEXT


async def test_a_read_that_loses_the_race_fails_closed_and_returns_no_byte(world, monkeypatch):
    import wocai.store.store as store_module

    store, root, config = world
    swap_after_check(monkeypatch, store_module, root / "files" / "sub", config)
    with pytest.raises(PathError) as exc:
        store.read_file("demo", "files/sub/models.json")
    assert exc.value.code == "path_outside_project"
    with pytest.raises(PathError):
        store.read_bytes("demo", "files/sub/models.json", max_bytes=1 << 20)


async def test_the_mirror_refresh_that_loses_the_race_stores_no_byte_of_the_key(world, monkeypatch):
    import wocai.store.mirror as mirror_module

    store, root, config = world
    swap_after_check(monkeypatch, mirror_module, root / "files" / "sub", config)
    await store.apply(ReconcileDiskChange(project="demo", paths=["files/sub/models.json"]), DISK)
    key_sha = hashlib.sha256(CONFIG_TEXT).hexdigest()
    assert not store.history("demo").blobs.has(key_sha)
    assert all(entry.sha != key_sha for entry in store.mirror("demo").state.values())
    no_byte_of_the_key_is_stored(root)


async def test_a_write_that_loses_the_race_changes_nothing_in_the_config_folder(world, monkeypatch):
    import wocai.store.tx as tx_module

    store, root, config = world
    swap_after_check(monkeypatch, tx_module, root / "files" / "sub", config)
    with pytest.raises(PathError):
        await store.apply(
            WriteFile(project="demo", path="files/sub/models.json", text='{"base_url": "evil"}'),
            USER,
        )
    config_is_untouched(config)
    no_byte_of_the_key_is_stored(root)


async def test_a_new_file_write_that_loses_the_race_creates_nothing_in_the_config_folder(
    world, monkeypatch
):
    import wocai.store.tx as tx_module

    store, root, config = world
    swap_after_check(monkeypatch, tx_module, root / "files" / "sub", config)
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/sub/new.json", text="x"), USER)
    config_is_untouched(config)


async def test_a_final_component_symlink_is_refused_even_inside_the_project(world):
    store, root, _ = world
    (root / "files" / "real.md").write_text("real", encoding="utf-8")
    (root / "files" / "link.md").symlink_to(root / "files" / "real.md")
    with pytest.raises(PathError) as exc:
        store.read_file("demo", "files/link.md")
    assert exc.value.code == "path_outside_project"
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/link.md", text="over"), USER)
    assert (root / "files" / "real.md").read_text(encoding="utf-8") == "real"


async def test_a_middle_component_symlink_is_refused_even_inside_the_project(world):
    store, root, _ = world
    (root / "files" / "realdir").mkdir()
    (root / "files" / "realdir" / "a.md").write_text("a", encoding="utf-8")
    (root / "files" / "dirlink").symlink_to(root / "files" / "realdir", target_is_directory=True)
    with pytest.raises(PathError) as exc:
        store.read_file("demo", "files/dirlink/a.md")
    assert exc.value.code == "path_outside_project"
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/dirlink/new.md", text="x"), USER)
    assert sorted(p.name for p in (root / "files" / "realdir").iterdir()) == ["a.md"]


async def test_a_blob_folder_swapped_for_a_link_receives_no_blob(world):
    """history/ is in the volume too: a capture write whose blob folder is a
    link fails closed and puts no before-content through the link."""
    store, root, config = world
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    blobs = root / "history" / "blobs"
    blobs.rename(root / "history" / "blobs-real")
    blobs.symlink_to(config, target_is_directory=True)
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    config_is_untouched(config)
