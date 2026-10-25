"""Pass 8 (D7, C21, C22): the Output pin does not exist. An agent.json that
still holds a "pin" key reads with the key ignored and loses it at the next
write; an export of format version 1 is refused; no route, no tool argument
and no view field carries a pin."""

from __future__ import annotations

import io
import json
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest

from tests.env_helpers import run_managers
from tests.run_fixtures import make_run
from tests.worker_harness import worker_client
from tests.zip_helpers import DEFAULT_MANIFEST, ZipSpec, make_zip
from wocai.assistant.tools import ASSISTANT_TOOL_SPECS, AssistantToolset
from wocai.main import create_app
from wocai.models.types import ToolCall
from wocai.runtime.wiring import resolve_wiring
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    DeleteRun,
    UpdateAgentSettings,
    read_agent_settings,
)
from wocai.store.config import ConfigStore
from wocai.store.keyscan import KeyScanner
from wocai.store.paths import PathError
from wocai.store.project_import import plan_import
from wocai.store.store import CanvasView, EdgeView, NodeView, ProjectStore, ProjectView
from wocai.store.user_config import UserConfigStore

USER = Author()
ORIGIN = Position(x=0, y=0)
OPENAPI_JSON = Path(__file__).resolve().parent.parent / "openapi.json"
OLD_ENTRY = {"name": "report.md", "pin": "20261001-000000"}
CANVAS = ZipSpec("demo/canvas.json", b'{"version": 2, "nodes": [], "edges": []}')


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root, exports_root=tmp_path / "exports")
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return made


@pytest.fixture
def app_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://test")


def settings_path(store: ProjectStore) -> Path:
    return store.project_root("demo") / "agents/extractor/agent.json"


def write_old_settings(store: ProjectStore, entry: dict = OLD_ENTRY) -> None:
    """An agent.json as an earlier Wocai wrote it: each entry with a pin."""
    settings = {
        "model": None,
        "budgets": {"stage_token_budget": None, "max_iterations": None},
        "outputs": [entry],
    }
    settings_path(store).write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def test_no_pin_in_the_node_view_and_output_entry_schemas():
    schema = json.loads(OPENAPI_JSON.read_text(encoding="utf-8"))["components"]["schemas"]
    assert "pin" not in schema["NodeView"]["properties"]
    assert "pin" not in schema["OutputEntry"]["properties"]
    assert "PinRequest" not in schema


async def test_the_pin_route_is_gone(app_client):
    async with app_client as http:
        await http.post("/api/projects", json={"name": "p"})
        agent = await http.post(
            "/api/projects/p/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        await http.patch(
            "/api/projects/p/agents/extractor/settings", json={"outputs": [{"name": "report.md"}]}
        )
        node_id = f"out:{agent.json()['node_id']}:report.md"
        answer = await http.post("/api/projects/p/outputs/pin", json={"node_id": node_id, "run_id": None})
        assert answer.status_code in (404, 405), answer.text
        paths = (await http.get("/openapi.json")).json()["paths"]
    assert not any(path.endswith("/outputs/pin") for path in paths)


async def test_deleting_a_run_writes_no_agent_json(store):
    """An old agent.json names the run in a pin: the delete does not read
    or write it. The entry holds the run folder only, and the Output shows
    the newest succeeded run that is left."""
    await make_run(store, "20260930-000000", {"report.md": "zero"})
    await make_run(store, "20261001-000000", {"report.md": "one"})
    write_old_settings(store)
    before = settings_path(store).read_bytes()
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="20261001-000000"), USER)
    entry = store.history("demo").entries[-1]
    assert entry.command == "DeleteRun"
    assert entry.paths == ["agents/extractor/runs/20261001-000000"]
    assert settings_path(store).read_bytes() == before
    (output,) = [n for n in store.get_project("demo").canvas.nodes if n.type == "output"]
    assert output.status == "ok"
    assert output.resolved_path == "agents/extractor/runs/20260930-000000/report.md"


def test_wiring_has_one_refusal_for_an_output_with_no_file():
    assert "pin" not in NodeView.model_fields
    agent = NodeView(id="a1", type="agent", path="agents/extractor", label="extractor", status="ok")
    for status, resolved in (
        ("placeholder", None),
        ("missing", "agents/scanner/runs/20260902-090000/pages.csv"),
    ):
        upstream = NodeView(
            id="out:a0:pages.csv",
            type="output",
            path="agents/scanner/agent.json",
            parent="a0",
            label="pages.csv",
            status=status,
            resolved_path=resolved,
        )
        view = ProjectView(
            id="demo",
            canvas=CanvasView(
                nodes=[agent, upstream],
                edges=[EdgeView(id="e1", source=upstream.id, target="a1", type="chain", status="ok")],
            ),
            not_on_canvas=[],
            not_on_canvas_hidden=0,
            not_declared=[],
            not_declared_hidden=0,
        )
        with pytest.raises(PathError) as exc:
            resolve_wiring(view, "agents/extractor")
        assert exc.value.code == "upstream_not_produced"
        assert exc.value.message == "pages.csv has not been produced yet — run 'scanner' first."


async def test_an_agent_json_with_a_pin_key_reads_and_the_next_write_drops_it(store):
    write_old_settings(store)
    root = store.project_root("demo")
    assert read_agent_settings(root, "extractor").outputs[0].model_dump() == {
        "name": "report.md",
        "description": "",
    }
    await store.apply(UpdateAgentSettings(project="demo", agent="extractor", model="m"), USER)
    text = settings_path(store).read_text(encoding="utf-8")
    assert '"pin"' not in text
    assert json.loads(text)["outputs"] == [{"name": "report.md", "description": ""}]


async def test_the_export_writes_agent_json_with_no_pin_key_also_from_a_file_that_holds_one(store):
    write_old_settings(store)
    source = settings_path(store).read_bytes()
    snap = await store.export_snapshot("demo", KeyScanner([]), app_version="0.1.0")
    with store.exports.open(snap.name) as handle:
        zf = ZipFile(io.BytesIO(handle.read()))
    out = json.loads(zf.read("demo/agents/extractor/agent.json"))
    assert out["outputs"] == [{"name": "report.md", "description": ""}]
    assert json.loads(zf.read("wocai-export.json"))["version"] == 2
    assert settings_path(store).read_bytes() == source


def refusal(specs: list[ZipSpec], **kwargs) -> PathError:
    with pytest.raises(PathError) as exc:
        plan_import(ZipFile(io.BytesIO(make_zip(specs, **kwargs))))
    assert exc.value.code == "import_refused", exc.value.message
    return exc.value


def test_the_import_refuses_a_version_1_manifest_with_the_version_message():
    exc = refusal([CANVAS], manifest={**DEFAULT_MANIFEST, "version": 1})
    assert exc.message == "This export has format version 1. This Wocai reads version 2 only."


def test_the_import_refuses_an_agent_json_that_holds_pin_as_an_unknown_field():
    settings = {
        "model": None,
        "budgets": {"stage_token_budget": None, "max_iterations": None},
        "outputs": [{"name": "report.md", "description": "", "pin": None}],
    }
    agent_json = ZipSpec("demo/agents/x/agent.json", json.dumps(settings).encode("utf-8"))
    exc = refusal([CANVAS, agent_json])
    assert exc.message == (
        "agents/x/agent.json holds the field outputs.0.pin, which this Wocai does not know. "
        "An export holds no unknown field. Nothing was imported."
    )


async def test_update_node_has_no_pinned_run_and_get_canvas_has_no_pin(store, tmp_path):
    (spec,) = [spec for spec in ASSISTANT_TOOL_SPECS if spec.name == "update_node"]
    properties = spec.parameters["properties"]
    assert "pinned_run" not in properties
    assert sorted(properties["outputs"]["items"]["properties"]) == ["description", "name"]
    assert "pin" not in spec.description

    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "report.md"}]), USER
    )
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    runs, environments = run_managers(
        store=store,
        config=config,
        models=None,
        executor=worker_client(),
    )
    toolset = AssistantToolset(
        store=store, config=config, user_config=UserConfigStore(config), user="local",
        runs=runs, environments=environments,
        project="demo", author=Author(kind="assistant", id="20261025-120000"), redact=lambda text: text,
    )
    result = await toolset.dispatch(ToolCall(id="c1", name="get_canvas", arguments="{}"))
    assert not result.is_error, result.content
    nodes = json.loads(result.content)["nodes"]
    assert any(node["type"] == "output" for node in nodes)
    assert all("pin" not in node for node in nodes)

    output_id = next(node["id"] for node in nodes if node["type"] == "output")
    refused = await toolset.dispatch(
        ToolCall(id="c2", name="update_node", arguments=json.dumps({"node_id": output_id, "pinned_run": "r1"}))
    )
    assert refused.is_error
    assert "pinned_run" not in refused.content
