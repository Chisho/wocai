"""What a live run freezes (SPEC §5): structure is refused, files stay
editable. The run's one stage is the fake Copilot, held until the test
releases it."""

import asyncio
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import finish_stage, say, use_fake_copilot, wocai_calls, write
from tests.junctions import make_junction, short_name
from wocai.main import create_app
from wocai.store.author import Author
from wocai.store.canvas import read_canvas, write_canvas
from wocai.store.commands import MoveFile, WriteFile


class Held:
    """The one run of the fixture, held mid-stage until `release`."""

    def __init__(self, app, run_id: str) -> None:
        self.app = app
        self.run_id = run_id
        root = app.state.store.project_root("demo")
        self.folder = root / "agents/extractor/runs" / run_id

    def release(self) -> None:
        (self.folder / "10-extract" / "release").write_text("go", encoding="utf-8")

    async def started(self) -> None:
        log = self.folder / "run.log"
        for _ in range(600):
            if log.exists() and "[message] 10-extract working" in log.read_text(encoding="utf-8"):
                return
            await asyncio.sleep(0.05)
        raise AssertionError("the fake Copilot did not start")


async def input_node(http) -> str:
    """An Input node on files/notes.md; gives its id."""
    await http.put("/api/projects/demo/file", params={"path": "files/notes.md"}, json={"text": "x"})
    placed = await http.post(
        "/api/projects/demo/nodes", json={"path": "files/notes.md", "position": {"x": 0, "y": 0}}
    )
    return placed.json()["node_id"]


async def at_the_lock(store, project: str = "demo") -> None:
    """Until a command waits for the project lock: the route's own check is
    behind it then."""
    for _ in range(600):
        if store._locks[project]._waiters:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("no command came to the lock")


@pytest.fixture
async def live(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    use_fake_copilot(
        monkeypatch,
        tmp_path,
        [[
            say("working"),
            {"wait_for": "{prompt_dir}/release"},
            write("{run_dir}/out.md", "x"),
            *finish_stage("{run_dir}/out.md"),
        ]],
    )
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    with wocai_calls(app):
        async with http:
            await http.post("/api/projects", json={"name": "demo"})
            await http.post(
                "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
            )
            await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
            started = await http.post("/api/projects/demo/agents/extractor/runs")
            held = Held(app, started.json()["run_id"])
            await held.started()
            yield http, app, held
            held.release()
            await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/demo/agents/extractor", None),
        ("PATCH", "/api/projects/demo/agents/extractor", {"name": "renamed"}),
        ("POST", "/api/projects/demo/agents/extractor/stages", {"name": "late"}),
        ("PATCH", "/api/projects/demo/agents/extractor/stages/10-extract", {"name": "renamed"}),
        ("DELETE", "/api/projects/demo/agents/extractor/stages/10-extract", None),
        ("POST", "/api/projects/demo/agents/extractor/stages/reorder", {"order": ["10-extract"]}),
        ("DELETE", "/api/projects/demo", None),
        ("PATCH", "/api/projects/demo", {"name": "renamed"}),
    ],
)
async def test_structural_edits_are_refused_while_a_run_is_live(live, method, path, body):
    http, _, _ = live
    response = await http.request(method, path, json=body)
    assert response.status_code == 409, f"{method} {path} was allowed mid-run"
    assert response.json()["error"]["code"] == "run_in_progress"


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/demo/agents/{agent}", None),
        ("PATCH", "/api/projects/demo/agents/{agent}", {"name": "renamed"}),
        ("POST", "/api/projects/demo/agents/{agent}/stages", {"name": "late"}),
        ("PATCH", "/api/projects/demo/agents/{agent}/stages/10-extract", {"name": "renamed"}),
        ("DELETE", "/api/projects/demo/agents/{agent}/stages/10-extract", None),
        ("POST", "/api/projects/demo/agents/{agent}/stages/reorder", {"order": ["10-extract"]}),
        (
            "POST",
            "/api/projects/demo/move",
            {"path": "agents/{agent}/soul.md", "to": "agents/{agent}/workspace/soul.md"},
        ),
        ("PATCH", "/api/projects/demo/nodes/{node}", {"path": "agents/{agent}"}),
        ("PATCH", "/api/projects/demo/nodes/{node}", {"path": "agents/{agent}/soul.md"}),
        (
            "POST",
            "/api/projects/demo/nodes",
            {"path": "agents/{agent}/workspace/x.py", "position": {"x": 0, "y": 0}},
        ),
    ],
)
async def test_another_spelling_of_the_agent_does_not_pass_the_guard(live, method, path, body):
    """The guard compares names as text; NTFS opens the folder for another
    case and for the 8.3 name. Each route refuses the name itself."""
    http, app, _ = live
    root = app.state.store.project_root("demo")
    (root / "agents/extractor/workspace/x.py").write_text("x", encoding="utf-8")
    node = await input_node(http)
    before = sorted(file.as_posix() for file in (root / "agents").rglob("*") if "runs" not in file.parts)
    for agent in filter(None, ["EXTRACTOR", short_name(root / "agents/extractor")]):
        filled = body and {key: value.replace("{agent}", agent) if isinstance(value, str) else value
                           for key, value in body.items()}
        target = path.replace("{agent}", agent).replace("{node}", node)
        response = await http.request(method, target, json=filled)
        assert response.status_code == 404, f"{method} {path} was allowed mid-run as {agent}"
        assert response.json()["error"]["code"] == "not_found"
    assert before == sorted(file.as_posix() for file in (root / "agents").rglob("*") if "runs" not in file.parts)


async def test_the_move_route_folds_the_first_folder_too(live):
    http, app, _ = live
    response = await http.post(
        "/api/projects/demo/move",
        json={"path": "Agents/extractor/soul.md", "to": "Agents/extractor/workspace/soul.md"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert (app.state.store.project_root("demo") / "agents/extractor/soul.md").is_file()


async def test_the_node_routes_take_the_exact_first_folder_and_fold_it_for_the_guard(live):
    """The repoint refuses the spelling. A hand edit of canvas.json can
    still hold it: the guard of the delete folds it."""
    http, app, _ = live
    node = await input_node(http)
    patched = await http.patch(f"/api/projects/demo/nodes/{node}", json={"path": "Agents/extractor/soul.md"})
    assert patched.status_code == 404
    root = app.state.store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = "Agents/extractor/soul.md"
    write_canvas(root, canvas)
    response = await http.delete(f"/api/projects/demo/nodes/{node}", params={"delete_backing": "true"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert (app.state.store.project_root("demo") / "agents/extractor/soul.md").is_file()


@pytest.mark.parametrize(
    "path,code",
    [("agents/EXTRACTOR", "not_found"), ("AGENTS", "not_found"), ("agents", "invalid_name")],
)
async def test_a_hand_edited_node_path_does_not_pass_the_guard(live, path, code):
    """The handler checks the node's path under the lock: canvas.json can
    hold what the repoint refuses now."""
    http, app, _ = live
    node = await input_node(http)
    root = app.state.store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = path
    write_canvas(root, canvas)
    response = await http.delete(f"/api/projects/demo/nodes/{node}", params={"delete_backing": "true"})
    assert response.json()["error"]["code"] == code
    assert (root / "agents/extractor/soul.md").is_file()


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/demo/agents/other", None),
        ("PATCH", "/api/projects/demo/agents/other", {"name": "renamed"}),
        ("POST", "/api/projects/demo/agents/other/stages", {"name": "late"}),
        ("PATCH", "/api/projects/demo/agents/other/stages/10-extract", {"name": "renamed"}),
        ("DELETE", "/api/projects/demo/agents/other/stages/10-extract", None),
        ("POST", "/api/projects/demo/agents/other/stages/reorder", {"order": ["10-extract"]}),
        ("DELETE", "/api/projects/demo/nodes/{node}?delete_backing=true", None),
        ("POST", "/api/projects/demo/move", {"path": "agents/other/soul.md", "to": "agents/other/workspace/soul.md"}),
        ("POST", "/api/projects/demo/move", {"path": "files/notes.md", "to": "agents/other/workspace/notes.md"}),
    ],
)
async def test_a_structural_route_checks_again_under_the_lock(live, method, path, body):
    """A run can start while the command waits behind a copy."""
    http, app, _ = live
    made = await http.post("/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}})
    await http.post("/api/projects/demo/agents/other/stages", json={"name": "extract"})
    store, runs = app.state.store, app.state.runs
    (store.project_root("demo") / "files/notes.md").write_text("x", encoding="utf-8")
    folder = store.project_root("demo") / "agents/other"
    before = sorted(file.as_posix() for file in folder.rglob("*"))
    target = path.replace("{node}", made.json()["node_id"])
    async with store._hold(("demo",)):
        waiting = asyncio.create_task(http.request(method, target, json=body))
        await at_the_lock(store)
        runs._starting.add("demo/other")
    response = await waiting
    runs._starting.discard("demo/other")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert before == sorted(file.as_posix() for file in folder.rglob("*"))


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("DELETE", "/api/projects/second", None),
        ("PATCH", "/api/projects/second", {"name": "renamed"}),
    ],
)
@pytest.mark.parametrize("work", ["run", "turn"])
async def test_a_project_route_checks_again_under_the_lock(live, method, path, body, work):
    """A run or a turn can start while the command waits behind a copy."""
    http, app, _ = live
    await http.post("/api/projects", json={"name": "second"})
    store, runs, assistant = app.state.store, app.state.runs, app.state.assistant
    held, key, code = (
        (runs._starting, "second/agent", "run_in_progress")
        if work == "run"
        else (assistant._claimed, "second", "turn_in_progress")
    )
    async with store._hold(("second",)):
        waiting = asyncio.create_task(http.request(method, path, json=body))
        await at_the_lock(store, "second")
        held.add(key)
    response = await waiting
    held.discard(key)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == code
    assert store.project_root("second").is_dir()
    assert "renamed" not in store.project_ids()


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/projects/DEMO", None),
        ("DELETE", "/api/projects/DEMO", None),
        ("PATCH", "/api/projects/DEMO", {"name": "renamed"}),
        ("DELETE", "/api/projects/DEMO/agents/extractor", None),
        ("DELETE", "/api/projects/DEMO/agents/extractor/stages/10-extract", None),
        ("POST", "/api/projects/DEMO/agents/extractor/stages/reorder", {"order": ["10-extract"]}),
        ("POST", "/api/projects/DEMO/move", {"path": "agents/extractor/soul.md", "to": "files/soul.md"}),
    ],
)
async def test_another_spelling_of_the_project_does_not_pass_the_guards(live, method, path, body):
    """The guards and the project lock compare the id as text; NTFS opens
    the folder for another case. The id must be the exact name of the folder."""
    http, app, _ = live
    root = app.state.store.project_root("demo")
    before = sorted(file.as_posix() for file in root.rglob("*") if "runs" not in file.parts)
    response = await http.request(method, path, json=body)
    assert response.status_code == 404, f"{method} {path} was allowed mid-run"
    assert response.json()["error"]["code"] == "project_not_found"
    assert "'demo'" in response.json()["error"]["message"]
    assert before == sorted(file.as_posix() for file in root.rglob("*") if "runs" not in file.parts)


async def test_a_live_run_is_refused_by_its_exact_name(live):
    http, _, held = live
    response = await http.delete(f"/api/projects/demo/agents/extractor/runs/{held.run_id}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert held.folder.is_dir()


async def test_another_spelling_of_the_agent_does_not_delete_a_live_run(live):
    """A review proved it: the route compared the text, and NTFS found the
    folder."""
    http, app, held = live
    root = app.state.store.project_root("demo")
    for agent in filter(None, ["EXTRACTOR", short_name(root / "agents/extractor")]):
        response = await http.delete(f"/api/projects/demo/agents/{agent}/runs/{held.run_id}")
        assert response.status_code == 404, agent
        assert response.json()["error"]["code"] == "not_found"
    assert (held.folder / "run.log").is_file()


async def test_a_short_name_of_a_live_run_does_not_delete_it(live):
    http, _, held = live
    short = short_name(held.folder)
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    response = await http.delete(f"/api/projects/demo/agents/extractor/runs/{short}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert (held.folder / "run.log").is_file()


async def test_a_run_folder_that_is_a_junction_is_no_run(live, tmp_path):
    http, app, _ = live
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/keep.md").write_text("x", encoding="utf-8")
    runs_folder = app.state.store.project_root("demo") / "agents/extractor/runs"
    make_junction(runs_folder / "20260101-000000", tmp_path / "elsewhere")
    response = await http.delete("/api/projects/demo/agents/extractor/runs/20260101-000000")
    assert response.status_code == 404
    assert (tmp_path / "elsewhere/keep.md").is_file()


async def test_deleting_a_run_checks_again_under_the_lock(live):
    """A resume can hold the run while the delete waits behind a copy. The
    id is held before the run has a task."""
    http, app, _ = live
    await http.post("/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}})
    store, runs = app.state.store, app.state.runs
    folder = store.project_root("demo") / "agents/other/runs/20260101-000000"
    folder.mkdir(parents=True)
    key = "demo/other/20260101-000000"
    async with store._hold(("demo",)):
        waiting = asyncio.create_task(http.delete("/api/projects/demo/agents/other/runs/20260101-000000"))
        await at_the_lock(store)
        runs._kinds[key] = "agent"
    response = await waiting
    del runs._kinds[key]
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert folder.is_dir()


async def test_the_route_refuses_a_run_that_is_held_with_no_task_yet(live):
    http, app, _ = live
    await http.post("/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}})
    runs = app.state.runs
    folder = app.state.store.project_root("demo") / "agents/other/runs/20260101-000000"
    folder.mkdir(parents=True)
    runs._kinds["demo/other/20260101-000000"] = "agent"
    response = await http.delete("/api/projects/demo/agents/other/runs/20260101-000000")
    del runs._kinds["demo/other/20260101-000000"]
    assert response.status_code == 409
    assert folder.is_dir()


async def test_a_finished_run_can_be_deleted_by_its_exact_name(live):
    http, app, held = live
    held.release()
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    response = await http.delete(f"/api/projects/demo/agents/extractor/runs/{held.run_id}")
    assert response.status_code == 200
    assert not held.folder.exists()
    held.folder.mkdir(parents=True)
    (held.folder / "10-extract").mkdir()


async def test_a_short_name_of_a_run_cannot_resume_it(live):
    """The run would be held under the short name, and a delete by its
    exact name would pass the held check."""
    http, app, held = live
    short = short_name(held.folder)
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    held.release()
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    response = await http.post(f"/api/projects/demo/agents/extractor/runs/{short}/resume")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_an_entry_with_a_folded_first_folder_is_refused_by_the_undo_guard(live):
    """`agent_of`: on NTFS `Agents/x` is `agents/x`, and a hand edit of
    canvas.json can leave that spelling in an entry."""
    http, app, _ = live
    node = await input_node(http)
    root = app.state.store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = "Agents/extractor/soul.md"
    write_canvas(root, canvas)
    moved = await http.patch(f"/api/projects/demo/nodes/{node}", json={"position": {"x": 5, "y": 5}})
    assert moved.status_code == 200
    response = await http.post("/api/projects/demo/history/undo", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_the_undo_guard_sees_the_target_of_a_move(live):
    """Undo takes the file out of the agent's folder, so the target counts
    as a path of the entry."""
    http, app, _ = live
    store = app.state.store
    await store.apply(WriteFile(project="demo", path="files/x.md", text="X"), Author())
    await store.apply(
        MoveFile(project="demo", path="files/x.md", to="agents/extractor/workspace/x.md"), Author()
    )
    response = await http.post("/api/projects/demo/history/undo", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_editing_a_file_is_still_allowed_while_a_run_is_live(live):
    """Only STRUCTURE is frozen. SPEC §6's repair flow has the Assistant fixing
    rules and scripts, and a user may fix a typo in a soul while a run is going;
    neither moves a folder out from under the run."""
    http, _, _ = live
    response = await http.put(
        "/api/projects/demo/file",
        params={"path": "agents/extractor/soul.md"},
        json={"text": "# edited mid-run"},
    )
    assert response.status_code == 200


async def test_another_agent_is_unaffected_by_this_agents_run(live):
    http, _, _ = live
    created = await http.post(
        "/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}}
    )
    assert created.status_code == 200
    assert (await http.delete("/api/projects/demo/agents/other")).status_code == 200


async def test_run_progress_reaches_a_websocket_subscriber(live):
    """The run monitor is fed by these events, so "progress is streamed" has to
    be proved against the real hub rather than assumed from the emit callback."""
    http, app, held = live
    queue = app.state.hub.subscribe("demo")
    held.release()
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    run_events = [event for event in events if event["type"] == "run.changed"]
    assert run_events, "no run.changed event reached the hub"
    assert run_events[-1]["payload"]["status"] == "finished"
    assert run_events[-1]["payload"]["agent_path"] == "agents/extractor"


async def test_deleting_a_live_agents_backing_folder_by_node_id_is_refused(live):
    """Found by review. The node-delete route reaches the same folders the
    guarded structural routes do, just by node id — and with delete_backing it
    rmtree's `agents/<a>/` out from under a running loop."""
    http, _, _ = live
    view = (await http.get("/api/projects/demo")).json()
    agent = next(n for n in view["canvas"]["nodes"] if n["path"] == "agents/extractor")
    response = await http.delete(
        f"/api/projects/demo/nodes/{agent['id']}", params={"delete_backing": "true"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


async def test_placing_a_stage_node_is_allowed_while_a_run_is_live(live):
    """BUG-052: a node moves no folder, and the run does not read the canvas."""
    http, app, _ = live
    view = (await http.get("/api/projects/demo")).json()
    stage = next(n for n in view["canvas"]["nodes"] if n["type"] == "stage")
    assert (await http.delete(f"/api/projects/demo/nodes/{stage['id']}")).status_code == 200
    agent = next(n for n in (await http.get("/api/projects/demo")).json()["canvas"]["nodes"] if n["type"] == "agent")
    assert agent["stages_not_on_canvas"] == ["10-extract"]

    placed = await http.post("/api/projects/demo/agents/extractor/stages/10-extract/node")

    assert placed.status_code == 200, placed.text
    body = placed.json()
    node = next(n for n in body["project"]["canvas"]["nodes"] if n["id"] == body["node_id"])
    assert node["path"] == "agents/extractor/workflow/10-extract"
    assert node["parent"] == agent["id"]
    agent = next(n for n in body["project"]["canvas"]["nodes"] if n["type"] == "agent")
    assert agent["stages_not_on_canvas"] == []


@pytest.mark.parametrize(
    "path,code",
    [
        ("/api/projects/demo/agents/EXTRACTOR/stages/10-extract/node", "not_found"),
        ("/api/projects/demo/agents/extractor/stages/10-EXTRACT/node", "not_found"),
        ("/api/projects/DEMO/agents/extractor/stages/10-extract/node", "project_not_found"),
    ],
)
async def test_the_stage_node_route_takes_only_the_exact_names(live, path, code):
    http, _, _ = live
    response = await http.post(path)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == code


async def test_removing_a_node_without_deleting_its_files_is_still_allowed(live):
    """Only the destructive half is frozen: taking a node off the canvas moves
    no folder, and SPEC §12 makes that the non-destructive default."""
    http, _, _ = live
    view = (await http.get("/api/projects/demo")).json()
    agent = next(n for n in view["canvas"]["nodes"] if n["path"] == "agents/extractor")
    response = await http.delete(f"/api/projects/demo/nodes/{agent['id']}")
    assert response.status_code == 200
