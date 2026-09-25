"""GET /api/runtime (Phase 8A): what the frontend needs to build an "Open in
VS Code" link into the container — the container name and the projects root
as the container sees it."""

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def roots(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    return tmp_path


async def _runtime() -> dict:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/runtime")
    assert response.status_code == 200
    return response.json()


async def test_the_container_name_comes_from_the_environment(roots, monkeypatch):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", "wocai")
    body = await _runtime()
    assert body == {"container_name": "wocai", "projects_root": (roots / "projects").as_posix()}


async def test_no_variable_means_no_container(roots, monkeypatch):
    monkeypatch.delenv("WOCAI_CONTAINER_NAME", raising=False)
    assert (await _runtime())["container_name"] is None


@pytest.mark.parametrize("blank", ["", "   "])
async def test_a_blank_variable_counts_as_unset(roots, monkeypatch, blank):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", blank)
    assert (await _runtime())["container_name"] is None


async def test_the_name_is_trimmed(roots, monkeypatch):
    monkeypatch.setenv("WOCAI_CONTAINER_NAME", "  wocai-dev ")
    assert (await _runtime())["container_name"] == "wocai-dev"
