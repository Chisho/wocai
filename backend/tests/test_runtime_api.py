"""GET /api/runtime: what the frontend needs to build an "Open in VS Code"
link (copilot-local design §6) — the absolute path of the projects root on
this machine, for a `vscode://file/<drive>:/…` link."""

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def roots(tmp_path: Path, monkeypatch) -> Path:
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    return tmp_path


async def _runtime() -> dict:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/runtime")
    assert response.status_code == 200
    return response.json()


async def test_the_projects_root_is_the_absolute_windows_path(roots, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(roots / "projects"))
    body = await _runtime()
    assert body == {"projects_root": str((roots / "projects").resolve()), "sandbox": True, "copilot_version": None}
    assert Path(body["projects_root"]).drive


async def test_a_relative_projects_root_is_made_absolute(roots, monkeypatch):
    monkeypatch.chdir(roots)
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", "projects")
    assert (await _runtime())["projects_root"] == str((roots / "projects").resolve())
