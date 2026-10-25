import asyncio
import threading
from pathlib import Path

import httpx
import pytest

from tests.env_helpers import created_env
from tests.phase_harness import drain
from wocai.main import create_app
from wocai.runtime.environment import _Slot
from wocai.store import confined
from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CopyRunFiles, CreateAgent, CreateProject, CreateRunFolder, WriteFile


@pytest.fixture
async def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        # The create Sync (R2) holds the project; undo and redo are refused
        # until it ends.
        await created_env(app, "demo")
        yield http, app, tmp_path


async def test_list_undo_redo_round_trip(client):
    http, app, tmp_path = client
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "two"})
    listed = (await http.get("/api/projects/demo/history")).json()
    # Newest first; older entries are the create Sync's pins and log.
    assert [e["summary"] for e in listed["entries"][:2]] == ["wrote files/a.md", "wrote files/a.md"]
    assert listed["cursor"]["undo"]["id"] == listed["entries"][0]["id"] and listed["cursor"]["redo"] is None
    assert listed["entries"][0]["state"] == "live"
    undone = await http.post("/api/projects/demo/history/undo", json={"expect": listed["cursor"]["undo"]["id"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["entry"]["command"] == "Revert"
    assert (tmp_path / "projects/demo/files/a.md").read_text() == "one"
    listed = (await http.get("/api/projects/demo/history")).json()
    assert [e["state"] for e in listed["entries"][:3]] == ["live", "undone", "live"]
    redone = await http.post("/api/projects/demo/history/redo", json={})
    assert redone.status_code == 200
    assert (tmp_path / "projects/demo/files/a.md").read_text() == "two"


async def test_refusals_are_409_envelopes(client):
    http, app, _ = client
    # A project made through the store: no create Sync, so no entry at all.
    await app.state.store.apply(CreateProject(name="empty"), Author())
    r = await http.post("/api/projects/empty/history/undo", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "nothing_to_undo"
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    r = await http.post("/api/projects/demo/history/undo", json={"expect": "h_stale"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "history_out_of_date"


async def test_a_conflict_is_409_with_the_conflicts_in_detail(client):
    http, app, tmp_path = client
    await http.post("/api/projects/demo/agents", json={"name": "x", "position": {"x": 0, "y": 0}})
    # a run folder appears under the agent, written by "a run"
    (tmp_path / "projects/demo/agents/x/runs/r1").mkdir()
    r = await http.post("/api/projects/demo/history/undo", json={})
    assert r.status_code == 409
    body = r.json()["error"]
    assert body["code"] == "history_conflict" and "agents/x/runs" in body["detail"]
    forced = await http.post("/api/projects/demo/history/undo", json={"force": True})
    assert forced.status_code == 200
    assert "agents/x/runs" in forced.json()["entry"]["skipped"]


async def test_undo_is_refused_while_the_agent_runs(client):
    http, app, _ = client
    await http.post("/api/projects/demo/agents", json={"name": "x", "position": {"x": 0, "y": 0}})
    app.state.runs._starting.add("demo/x")
    try:
        r = await http.post("/api/projects/demo/history/undo", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "run_in_progress"
    finally:
        app.state.runs._starting.discard("demo/x")


async def test_history_changed_frames_carry_entry_and_cursor(client):
    http, app, _ = client
    queue = app.state.hub.subscribe("demo")
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    frames = []
    while not queue.empty():
        frames.append(queue.get_nowait())
    history = [f for f in frames if f["type"] == "history.changed"]
    assert len(history) == 1
    assert history[0]["payload"]["entry"]["command"] == "WriteFile"
    assert history[0]["payload"]["cursor"]["undo"]["id"] == history[0]["payload"]["entry"]["id"]


async def test_undo_turn_is_refused_while_an_agent_in_the_range_runs(client):
    """The range undo-turn reverts is the turn's entries and everything
    undoable after them — a later entry on another agent counts, and that
    agent may be running."""
    http, app, _ = client
    await app.state.store.apply(
        CreateAgent(project="demo", name="a", position=Position(x=0, y=0)),
        Author(kind="assistant", id="t1"),
    )
    await http.post("/api/projects/demo/agents", json={"name": "b", "position": {"x": 0, "y": 0}})
    app.state.runs._starting.add("demo/b")
    try:
        r = await http.post("/api/projects/demo/history/undo-turn", json={"turn_id": "t1"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "run_in_progress"
        listed = (await http.get("/api/projects/demo/history")).json()
        assert listed["entries"][0]["command"] == "CreateAgent"
    finally:
        app.state.runs._starting.discard("demo/b")


async def test_the_turn_route_says_what_undoing_a_turn_would_revert(client):
    """BUG-021: the panel's 200-entry window is not the log; the server says."""
    http, app, _ = client
    store = app.state.store
    turn = Author(kind="assistant", id="t1")
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), turn)
    await store.apply(WriteFile(project="demo", path="files/b.md", text="two"), Author())
    first = store.history("demo").entries[-2]
    res = await http.get("/api/projects/demo/history/turns/t1")
    assert res.status_code == 200
    assert res.json() == {"undoable": True, "count": 2, "later": 1, "undone": False}
    res = await http.get("/api/projects/demo/history/turns/t-none")
    assert res.status_code == 200
    assert res.json() == {"undoable": False, "count": 0, "later": 0, "undone": False}
    # A turn that only started a run has no entries: not undone, not undoable.
    await store.undo_range("demo", Author(), from_entry_id=first.id)
    res = await http.get("/api/projects/demo/history/turns/t1")
    assert res.json() == {"undoable": False, "count": 0, "later": 0, "undone": True}


async def test_one_entry_shape_reaches_the_client_from_get_frame_and_response(client):
    """BUG-018: GET /history, the history.changed frame and the revert
    response all carry `entry_view` — `state` on, the hashes off."""
    http, app, _ = client
    queue = app.state.hub.subscribe("demo")
    await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
    frame = next(e for e in drain(queue) if e["type"] == "history.changed")
    listed = (await http.get("/api/projects/demo/history")).json()["entries"][0]
    assert frame["payload"]["entry"] == listed
    assert "before" not in listed["files"][0] and listed["state"] == "live"
    res = await http.post("/api/projects/demo/history/undo", json={})
    assert set(res.json()["entry"]) == set(listed)


# -- the guards again under the lock (Pass 8 final wave, M1) ------------


async def _until(predicate, timeout: float = 5.0) -> None:
    """Poll for a positive signal; fail when it does not come."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        assert loop.time() < deadline, "the signal did not come"
        await asyncio.sleep(0.005)


def _waiters(lock: asyncio.Lock) -> int:
    return len(lock._waiters or ())


def _start_turn(app):
    app.state.assistant._claimed.add("demo")
    return lambda: app.state.assistant._claimed.discard("demo")


def _start_sync(app):
    task = asyncio.ensure_future(asyncio.Event().wait())
    app.state.environments._live["demo"] = _Slot("sync", task, Author())

    def end() -> None:
        app.state.environments._live.pop("demo", None)
        task.cancel()

    return end


def _start_run(app):
    app.state.runs._starting.add("demo/x")
    return lambda: app.state.runs._starting.discard("demo/x")


@pytest.mark.parametrize(
    ("edited", "start", "code"),
    [
        ("files/a.md", _start_turn, "turn_in_progress"),
        ("environment/requirements.in", _start_sync, "environment_busy"),
        ("agents/x/soul.md", _start_run, "run_in_progress"),
    ],
)
async def test_an_undo_queued_behind_a_stage_run_copy_is_checked_again_under_the_lock(
    client, monkeypatch, edited, start, code
):
    """The route checks the turn, the sync and the runs before the lock. A
    copy of a stage run holds the lock for seconds, and a run's records do
    not make the undo out of date (R8). So a turn, a sync or a run that
    starts while the undo waits must refuse it under the lock, with the
    code of the route's check, and the undo changes nothing."""
    http, app, tmp_path = client
    store = app.state.store
    project = tmp_path / "projects/demo"
    runner = Author(kind="agent_run", id="T")
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), Author())
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="S"), Author(kind="agent_run", id="S"))
    await store.apply(CreateRunFolder(project="demo", agent="x", run_id="T"), runner)
    (project / "agents/x/runs/S/pages.json").write_bytes(b"{}\n")
    await store.apply(WriteFile(project="demo", path=edited, text="the edit\n"), Author())
    edit = store.history("demo").entries[-1]

    original = confined.write_stream
    entered, release = threading.Event(), threading.Event()

    def held_stream(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(confined, "write_stream", held_stream)
    copy = CopyRunFiles(
        project="demo", agent="x", run_id="T", source_run="S", paths=["agents/x/runs/T/pages.json"]
    )
    copying = asyncio.create_task(store.apply(copy, runner))
    end = None
    try:
        await _until(entered.is_set)
        lock = store._locks["demo"]
        undo = asyncio.create_task(http.post("/api/projects/demo/history/undo", json={"expect": edit.id}))
        await _until(lambda: _waiters(lock) == 1)  # the route's check passed; it waits at the lock
        end = start(app)
        release.set()
        await copying
        res = await undo
    finally:
        release.set()
        if end is not None:
            end()
    assert res.status_code == 409, res.text
    assert res.json()["error"]["code"] == code
    assert (project / edited).read_text() == "the edit\n"
    assert [e.command for e in store.history("demo").entries[-2:]] == ["WriteFile", "CopyRunFiles"]
    assert store.history_status("demo").undo.id == edit.id
