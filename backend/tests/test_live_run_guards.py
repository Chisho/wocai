"""What a live run freezes (SPEC §5): structure is refused, files stay
editable. The run's one stage is the fake Copilot, held until the test
releases it."""

import asyncio
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import finish_stage, say, use_fake_copilot, wocai_calls, write
from tests.junctions import short_name
from wocai.main import create_app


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
    ],
)
async def test_another_spelling_of_the_agent_does_not_pass_the_guard(live, method, path, body):
    """The guard compares names as text; NTFS opens the folder for another
    case and for the 8.3 name. Each route refuses the name itself."""
    http, app, _ = live
    root = app.state.store.project_root("demo")
    before = sorted(file.as_posix() for file in (root / "agents").rglob("*") if "runs" not in file.parts)
    for agent in filter(None, ["EXTRACTOR", short_name(root / "agents/extractor")]):
        filled = body and {key: value.replace("{agent}", agent) if isinstance(value, str) else value
                           for key, value in body.items()}
        response = await http.request(method, path.replace("{agent}", agent), json=filled)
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


async def test_the_delete_stage_route_checks_again_under_the_lock(live):
    """A run can start while the delete waits behind a copy."""
    http, app, _ = live
    await http.post("/api/projects/demo/agents", json={"name": "other", "position": {"x": 1, "y": 1}})
    await http.post("/api/projects/demo/agents/other/stages", json={"name": "extract"})
    store, runs = app.state.store, app.state.runs
    async with store._hold(("demo",)):
        waiting = asyncio.create_task(http.delete("/api/projects/demo/agents/other/stages/10-extract"))
        for _ in range(50):
            await asyncio.sleep(0)
        assert not waiting.done()
        runs._starting.add("demo/other")
    response = await waiting
    runs._starting.discard("demo/other")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"
    assert store.stage_folders("demo", "other") == ["10-extract"]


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


async def test_removing_a_node_without_deleting_its_files_is_still_allowed(live):
    """Only the destructive half is frozen: taking a node off the canvas moves
    no folder, and SPEC §12 makes that the non-destructive default."""
    http, _, _ = live
    view = (await http.get("/api/projects/demo")).json()
    agent = next(n for n in view["canvas"]["nodes"] if n["path"] == "agents/extractor")
    response = await http.delete(f"/api/projects/demo/nodes/{agent['id']}")
    assert response.status_code == 200
