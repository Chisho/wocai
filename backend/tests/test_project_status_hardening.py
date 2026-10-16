"""Pass 4 (TASK-080): the project list, the status events and the project
lifecycle hold up when a read, a send or a config write fails; a missing
project has a code of its own."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import httpx
import pytest

from tests.fake_llm import ScriptedModel, say
from tests.user_helpers import set_assistant_model
from wocai.main import create_app, notify_project_status
from wocai.models.manager import ModelManager
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, DeleteProject, WriteFile
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.history import MAX_LOG_LINE, NEWEST_FIRST_WINDOW, LogFile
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


def _cut_end(entries: bytes) -> bytes:
    return entries.rstrip(b"\n")


def _crlf(entries: bytes) -> bytes:
    return entries.replace(b"\n", b"\r\n")


def _long_last(entries: bytes) -> bytes:
    # The same entry, with more than the first window of spaces inside its
    # JSON: still one valid line.
    *rest, last = entries.rstrip(b"\n").split(b"\n")
    padded = last[:-1] + b" " * (2 * NEWEST_FIRST_WINDOW) + b"}"
    return b"".join(line + b"\n" for line in (*rest, padded))


@pytest.mark.parametrize(
    "shape, found",
    [(_cut_end, True), (_crlf, True), (_long_last, True), (lambda _entries: b"", False)],
    ids=["no-newline-at-the-end", "crlf", "last-line-longer-than-the-first-window", "empty"],
)
async def test_the_newest_time_reads_the_last_line_in_every_shape(store, shape, found):
    root = store.project_root("demo")
    newest = store.history("demo").entries[-1].at
    log = root / "history" / "log.jsonl"
    log.write_bytes(shape(log.read_bytes()))
    assert LogFile(root).newest_at() == (newest if found else None)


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


class OneModel(ModelManager):
    def __init__(self, config: ConfigStore, adapter) -> None:
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
async def held(tmp_path: Path, monkeypatch):
    """An app whose Assistant turns wait for `gate` before each reply."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890")
    )
    set_assistant_model(config, "fake")
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    app = create_app(model_manager=OneModel(config, Held([say("one"), say("two")])))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        yield client, app, gate
        gate.set()
        await settle(app)


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.assistant._tasks.values()), return_exceptions=True)


async def test_a_rename_and_a_delete_during_a_live_turn_are_refused(held, tmp_path):
    http, app, gate = held
    started = await http.post("/api/projects/demo/assistant/turns", json={"text": "one"})
    assert started.status_code == 200, started.text
    renamed = await http.patch("/api/projects/demo", json={"name": "demo two"})
    assert renamed.status_code == 409
    assert renamed.json()["error"]["code"] == "turn_in_progress"
    deleted = await http.delete("/api/projects/demo")
    assert deleted.status_code == 409
    assert deleted.json()["error"]["code"] == "turn_in_progress"
    assert (tmp_path / "projects" / "demo" / "canvas.json").is_file()
    gate.set()
    await settle(app)
    assert (await http.patch("/api/projects/demo", json={"name": "demo two"})).status_code == 200


TURNS = "/api/projects/demo/assistant/turns"


def record_status(app, monkeypatch, *, fail_terminal_turn_event: bool = False) -> list[bool]:
    """The `assistant_working` of each `project.status` sent. With
    `fail_terminal_turn_event`, no terminal `assistant.changed` of the first
    turn can be sent (a socket that fails): the turn ends with no last
    event."""
    sent: list[bool] = []
    original = app.state.hub.broadcast
    first_turn: list[str] = []

    async def broadcast(topic, kind, payload, author):
        if kind == "project.status":
            sent.append(payload["status"]["assistant_working"])
        if kind == "assistant.changed":
            if not first_turn:
                first_turn.append(payload["turn_id"])
            if (
                fail_terminal_turn_event
                and payload["status"] != "running"
                and payload["turn_id"] == first_turn[0]
            ):
                raise RuntimeError("the socket failed")
        await original(topic, kind, payload, author)

    monkeypatch.setattr(app.state.hub, "broadcast", broadcast)
    return sent


@pytest.mark.parametrize("fail_terminal_turn_event", [False, True])
async def test_each_turn_sends_working_at_its_start_and_not_working_at_its_end(
    held, monkeypatch, fail_terminal_turn_event
):
    """One source of truth: the status is what `has_live_turn` says, sent
    when a turn starts and after it has ended. A turn whose last event was
    lost does not hide the start of the next one."""
    http, app, gate = held
    sent = record_status(app, monkeypatch, fail_terminal_turn_event=fail_terminal_turn_event)
    for text in ("one", "two"):
        gate.clear()
        assert (await http.post(TURNS, json={"text": text})).status_code == 200
        assert app.state.assistant.has_live_turn("demo")
        assert app.state.assistant.live_projects() == {"demo"}
        gate.set()
        await settle(app)
        assert not app.state.assistant.has_live_turn("demo")
        assert app.state.assistant.live_projects() == set()
    assert sent == [True, False, True, False]
    assert not hasattr(app.state, "running_turns")
    # A last event that cannot be sent does not change what was recorded.
    turns = (await http.get(TURNS)).json()["turns"]
    assert [turn["status"] for turn in turns] == ["finished", "finished"]


async def test_two_turns_started_at_once_in_one_project_give_one_409(held, monkeypatch):
    http, app, gate = held
    store = app.state.store
    original = store.apply

    async def yielding_apply(cmd, author):
        # A real write can wait (a lock, the disk): the other request runs then.
        if type(cmd).__name__ == "AppendAssistantLog":
            await asyncio.sleep(0.01)
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", yielding_apply)
    first, second = await asyncio.gather(
        http.post(TURNS, json={"text": "one"}), http.post(TURNS, json={"text": "two"})
    )
    assert sorted((first.status_code, second.status_code)) == [200, 409]
    refused = first if first.status_code == 409 else second
    assert refused.json()["error"]["code"] == "turn_in_progress"
    gate.set()
    await settle(app)
    turns = (await http.get(TURNS)).json()["turns"]
    assert len(turns) == 1


async def test_a_rename_while_a_turn_is_starting_is_refused(held, monkeypatch):
    """`start` claims the project before its first await: a rename that
    comes while `start` waits inside its first write is refused."""
    http, app, gate = held
    store = app.state.store
    original = store.apply
    inside, release = asyncio.Event(), asyncio.Event()

    async def held_apply(cmd, author):
        if type(cmd).__name__ == "AppendAssistantLog" and not release.is_set():
            inside.set()
            await release.wait()
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", held_apply)
    starting = asyncio.create_task(http.post(TURNS, json={"text": "one"}))
    await asyncio.wait_for(inside.wait(), timeout=5)
    assert "demo" not in app.state.assistant._live, "the turn has no view yet"
    assert app.state.assistant.has_live_turn("demo")
    renamed = await http.patch("/api/projects/demo", json={"name": "demo two"})
    assert renamed.status_code == 409
    assert renamed.json()["error"]["code"] == "turn_in_progress"
    release.set()
    assert (await starting).status_code == 200
    gate.set()
    await settle(app)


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


FAILURES = [
    OSError(5, "the disk went away"),
    PathError("path_outside_project", "a link in the user's folder"),
]


def break_one_user(users: UserConfigStore, monkeypatch, failure: Exception) -> None:
    save = users.save_settings

    def save_settings(user: str, settings: UserSettings) -> None:
        if user == "local":
            raise failure
        save(user, settings)

    monkeypatch.setattr(users, "save_settings", save_settings)


@pytest.mark.parametrize("failure", FAILURES, ids=["OSError", "PathError"])
def test_a_rename_that_cannot_write_one_user_is_logged_and_the_others_follow(
    users, monkeypatch, caplog, failure
):
    break_one_user(users, monkeypatch, failure)
    with caplog.at_level(logging.ERROR):
        users.rename_project("demo", "demo-two")
    assert "user local did not follow demo to demo-two" in caplog.text
    assert users.settings("zed").pins == ["demo-two", "other"]


@pytest.mark.parametrize("failure", FAILURES, ids=["OSError", "PathError"])
def test_a_delete_that_cannot_write_one_user_is_logged_and_the_others_follow(
    users, monkeypatch, caplog, failure
):
    break_one_user(users, monkeypatch, failure)
    with caplog.at_level(logging.ERROR):
        users.forget_project("demo")
    assert "user local were not removed for demo" in caplog.text
    assert users.settings("zed").pins == ["other"]


def test_a_users_folder_that_cannot_be_read_is_logged_and_not_raised(users, monkeypatch, caplog):
    def unreadable() -> list[str]:
        raise OSError(5, "the disk went away")

    monkeypatch.setattr(users, "users", unreadable)
    with caplog.at_level(logging.ERROR):
        users.rename_project("demo", "demo-two")
        users.forget_project("demo")
    assert "did not follow demo to demo-two" in caplog.text
    assert "were not removed for demo" in caplog.text


# -- a long project id (security L1) -------------------------------------------


async def test_a_project_id_of_250_characters_has_a_layout_a_pin_a_rename_and_a_delete(http, app):
    long, other = "p" * 250, "q" * 250
    created = await http.post("/api/projects", json={"name": "p" * 300})
    assert created.json() == {"id": long}, "a longer name is cut to 250 characters"
    await app.state.environments.wait_idle(long)
    layout = {"dockview": {"grid": {}}, "palette": "expanded"}
    assert (await http.put(f"/api/me/layouts/{long}", json=layout)).status_code == 204
    assert (await http.get(f"/api/me/layouts/{long}")).json()["layout"] == layout
    assert (await http.put(f"/api/me/pins/{long}")).status_code == 200
    renamed = await http.patch(f"/api/projects/{long}", json={"name": other})
    assert renamed.status_code == 200, renamed.text
    assert (await http.get(f"/api/me/layouts/{other}")).json()["layout"] == layout
    assert (await http.get("/api/me/settings")).json()["pins"] == [other]
    layouts = Path(app.state.config.config_root) / "users" / "local" / "layouts"
    assert sorted(path.name for path in layouts.iterdir()) == [f"{other}.json"]
    assert (await http.delete(f"/api/projects/{other}")).status_code == 204
    assert list(layouts.iterdir()) == []
    assert (await http.get("/api/me/settings")).json()["pins"] == []


async def test_a_project_id_of_251_characters_is_refused(http):
    too_long = "p" * 251
    for method, url in (
        ("GET", f"/api/projects/{too_long}"),
        ("PUT", f"/api/me/layouts/{too_long}"),
        ("DELETE", f"/api/me/pins/{too_long}"),
    ):
        body = {"dockview": {}} if method == "PUT" else None
        response = await http.request(method, url, json=body)
        assert response.status_code == 400, (method, url)
        assert response.json()["error"]["code"] == "invalid_name", (method, url)


async def test_a_conflict_of_a_cut_name_says_that_names_are_cut(http, app):
    assert (await http.post("/api/projects", json={"name": "x" * 300})).json() == {"id": "x" * 250}
    await app.state.environments.wait_idle("x" * 250)
    again = await http.post("/api/projects", json={"name": "x" * 260})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "name_conflict"
    assert "cut to 250 characters" in again.json()["error"]["message"]
    renamed = await http.patch("/api/projects/demo", json={"name": "x" * 270})
    assert renamed.status_code == 409
    assert "cut to 250 characters" in renamed.json()["error"]["message"]
    short = await http.post("/api/projects", json={"name": "demo"})
    assert short.status_code == 409
    assert "cut" not in short.json()["error"]["message"]


def test_a_slug_is_cut_to_250_characters_without_a_trailing_dash():
    from wocai.store.paths import slugify, validate_project_id

    assert slugify("abcd " * 60) == ("abcd-" * 50)[:249]
    assert len(slugify("x" * 400)) == 250
    with pytest.raises(PathError) as exc:
        validate_project_id("x" * 251)
    assert exc.value.code == "invalid_name"


def test_a_config_write_uses_a_temp_name_of_one_fixed_length(tmp_path, monkeypatch):
    from wocai.store import config as config_module
    from wocai.store.confined import temp_name_for

    made: list[str] = []
    replace = config_module.os.replace

    def recorded(source, target):
        made.append(Path(source).name)
        replace(source, target)

    monkeypatch.setattr(config_module.os, "replace", recorded)
    target = tmp_path / ("c" * 250 + ".json")
    config_module._write_atomic(target, "{}\n")
    assert made == [temp_name_for(target.name)]
    assert target.read_text(encoding="utf-8") == "{}\n"
    assert [path.name for path in tmp_path.iterdir()] == [target.name]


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


async def test_a_start_refused_after_its_claim_sends_a_not_working_status(held, monkeypatch):
    http, app, gate = held
    sent = record_status(app, monkeypatch)
    refused = await http.post(TURNS, json={"text": "my key is fake-api-key-1234567890"})
    assert refused.status_code == 400
    assert sent == [False]
    assert not app.state.assistant.has_live_turn("demo")


async def test_a_status_hook_that_fails_does_not_hide_the_refusal(held, monkeypatch, caplog):
    http, app, gate = held

    async def broken(project: str) -> None:
        raise RuntimeError("the hook failed")

    monkeypatch.setattr(app.state.assistant, "_on_status", broken)
    with caplog.at_level(logging.ERROR):
        refused = await http.post(TURNS, json={"text": "my key is fake-api-key-1234567890"})
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "invalid_name"
    assert "the hook failed" in caplog.text
    assert not app.state.assistant.has_live_turn("demo")
