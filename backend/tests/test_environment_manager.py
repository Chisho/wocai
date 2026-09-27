"""EnvironmentManager (Phase 8C): the environment's state derived from its
files and the worker's venv, Sync and Update, the install that run starts
join, and the redacted logs written as records. Against the real session
worker and the local wheels: no network, no token."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.env_helpers import ready_env
from tests.worker_harness import worker_client
from wocai.runtime.environment import EnvironmentManager, pins_diff
from wocai.runtime.worker_client import WorkerClient
from wocai.store.commands import Author, CreateProject, DeleteFile, WriteFile
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.layout import DEFAULT_REQUIREMENTS
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.worker.schema import EnvSyncResult

USER = Author(kind="user", id="local")
KEY = "sk-test-0123456789abcdef"


class Emitted:
    """What the manager sent to the WebSocket, in order."""

    def __init__(self) -> None:
        self.views: list[tuple[str, str]] = []
        self.lines: list[tuple[str, str]] = []

    async def view(self, project, view) -> None:
        self.views.append((project, view.state))

    async def line(self, project, line) -> None:
        self.lines.append((project, line))


class SpyWorker(WorkerClient):
    """The real client, with a count of its sync calls."""

    def __init__(self, real: WorkerClient) -> None:
        super().__init__(socket=real.socket)
        self.sync_calls = 0

    async def sync(self, project_root, *, mode, on_line):
        self.sync_calls += 1
        return await super().sync(project_root, mode=mode, on_line=on_line)


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    return ProjectStore(projects_root=root)


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    folder = tmp_path / "config"
    folder.mkdir()
    return ConfigStore(config_root=folder)


@pytest.fixture
def emitted() -> Emitted:
    return Emitted()


@pytest.fixture
def env(store, config, emitted) -> EnvironmentManager:
    return EnvironmentManager(
        store=store, worker=worker_client(), config=config, busy=lambda p: None,
        emit_view=emitted.view, emit_line=emitted.line,
    )


@pytest.fixture
async def project(store) -> str:
    await store.apply(CreateProject(name="demo"), USER)
    return "demo"


@pytest.fixture
def spy_worker(env) -> SpyWorker:
    spy = SpyWorker(env._worker)
    env._worker = spy
    return spy


@pytest.fixture
def dead_worker_client(tmp_path) -> WorkerClient:
    return WorkerClient(socket=tmp_path / "none.sock")


@pytest.fixture
def config_with_key(config) -> ConfigStore:
    config.save_model(ModelEntry(label="a", base_url="http://x", model="m", api_key=KEY))
    return config


async def write(store, project, path, text) -> None:
    await store.apply(WriteFile(project=project, path=path, text=text), USER)


async def delete_file(store, project, path) -> None:
    await store.apply(DeleteFile(project=project, path=path), USER)


async def test_a_new_project_is_stale_then_ready_after_sync(env, store, project, emitted):
    assert (await env.view(project)).state == "stale"
    outcome = await env.sync(project, update=False, author=USER)
    assert outcome.ok and outcome.view.state == "ready"
    assert "added numpy==1.0" in outcome.pins_diff
    assert store.read_file(project, "environment/requirements.txt").text.startswith("# wocai: requirements.in sha256=")
    assert outcome.log_path.startswith("environment/logs/") and outcome.log_path.endswith("-sync.log")
    log = store.read_file(project, outcome.log_path).text
    assert log.startswith("# wocai: sync ok in=") and outcome.log_tail == log[-4000:]
    # The monitor saw the sync start and end, and the log as it came.
    assert emitted.views[0] == (project, "syncing") and emitted.views[-1] == (project, "ready")
    assert emitted.lines and all(p == project for p, _ in emitted.lines)
    assert env.live_mode(project) is None


async def test_missing_in_is_missing_and_sync_writes_the_default(env, store, project):
    await delete_file(store, project, "environment/requirements.in")
    assert (await env.view(project)).state == "missing"
    outcome = await env.sync(project, update=False, author=USER)
    assert outcome.ok
    assert store.read_file(project, "environment/requirements.in").text == DEFAULT_REQUIREMENTS


async def test_the_pins_write_is_undoable_and_the_log_is_a_record(env, store, project):
    outcome = await env.sync(project, update=False, author=USER)
    entries = store.history(project).entries
    pins = next(e for e in entries if "environment/requirements.txt" in e.paths)
    log = next(e for e in entries if outcome.log_path in e.paths)
    assert pins.reversible and not log.reversible


async def test_an_edit_of_the_in_file_makes_it_stale(env, store, project):
    await env.sync(project, update=False, author=USER)
    await write(store, project, "environment/requirements.in", "tinyprint\n")
    assert (await env.view(project)).state == "stale"


async def test_a_hand_edit_of_the_pins_is_not_built_and_a_deleted_one_is_stale(env, store, project):
    await env.sync(project, update=False, author=USER)
    text = store.read_file(project, "environment/requirements.txt").text
    await write(store, project, "environment/requirements.txt", text + "# note\n")
    assert (await env.view(project)).state == "not_built"
    await delete_file(store, project, "environment/requirements.txt")
    assert (await env.view(project)).state == "stale"


async def test_a_failed_sync_reads_failed_and_names_its_log(env, store, project):
    await write(store, project, "environment/requirements.in", "no-such-package-xyz\n")
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok
    assert outcome.log_path.endswith("-sync.log")
    assert store.read_file(project, outcome.log_path).text.startswith("# wocai: sync failed in=")
    view = await env.view(project)
    assert view.state == "failed" and view.last_failed_log == outcome.log_path
    assert "no-such-package-xyz" in outcome.log_tail


async def test_a_failed_update_that_left_a_working_venv_reads_ready(env, store, project):
    await write(store, project, "environment/requirements.in", "tinyprint\n")
    assert (await env.sync(project, update=False, author=USER)).ok
    # The Update fails in the compile step, before it touches the venv.
    await write(store, project, "environment/requirements.in", "no-such-package-xyz\n")
    failed = await env.sync(project, update=True, author=USER)
    assert not failed.ok and failed.log_path.endswith("-update.log")
    # The good requirements.in back: the pins name it again and the venv still matches them.
    await write(store, project, "environment/requirements.in", "tinyprint\n")
    view = await env.view(project)
    assert view.state == "ready" and view.last_failed_log is None
    assert view.logs[0].path == failed.log_path and not view.logs[0].ok


async def test_the_in_file_changed_during_a_sync_leaves_the_state_stale(env, store, project):
    # Review Focus 1: the pins name the .in the worker read.
    first_line = asyncio.Event()

    async def edit_on_first_line(project_id, line):
        if not first_line.is_set():
            first_line.set()
            await write(store, project, "environment/requirements.in", "tinyprint\n")

    env._emit_line = edit_on_first_line
    outcome = await env.sync(project, update=False, author=USER)
    assert outcome.ok and first_line.is_set()
    assert (await env.view(project)).state == "stale"


async def test_sync_is_refused_while_a_run_is_live(env, project):
    env._busy = lambda p: "a/20260927-101500"
    with pytest.raises(PathError, match="in progress") as info:
        await env.sync(project, update=False, author=USER)
    assert info.value.code == "environment_busy"
    assert env.live_mode(project) is None


async def test_a_second_sync_is_refused_while_one_runs(env, project):
    task = env.start_sync(project, update=False, author=USER)
    assert env.live_mode(project) == "sync"
    with pytest.raises(PathError) as info:
        env.start_sync(project, update=True, author=USER)
    assert info.value.code == "environment_busy"
    assert (await env.view(project)).state == "syncing"
    await task
    await env.wait_idle(project)
    assert env.live_mode(project) is None


async def test_two_run_starts_join_one_install(env, store, project, spy_worker):
    await env.sync(project, update=False, author=USER)
    await env.forget(store.project_root(project))
    assert (await env.view(project)).state == "not_built"
    spy_worker.sync_calls = 0
    await asyncio.gather(env.ensure_ready(project), env.ensure_ready(project))
    assert spy_worker.sync_calls == 1
    assert (await env.view(project)).state == "ready"
    install = store.read_environment(project).logs[0]
    assert install.mode == "install" and install.ok
    # The auto-install writes a record, never an undoable edit.
    entry = next(e for e in store.history(project).entries if install.path in e.paths)
    assert entry.author.kind == "agent_run" and not entry.reversible


async def test_ensure_ready_refuses_stale_missing_failed_and_a_user_sync(env, store, project):
    with pytest.raises(PathError, match="press Sync") as info:
        await env.ensure_ready(project)                       # stale (new project)
    assert info.value.code == "environment_not_ready"
    task = env.start_sync(project, update=False, author=USER)
    with pytest.raises(PathError, match="sync is running"):
        await env.ensure_ready(project)
    await task
    await env.ensure_ready(project)                           # ready: returns
    await write(store, project, "environment/requirements.in", "no-such-package-xyz\n")
    failed = await env.sync(project, update=False, author=USER)
    with pytest.raises(PathError, match=failed.log_path):
        await env.ensure_ready(project)                       # failed
    await delete_file(store, project, "environment/requirements.in")
    with pytest.raises(PathError, match="press Sync"):
        await env.ensure_ready(project)                       # missing


async def test_a_worker_that_dies_during_a_sync_ends_it_failed_and_frees_the_slot(env, store, project, dead_worker_client):
    # Review Focus 3.
    env._worker = dead_worker_client
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok and "script worker unavailable" in outcome.log_tail
    assert outcome.view.state == "failed"
    assert env.live_mode(project) is None
    assert store.read_file(project, outcome.log_path).text.startswith("# wocai: sync failed in=- txt=-")


async def test_a_view_that_needs_the_dead_worker_says_worker_unavailable(env, project, dead_worker_client):
    await env.sync(project, update=False, author=USER)
    env._worker = dead_worker_client
    with pytest.raises(PathError) as info:
        await env.view(project)
    assert info.value.code == "worker_unavailable"


async def test_an_emit_that_raises_does_not_end_the_sync(env, project):
    async def broken(*_):
        raise RuntimeError("socket closed")

    env._emit_line = broken
    env._emit_view = broken
    outcome = await env.sync(project, update=False, author=USER)
    assert outcome.ok and outcome.view.state == "ready"


async def test_log_lines_are_redacted(env, store, project, config_with_key, emitted):
    # A package name is echoed by uv when it is not found: the key as a
    # requirement puts it in uv's own log, through the manager's line path.
    await write(store, project, "environment/requirements.in", f"{KEY}\n")
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok
    stored = store.read_file(project, outcome.log_path).text
    assert KEY not in stored and "[redacted]" in stored
    sent = "\n".join(line for _, line in emitted.lines)
    assert KEY not in sent and "[redacted]" in sent


async def test_the_ready_env_helper_makes_a_project_ready(env, store, project):
    await ready_env(store, project)
    assert (await env.view(project)).state == "ready"


async def test_the_slot_is_held_until_the_last_emit_and_the_outcome_is_never_syncing(env, store, project, spy_worker):
    """Fix round 1: wait_idle does not return before the final emit, no
    Sync can start in that time, and the outcome tells the state the sync
    leaves. Checked for a user Sync and for an install that run starts join."""
    events: list[str] = []
    refused: list[str] = []

    async def record(project_id, view):
        events.append(f"view {view.state}")
        if view.state != "syncing":
            # The final emit: this sync still holds the slot.
            assert env.live_mode(project_id) is not None
            try:
                env.start_sync(project_id, update=False, author=USER)
            except PathError as exc:
                refused.append(exc.code)

    env._emit_view = record
    task = env.start_sync(project, update=False, author=USER)

    async def idle():
        await env.wait_idle(project)
        events.append("idle")

    waiter = asyncio.create_task(idle())
    outcome = await task
    await waiter
    assert events[-2:] == ["view ready", "idle"]
    assert outcome.view.state == "ready" and outcome.view.live is None
    assert refused == ["environment_busy"]
    await env.forget(store.project_root(project))
    events.clear()
    await asyncio.gather(env.ensure_ready(project), env.ensure_ready(project))
    assert events == ["view syncing", "view ready"] and refused == ["environment_busy"] * 2
    assert env.live_mode(project) is None


class FailingWorker(WorkerClient):
    """A worker whose failed result carries its reason in `error` only, as
    the worker's defect path does (`worker/app.py`)."""

    def __init__(self, real: WorkerClient, error: str) -> None:
        super().__init__(socket=real.socket)
        self.error = error

    async def sync(self, project_root, *, mode, on_line):
        await on_line("Compiling requirements.in")
        return EnvSyncResult(status="failed", pins=None, in_sha256=None, txt_sha256=None, error=self.error)


async def test_a_failure_reason_sent_only_in_error_is_in_the_log(env, store, project, config_with_key, emitted):
    env._worker = FailingWorker(env._worker, f"worker error: RuntimeError: boom {KEY}")
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok
    assert outcome.log_tail.endswith("Compiling requirements.in\nworker error: RuntimeError: boom [redacted]\n")
    assert store.read_file(project, outcome.log_path).text == outcome.log_tail
    assert emitted.lines[-1] == (project, "worker error: RuntimeError: boom [redacted]")


async def test_an_error_that_is_already_the_last_line_is_not_repeated(env, store, project):
    await write(store, project, "environment/requirements.in", "no-such-package-xyz\n")
    outcome = await env.sync(project, update=False, author=USER)
    last = outcome.log_tail.rstrip("\n").splitlines()[-1]
    assert outcome.log_tail.count(last) == 1


def test_pins_diff_reads_names_and_versions():
    old = "# wocai: requirements.in sha256=ab\nA==1.0\n    # via -r requirements.in\nb==1.0\nc==1.0 ; python_version >= '3'\n"
    new = "# wocai: requirements.in sha256=cd\na==1.0\nc==2.0\nd==3\n"
    assert pins_diff(old, new) == "added d==3; removed b; changed c 1.0→2.0"
    assert pins_diff(new, new) == "no change"
    assert pins_diff("", "x==1\ny==2\n") == "added x==1, y==2"


async def test_an_install_never_writes_the_pins_over_an_edit_made_during_it(env, store, project):
    """SPEC §7 item 10: an install writes only a log. The pins it installed
    are the ones it read at its start; an edit of requirements.txt made
    while it runs stays, and the run start is told that the files changed."""
    await env.sync(project, update=False, author=USER)
    await env.forget(store.project_root(project))
    pins = store.read_file(project, "environment/requirements.txt").text
    edited = pins + "# a note\n"
    first_line = asyncio.Event()

    async def edit_on_first_line(project_id, line):
        # The worker has read the pins before its first line.
        if not first_line.is_set():
            first_line.set()
            await write(store, project, "environment/requirements.txt", edited)

    env._emit_line = edit_on_first_line
    entries_before = len(store.history(project).entries)
    with pytest.raises(PathError, match="files changed during the install") as info:
        await env.ensure_ready(project)
    assert info.value.code == "environment_not_ready" and first_line.is_set()
    assert store.read_file(project, "environment/requirements.txt").text == edited
    later = store.history(project).entries[entries_before:]
    assert not [e for e in later if "environment/requirements.txt" in e.paths and e.author.kind == "agent_run"]
    assert (await env.view(project)).state == "not_built"
