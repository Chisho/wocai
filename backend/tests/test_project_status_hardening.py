"""Pass 4 (TASK-080): the project list, the status events and the project
lifecycle hold up when a read, a send or a config write fails; a missing
project has a code of its own."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx
import pytest

from wocai.main import create_app, notify_project_status
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, DeleteProject, WriteFile
from wocai.store.config import ConfigStore
from wocai.store.history import MAX_LOG_LINE, LogFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore, UserSettings

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    await made.apply(WriteFile(project="demo", path="files/a.txt", text="A"), USER)
    return made


@pytest.fixture
async def app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    return create_app()


@pytest.fixture
async def http(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        yield client


# -- the newest history time -----------------------------------------------


async def test_the_list_gives_the_newest_entry_time_without_loading_the_history(store):
    newest = store.history("demo").entries[-1].at
    fresh = ProjectStore(projects_root=store.projects_root)
    (summary,) = fresh.list_projects(set(), set())
    assert summary.changed_at == newest
    assert fresh._history_index == {}, "the list read the whole log"


async def test_the_newest_time_skips_a_damaged_tail_and_a_log_with_no_entry_reads_whole(store):
    root = store.project_root("demo")
    newest = store.history("demo").entries[-1].at
    with (root / "history" / "log.jsonl").open("ab") as log:
        log.write(b"{not json\n\n")
    assert LogFile(root).newest_at() == newest
    assert ProjectStore(projects_root=store.projects_root).history_newest_at("demo") == newest
    (root / "history" / "log.jsonl").write_bytes(b"{not json\n")
    fresh = ProjectStore(projects_root=store.projects_root)
    assert LogFile(root).newest_at() is None
    assert fresh.history_newest_at("demo") is None


async def test_the_newest_time_reads_a_bounded_tail_of_a_large_log(store):
    root = store.project_root("demo")
    newest = store.history("demo").entries[-1].at
    # More than the window of damaged text before the entries: the tail read
    # does not reach it, and does not need to.
    log = root / "history" / "log.jsonl"
    entries = log.read_bytes()
    log.write_bytes(b"x" * (2 * MAX_LOG_LINE) + b"\n" + entries)
    assert LogFile(root).newest_at() == newest


# -- a missing project ---------------------------------------------------


async def test_a_missing_project_has_its_own_code_and_a_missing_folder_keeps_not_found(http, tmp_path):
    for method, url in (
        ("GET", "/api/projects/ghost"),
        ("PATCH", "/api/projects/ghost"),
        ("DELETE", "/api/projects/ghost"),
        ("GET", "/api/projects/ghost/listing?path=files"),
        ("GET", "/api/projects/ghost/index?root=files"),
        ("GET", "/api/projects/ghost/file/range?path=files/a.txt"),
        ("PUT", "/api/me/pins/ghost"),
    ):
        response = await http.request(method, url, json={"name": "x"} if method == "PATCH" else None)
        assert response.status_code == 404, (method, url)
        assert response.json()["error"]["code"] == "project_not_found", (method, url)
        assert "ghost" in response.json()["error"]["message"]
    # A folder or a file that is not there in a project that is: not_found.
    missing = await http.get("/api/projects/demo/listing", params={"path": "files/nope"})
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"
    gone = await http.get("/api/projects/demo/file", params={"path": "files/nope.txt"})
    assert gone.status_code == 404 and gone.json()["error"]["code"] == "not_found"


async def test_the_store_raises_project_not_found_for_a_missing_project(store):
    with pytest.raises(PathError) as exc:
        store.project_root("ghost")
    assert exc.value.code == "project_not_found"
    with pytest.raises(PathError) as exc:
        await store.apply(DeleteProject(project="ghost"), USER)
    assert exc.value.code == "project_not_found"


# -- the status of the Assistant turns ---------------------------------------


async def test_a_deleted_or_renamed_project_leaves_the_turn_status(http, app):
    status = app.state.turn_status
    status.update({"demo": "finished", "other": "running"})
    renamed = await http.patch("/api/projects/demo", json={"name": "demo two"})
    assert renamed.status_code == 200, renamed.text
    assert status == {"other": "running"}
    status["demo-two"] = "finished"
    assert (await http.delete("/api/projects/demo-two")).status_code == 204
    assert status == {"other": "running"}


# -- the status event ----------------------------------------------------


async def test_a_broadcast_that_fails_is_logged_and_is_not_raised(app, http, monkeypatch, caplog):
    async def broken(*_args, **_kwargs):
        raise RuntimeError("the socket failed")

    monkeypatch.setattr(app.state.hub, "broadcast", broken)
    with caplog.at_level(logging.ERROR):
        await notify_project_status(app, "demo")
    assert "project.status for demo failed" in caplog.text


# -- the user's config follows a rename that has happened ----------------------


@pytest.fixture
def users(tmp_path: Path) -> UserConfigStore:
    (tmp_path / "config").mkdir(exist_ok=True)
    made = UserConfigStore(ConfigStore(config_root=tmp_path / "config"))
    for user in ("local", "zed"):
        made.save_settings(user, UserSettings(pins=["demo", "other"]))
    return made


def break_one_user(users: UserConfigStore, monkeypatch) -> None:
    save = users.save_settings

    def save_settings(user: str, settings: UserSettings) -> None:
        if user == "local":
            raise OSError(5, "the disk went away")
        save(user, settings)

    monkeypatch.setattr(users, "save_settings", save_settings)


def test_a_rename_that_cannot_write_one_user_is_logged_and_the_others_follow(users, monkeypatch, caplog):
    break_one_user(users, monkeypatch)
    with caplog.at_level(logging.ERROR):
        users.rename_project("demo", "demo-two")
    assert "user local" in caplog.text
    assert users.settings("zed").pins == ["demo-two", "other"]


def test_a_delete_that_cannot_write_one_user_is_logged_and_the_others_follow(users, monkeypatch, caplog):
    break_one_user(users, monkeypatch)
    with caplog.at_level(logging.ERROR):
        users.forget_project("demo")
    assert "user local" in caplog.text
    assert users.settings("zed").pins == ["other"]


async def test_a_rename_and_a_delete_over_http_do_not_fail_when_the_config_cannot_be_written(
    http, app, monkeypatch
):
    await http.put("/api/me/pins/demo")

    def refuse(*_args):
        raise OSError(5, "the disk went away")

    monkeypatch.setattr(app.state.user_config, "save_settings", refuse)
    renamed = await http.patch("/api/projects/demo", json={"name": "demo two"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json() == {"id": "demo-two"}
    assert (await http.delete("/api/projects/demo-two")).status_code == 204
    projects = (await http.get("/api/projects")).json()["projects"]
    assert projects == []
    # The write failed, so the file is as it was.
    pins = json.loads((Path(app.state.config.config_root) / "users" / "local" / "settings.json").read_text("utf-8"))["pins"]
    assert pins == ["demo"]
