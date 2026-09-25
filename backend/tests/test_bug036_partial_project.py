"""BUG-036: a project folder that arrives before its canvas.json (a copy
into the running app's volume) must not make the watcher's change notice
fail. The folder is not a project yet: the notice names the changed files
and sends no canvas view."""

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app
from wocai.store.author import Author
from wocai.store.commands import ReconcileDiskChange


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects" / "copied" / "files").mkdir(parents=True)
    (tmp_path / "projects" / "copied" / "files" / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "config").mkdir()
    return create_app()


async def test_a_disk_change_in_a_folder_with_no_canvas_completes(app):
    await app.state.store.apply(
        ReconcileDiskChange(project="copied", paths=["files/a.txt"]),
        Author(kind="disk_edit", id="watcher"),
    )


async def test_reading_a_folder_with_no_canvas_is_a_404_not_a_500(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/projects/copied")
    assert response.status_code == 404
