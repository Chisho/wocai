from pathlib import Path

import pytest

from wocai.store.commands import Author, CreateProject, DeleteProject, RenameProject
from wocai.store.paths import STAGING_DIR, PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


async def test_creating_a_project_scaffolds_its_folder(store):
    result = await store.apply(CreateProject(name="Req Extractor"), USER)
    assert result.project_id == "req-extractor"
    root = store.projects_root / "req-extractor"
    assert sorted(p.name for p in root.iterdir()) == [
        "agents",
        "canvas.json",
        "environment",
        "files",
        "history",
    ]


async def test_creating_a_project_twice_conflicts(store):
    await store.apply(CreateProject(name="demo"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(CreateProject(name="demo"), USER)
    assert exc.value.code == "name_conflict"


async def test_listing_projects_returns_them_sorted(store):
    await store.apply(CreateProject(name="beta"), USER)
    await store.apply(CreateProject(name="alpha"), USER)
    assert store.project_ids() == ["alpha", "beta"]


async def test_listing_ignores_stray_files_next_to_projects(store):
    await store.apply(CreateProject(name="alpha"), USER)
    (store.projects_root / "README.txt").write_text("hi", encoding="utf-8")
    assert store.project_ids() == ["alpha"]


async def test_project_ids_leave_out_a_folder_that_starts_with_a_dot(store):
    await store.apply(CreateProject(name="alpha"), USER)
    hidden = store.projects_root / STAGING_DIR
    hidden.mkdir()
    (hidden / "canvas.json").write_text('{"version": 2}', encoding="utf-8")
    assert store.project_ids() == ["alpha"]
    with pytest.raises(PathError) as exc:
        store.project_root(STAGING_DIR)
    assert exc.value.code == "invalid_name"


async def test_renaming_a_project_renames_its_folder(store):
    await store.apply(CreateProject(name="old"), USER)
    result = await store.apply(RenameProject(project="old", name="New Name"), USER)
    assert result.project_id == "new-name"
    assert (store.projects_root / "new-name").is_dir()
    assert not (store.projects_root / "old").exists()


async def test_renaming_onto_an_existing_project_conflicts(store):
    await store.apply(CreateProject(name="a"), USER)
    await store.apply(CreateProject(name="b"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RenameProject(project="a", name="b"), USER)
    assert exc.value.code == "name_conflict"


async def test_deleting_a_project_removes_its_folder(store):
    await store.apply(CreateProject(name="doomed"), USER)
    await store.apply(DeleteProject(project="doomed"), USER)
    assert not (store.projects_root / "doomed").exists()


async def test_deleting_a_project_that_does_not_exist_is_not_found(store):
    with pytest.raises(PathError) as exc:
        await store.apply(DeleteProject(project="ghost"), USER)
    assert exc.value.code == "project_not_found"


@pytest.mark.parametrize("bad", ["../escape", "a/b", "..", "con"])
async def test_a_project_id_may_not_escape_the_projects_root(store, bad):
    with pytest.raises(PathError):
        await store.apply(DeleteProject(project=bad), USER)


def test_a_command_declares_the_projects_it_locks():
    """Lifecycle and canvas commands must share one lock keyspace, or a delete
    could interleave with a canvas transaction on the same project."""
    assert CreateProject(name="Req Extractor").locked_projects() == ("req-extractor",)
    assert DeleteProject(project="demo").locked_projects() == ("demo",)


def test_renaming_locks_both_ends_of_the_rename():
    assert RenameProject(project="old", name="New Name").locked_projects() == (
        "old",
        "new-name",
    )


async def test_lifecycle_and_canvas_commands_use_the_same_lock_object(store):
    """The regression test for disjoint keyspaces: whatever lock a canvas
    command would take for "demo", a DeleteProject on "demo" must take too."""
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(DeleteProject(project="demo"), USER)
    assert "demo" in store._locks
    assert set(store._locks) == {"demo"}


async def test_apply_reports_the_author_to_the_change_listener(store):
    seen = []

    async def listener(project_id, event):
        seen.append((project_id, event))

    store.on_change = listener
    await store.apply(CreateProject(name="watched"), USER)
    assert seen[0][0] == "watched"
    assert seen[0][1]["author"] == {"kind": "user", "id": "local"}


# -- the environment of a project (Phase 8C, R2 and R9), through the API ------


@pytest.fixture
async def app(tmp_path: Path, monkeypatch):
    from wocai.main import create_app

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    yield app
    for name in list(app.state.environments._live):
        await app.state.environments.wait_idle(name)


@pytest.fixture
async def client(app):
    import httpx

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


def _venv(script_worker: Path, project_root: Path) -> Path:
    """The venv folder of a project of the session worker."""
    from wocai.worker.runner import venv_dir

    return venv_dir(script_worker.parent / "envs", project_root.relative_to(script_worker.parent).as_posix())


async def test_deleting_a_project_removes_its_venv(client, app, script_worker):
    await client.post("/api/projects", json={"name": "gone"})
    await app.state.environments.wait_idle("gone")
    root = app.state.store.project_root("gone")
    assert (_venv(script_worker, root) / ".wocai-synced").is_file()
    assert (await client.delete("/api/projects/gone")).status_code == 204
    assert not _venv(script_worker, root).exists()


async def test_renaming_a_project_forgets_the_old_venv(client, app, script_worker):
    await client.post("/api/projects", json={"name": "before"})
    await app.state.environments.wait_idle("before")
    old = app.state.store.project_root("before")
    assert _venv(script_worker, old).is_dir()
    renamed = await client.patch("/api/projects/before", json={"name": "after"})
    assert renamed.status_code == 200 and renamed.json()["id"] == "after"
    assert not _venv(script_worker, old).exists()
    # The venv is not state: the renamed project needs a new install.
    view = (await client.get("/api/projects/after/environment")).json()
    assert view["state"] == "not_built"


async def test_a_project_is_not_deleted_during_a_sync(client, app):
    await client.post("/api/projects", json={"name": "busy"})
    await app.state.environments.wait_idle("busy")
    app.state.environments.start_sync("busy", update=False, author=USER)
    response = await client.delete("/api/projects/busy")
    assert response.status_code == 409 and response.json()["error"]["code"] == "environment_busy"
    await app.state.environments.wait_idle("busy")
    assert app.state.store.project_root("busy").is_dir()


async def test_a_project_is_not_renamed_during_a_sync(client, app):
    await client.post("/api/projects", json={"name": "busy"})
    # The create sync is still live.
    response = await client.patch("/api/projects/busy", json={"name": "other"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "environment_busy"
    await app.state.environments.wait_idle("busy")
    assert (await client.patch("/api/projects/busy", json={"name": "other"})).status_code == 200


async def test_the_api_does_not_read_the_staging_folder_as_a_project(client):
    response = await client.get("/api/projects/.wocai-staging")
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_name"
