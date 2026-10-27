"""The import API (Pass 5, security L5, I6, H1, M5): `POST
/api/project-imports` takes one export zip and makes a new project from it.
The answer names the new id and, for each agent, its model label and if a
model of that label is configured. The tests look at the real folders
in a temp projects root."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from tests.transfer_fixtures import USER, export_zip
from tests.zip_helpers import ZipSpec, make_zip
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, CreateStage, UpdateAgentSettings
from wocai.store.paths import STAGING_DIR
from wocai.store.store import ProjectStore

MODELS = (
    '{"models": [{"label": "glm", "base_url": "https://api.example/v1", '
    '"model": "glm-5", "api_key": "sk-test-0123456789abcdef"}]}'
)


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    from wocai.main import create_app

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_EXPORTS_ROOT", str(tmp_path / "exports"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "models.json").write_text(MODELS, encoding="utf-8")
    return create_app()


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def sender_zip(tmp_path: Path, agents: dict[str, str | None] | None = None) -> bytes:
    """A real export of the sender's project `demo`, made in a second store
    that the app does not know. Each agent gets the stage `a` and the model
    label given (None: no model)."""
    root = tmp_path / "sender"
    root.mkdir()
    store = ProjectStore(projects_root=root, exports_root=tmp_path / "sender-exports")
    await store.apply(CreateProject(name="demo"), USER)
    for index, (name, model) in enumerate((agents or {"x": "glm"}).items()):
        await store.apply(
            CreateAgent(project="demo", name=name, position=Position(x=index * 400, y=0)), USER
        )
        await store.apply(CreateStage(project="demo", agent=name, name="a"), USER)
        if model is not None:
            await store.apply(UpdateAgentSettings(project="demo", agent=name, model=model), USER)
    return await export_zip(store)


async def post_import(client: httpx.AsyncClient, data: bytes, **kwargs) -> httpx.Response:
    return await client.post(
        "/api/project-imports", files={"upload": ("demo.zip", data, "application/zip")}, **kwargs
    )


def staging_left(tmp_path: Path) -> list[str]:
    area = tmp_path / "projects" / STAGING_DIR
    return sorted(p.name for p in area.iterdir()) if area.is_dir() else []


async def test_an_import_answers_the_new_id_and_each_agents_model(client, app, tmp_path):
    data = await sender_zip(tmp_path, {"x": "glm", "y": "gone", "z": None})
    r = await post_import(client, data)
    assert r.status_code == 200, r.text
    assert r.json() == {"id": "demo", "agents": [
        {"agent": "x", "model": "glm", "configured": True},
        {"agent": "y", "model": "gone", "configured": False},
        {"agent": "z", "model": None, "configured": False}]}
    root = tmp_path / "projects" / "demo"
    assert (root / "agents" / "y" / "workflow").is_dir()
    assert staging_left(tmp_path) == []


@pytest.mark.parametrize("content", [b"{not json", b'{"models": []}\xff\xfe'], ids=["not JSON", "not UTF-8"])
async def test_an_import_with_unreadable_model_settings_names_no_model_as_configured(
    client, app, tmp_path, content
):
    data = await sender_zip(tmp_path, {"x": "glm"})
    (tmp_path / "config" / "models.json").write_bytes(content)
    r = await post_import(client, data)
    assert r.status_code == 200, r.text
    assert r.json()["agents"] == [{"agent": "x", "model": "glm", "configured": False}]


async def test_a_refused_zip_is_400_import_refused_with_the_first_problem(client, app, tmp_path):
    data = make_zip([
        ZipSpec("demo/canvas.json", b'{"version": 2, "nodes": [], "edges": []}'),
        ZipSpec("demo/first.txt", b"a"),
        ZipSpec("demo/second.txt", b"b"),
    ])
    r = await post_import(client, data)
    assert r.status_code == 400, r.text
    error = r.json()["error"]
    assert error["code"] == "import_refused"
    assert error["message"] == (
        "The export holds demo/first.txt: an export cannot hold this entry. Nothing was imported."
    )
    assert app.state.store.project_ids() == []
    assert staging_left(tmp_path) == []


async def test_a_file_that_is_not_a_zip_is_400_import_refused(client, app, tmp_path):
    r = await post_import(client, b"not a zip at all")
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "import_refused"
    assert app.state.store.project_ids() == []


async def test_a_foreign_origin_cannot_import(client, app, tmp_path):
    data = await sender_zip(tmp_path)
    r = await post_import(client, data, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden_origin"
    assert app.state.store.project_ids() == []
    assert staging_left(tmp_path) == []


def test_the_startup_sweep_removes_a_staging_folder(app, tmp_path):
    left = tmp_path / "projects" / STAGING_DIR / ("0" * 32)
    (left / "files").mkdir(parents=True)
    (left / "files" / "a.txt").write_text("left by a crash", encoding="utf-8")
    with TestClient(app):
        assert not left.exists()
    assert staging_left(tmp_path) == []
