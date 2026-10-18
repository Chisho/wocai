"""The export API (Pass 5, security M2 and L2): `POST
/api/projects/{id}/export` writes one snapshot and gives its facts and a
single-use token; `GET /api/exports/{token}` streams the file once and
removes it; `DELETE /api/exports/{token}` cancels it. The tests look at the
export area on disk: a temp file that stays is the failure."""

from __future__ import annotations

import asyncio
import contextlib
import io
import os
import re
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from starlette.testclient import TestClient

from wocai.api.deps import current_author
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateStage

USER = Author()


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    from wocai.main import create_app

    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_EXPORTS_ROOT", str(tmp_path / "exports"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    return create_app()


@pytest.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def _project(app, name: str = "demo") -> str:
    """A project made through the store, with an agent and a stage. No sync
    starts: the store's command does not start one, the API route does."""
    store = app.state.store
    result = await store.apply(CreateProject(name=name), USER)
    await store.apply(
        CreateAgent(project=result.project_id, name="x", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project=result.project_id, agent="x", name="a"), USER)
    return result.project_id


async def _export(client, project: str = "demo") -> dict:
    response = await client.post(f"/api/projects/{project}/export")
    assert response.status_code == 200, response.text
    return response.json()


def _area(tmp_path: Path) -> list[Path]:
    area = tmp_path / "exports"
    return list(area.iterdir()) if area.exists() else []


async def test_an_export_gives_the_facts_and_a_token_of_128_bits(app, client, tmp_path):
    await _project(app)
    body = await _export(client)
    assert re.fullmatch(r"[0-9a-f]{32}", body["token"])
    assert body["file_name"] == "demo.zip"
    assert body["expires_at"].endswith("Z")
    assert body["files"] > 0 and body["left_out"] == 0
    assert body["importable"] is True and body["warnings"] == []
    assert body["zip_bytes"] > 0 and body["content_bytes"] > 0
    [file] = _area(tmp_path)
    assert file.stat().st_size == body["zip_bytes"]
    assert file.stat().st_mode & 0o777 == 0o600


async def test_the_download_streams_once_then_the_file_is_gone(app, client, tmp_path):
    await _project(app)
    token = (await _export(client))["token"]
    r = await client.get(f"/api/exports/{token}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == 'attachment; filename="demo.zip"'
    assert r.headers["content-length"] == str(len(r.content))
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert ZipFile(io.BytesIO(r.content)).testzip() is None
    assert _area(tmp_path) == []
    again = await client.get(f"/api/exports/{token}")
    assert again.status_code == 404 and again.json()["error"]["code"] == "not_found"


async def test_a_token_that_is_not_32_hex_is_not_found(client):
    for token in ("abc", "0" * 31 + "G", "0" * 33, "0" * 31 + "A"):
        response = await client.get(f"/api/exports/{token}")
        assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


async def test_a_cross_site_download_is_refused_and_the_ticket_stays(app, client, tmp_path):
    await _project(app)
    token = (await _export(client))["token"]
    cross = await client.get(f"/api/exports/{token}", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross.status_code == 403 and cross.json()["error"]["code"] == "forbidden_origin"
    foreign = await client.get(f"/api/exports/{token}", headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403 and foreign.json()["error"]["code"] == "forbidden_origin"
    assert len(_area(tmp_path)) == 1
    ok = await client.get(
        f"/api/exports/{token}",
        headers={"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost:5173"},
    )
    assert ok.status_code == 200
    assert _area(tmp_path) == []


async def test_a_token_of_another_author_is_not_found(app, client, tmp_path):
    await _project(app)
    token = (await _export(client))["token"]
    app.dependency_overrides[current_author] = lambda: Author(kind="user", id="someone-else")
    try:
        response = await client.get(f"/api/exports/{token}")
        assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"
        assert (await client.delete(f"/api/exports/{token}")).status_code == 404
    finally:
        app.dependency_overrides.pop(current_author)
    assert len(_area(tmp_path)) == 1
    assert (await client.get(f"/api/exports/{token}")).status_code == 200


async def test_an_export_is_refused_during_a_sync(client, app, tmp_path):
    await _project(app)
    app.state.environments.start_sync("demo", update=False, author=USER)
    try:
        response = await client.post("/api/projects/demo/export")
    finally:
        await app.state.environments.wait_idle("demo")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "environment_busy"
    assert "Export it when the sync has ended" in error["message"]
    assert _area(tmp_path) == []


async def test_an_export_is_refused_during_a_run(client, app, monkeypatch, tmp_path):
    await _project(app)
    monkeypatch.setattr(app.state.runs, "busy", lambda project: "x/r1")
    response = await client.post("/api/projects/demo/export")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "run_in_progress"
    assert error["message"] == "Run x/r1 is in progress. Export the project when the run has ended."
    assert _area(tmp_path) == []


async def test_an_export_is_refused_during_an_assistant_turn(client, app, monkeypatch, tmp_path):
    await _project(app)
    monkeypatch.setattr(app.state.assistant, "has_live_turn", lambda project: True)
    response = await client.post("/api/projects/demo/export")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "turn_in_progress"
    assert "Export it when the turn has ended" in error["message"]
    assert _area(tmp_path) == []


@pytest.mark.parametrize("content", [b"{not json", b'{"models": []}\xff\xfe'], ids=["not JSON", "not UTF-8"])
async def test_an_unreadable_model_settings_file_refuses_the_export(client, app, tmp_path, content):
    await _project(app)
    (tmp_path / "config" / "models.json").write_bytes(content)
    response = await client.post("/api/projects/demo/export")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "export_refused"
    assert error["message"] == (
        "The model settings cannot be read, so the export cannot check the files for keys. "
        "Correct the models in Settings, then export."
    )
    assert _area(tmp_path) == []


async def test_a_project_over_the_size_limits_refuses_the_export_with_409(client, app, tmp_path, monkeypatch):
    from wocai.store import transfer_format

    await _project(app)
    (app.state.store.project_root("demo") / "files" / "zbig.bin").write_bytes(b"x" * 100_001)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 100_000)
    response = await client.post("/api/projects/demo/export")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "export_refused"
    assert error["message"] == (
        "files/zbig.bin is larger than 100,000 bytes, the limit for one file in an export. "
        "Make the file smaller or remove it, then export."
    )
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_FILE_MAX_BYTES", 1_000_000)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", 100_000)
    response = await client.post("/api/projects/demo/export")
    assert response.status_code == 409
    assert response.json()["error"]["message"] == (
        "This project is larger than 100,000 bytes, the limit for an export. Remove files, then export."
    )
    assert _area(tmp_path) == []


async def test_a_refused_snapshot_frees_its_slot(client, app, tmp_path):
    """A key in a file refuses the export (Task 4); the reservation is
    released, so two other exports still fit in the app."""
    for name in ("a", "b", "c"):
        await _project(app, name)
    (tmp_path / "config" / "models.json").write_text(
        '{"models": [{"label": "m", "base_url": "https://api.example/v1", '
        '"model": "m", "api_key": "sk-test-0123456789abcdef"}]}',
        encoding="utf-8",
    )
    leak = app.state.store.project_root("a") / "files" / "leak.txt"
    leak.write_text("key: sk-test-0123456789abcdef\n", encoding="utf-8")
    refused = await client.post("/api/projects/a/export")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "export_refused"
    assert "sk-test" not in refused.text
    await _export(client, "b")
    await _export(client, "c")
    assert len(_area(tmp_path)) == 2


async def test_a_second_export_of_a_project_replaces_the_first(app, client, tmp_path):
    await _project(app)
    first = (await _export(client))["token"]
    second = (await _export(client))["token"]
    assert first != second
    assert len(_area(tmp_path)) == 1
    assert (await client.get(f"/api/exports/{first}")).status_code == 404
    assert (await client.get(f"/api/exports/{second}")).status_code == 200
    assert _area(tmp_path) == []


async def test_a_third_export_in_the_app_is_refused(app, client, tmp_path):
    for name in ("a", "b", "c"):
        await _project(app, name)
    await _export(client, "a")
    await _export(client, "b")
    response = await client.post("/api/projects/c/export")
    assert response.status_code == 409 and response.json()["error"]["code"] == "export_busy"
    assert len(_area(tmp_path)) == 2


async def test_a_cancelled_export_frees_its_slot(app, client, tmp_path):
    for name in ("a", "b", "c"):
        await _project(app, name)
    token = (await _export(client, "a"))["token"]
    await _export(client, "b")
    response = await client.delete(f"/api/exports/{token}")
    assert response.status_code == 204
    assert len(_area(tmp_path)) == 1
    assert (await client.get(f"/api/exports/{token}")).status_code == 404
    await _export(client, "c")
    assert len(_area(tmp_path)) == 2


async def test_an_expired_token_is_gone_and_its_file_removed(app, client, monkeypatch, tmp_path):
    await _project(app)
    tickets = app.state.exports
    start = tickets.clock()
    token = (await _export(client))["token"]
    assert len(_area(tmp_path)) == 1
    monkeypatch.setattr(tickets, "clock", lambda: start + 601)
    tickets.purge()
    assert _area(tmp_path) == []
    assert (await client.get(f"/api/exports/{token}")).status_code == 404


async def test_an_expired_export_holds_no_app_slot_before_the_purge(app, client, monkeypatch, tmp_path):
    for name in ("a", "b", "c"):
        await _project(app, name)
    tickets = app.state.exports
    start = tickets.clock()
    await _export(client, "a")
    await _export(client, "b")
    monkeypatch.setattr(tickets, "clock", lambda: start + 601)  # the purge timer has not run
    token = (await _export(client, "c"))["token"]
    assert len(_area(tmp_path)) == 1
    assert (await client.get(f"/api/exports/{token}")).status_code == 200


async def test_an_expired_token_is_not_found_before_the_purge(app, client, monkeypatch, tmp_path):
    await _project(app)
    tickets = app.state.exports
    start = tickets.clock()
    token = (await _export(client))["token"]
    monkeypatch.setattr(tickets, "clock", lambda: start + 601)
    assert (await client.get(f"/api/exports/{token}")).status_code == 404
    assert _area(tmp_path) == []


async def test_a_download_that_streams_now_makes_the_project_busy(app, tmp_path):
    await _project(app)
    tickets = app.state.exports
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        token = (await http.post("/api/projects/demo/export")).json()["token"]
    tickets.take(token, "local")
    try:
        with pytest.raises(Exception) as exc:
            tickets.reserve("demo", "local")
        assert getattr(exc.value, "code", None) == "export_busy"
    finally:
        tickets.finish(token)
    assert _area(tmp_path) == []
    tickets.reserve("demo", "local")
    tickets.release("demo")


@pytest.mark.parametrize("spec_version", ["2.3", "2.4"])
async def test_a_dropped_download_removes_the_file(app, tmp_path, spec_version):
    """The client goes away after the first block: the rest of the file is
    never sent, and the export file is removed (L2). Both ASGI paths of
    Starlette's streaming response: a 2.3 server reports the drop through
    `receive`, a 2.4 server through an OSError from `send`."""
    await _project(app)
    # Random bytes do not compress: the zip is many 64 KiB blocks long.
    (app.state.store.project_root("demo") / "files" / "big.bin").write_bytes(os.urandom(512 * 1024))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        token = (await http.post("/api/projects/demo/export")).json()["token"]
    assert len(_area(tmp_path)) == 1

    sent: list[dict] = []
    first_block = asyncio.Event()

    async def receive() -> dict:
        await first_block.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.body":
            if first_block.is_set():
                raise OSError("the client went away")
            sent.append(message)
            first_block.set()
            await asyncio.sleep(0.05)
            return
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": f"/api/exports/{token}",
        "raw_path": f"/api/exports/{token}".encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"test")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    with contextlib.suppress(Exception):
        await asyncio.wait_for(app(scope, receive, send), timeout=10)

    assert sent[0]["type"] == "http.response.start" and sent[0]["status"] == 200
    bodies = [m for m in sent if m["type"] == "http.response.body"]
    assert len(bodies) == 1 and bodies[0]["more_body"] is True
    assert len(bodies[0]["body"]) == 64 * 1024
    assert _area(tmp_path) == []
    with pytest.raises(Exception) as exc:
        app.state.exports.take(token, "local")
    assert getattr(exc.value, "code", None) == "not_found"


def test_the_startup_sweep_removes_files_that_a_crash_left(app, tmp_path):
    (tmp_path / "exports").mkdir()
    (tmp_path / "exports" / "export-old.zip").write_bytes(b"x")
    with TestClient(app):
        pass
    assert list((tmp_path / "exports").iterdir()) == []


async def test_a_foreign_origin_cannot_start_an_export(app, client, tmp_path):
    await _project(app)
    response = await client.post("/api/projects/demo/export", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden_origin"
    assert _area(tmp_path) == []


async def test_a_foreign_origin_cannot_cancel_an_export(app, client, tmp_path):
    await _project(app)
    token = (await _export(client))["token"]
    response = await client.delete(f"/api/exports/{token}", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert len(_area(tmp_path)) == 1


async def test_the_export_of_a_missing_project_is_not_found(client, tmp_path):
    response = await client.post("/api/projects/nope/export")
    assert response.status_code == 404
    assert _area(tmp_path) == []


async def test_the_zip_holds_no_author_id(app, client):
    app.dependency_overrides[current_author] = lambda: Author(kind="user", id="zz-author-7f3a")
    try:
        await _project(app)
        await app.state.store.apply(
            CreateStage(project="demo", agent="x", name="b"), Author(kind="user", id="zz-author-7f3a")
        )
        token = (await _export(client))["token"]
        response = await client.get(f"/api/exports/{token}")
    finally:
        app.dependency_overrides.pop(current_author)
    assert response.status_code == 200
    body = response.content
    assert b"zz-author-7f3a" not in body
    with ZipFile(io.BytesIO(body)) as archive:
        for info in archive.infolist():
            assert b"zz-author-7f3a" not in archive.read(info)


async def test_a_project_with_a_non_ascii_id_downloads_and_exports_again(app, client, tmp_path):
    """A folder renamed by hand can hold a non-ASCII id. Its file name goes
    out per RFC 6266: an ASCII fallback and the UTF-8 form. The id has a
    letter that a project id can use, so the export is not refused."""
    await _project(app)
    root = app.state.store.projects_root
    (root / "demo").rename(root / "日本-notes")
    token = (await _export(client, "日本-notes"))["token"]
    response = await client.get(f"/api/exports/{token}")
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        "attachment; filename=\"__-notes.zip\"; filename*=UTF-8''%E6%97%A5%E6%9C%AC-notes.zip"
    )
    assert ZipFile(io.BytesIO(response.content)).testzip() is None
    assert _area(tmp_path) == []
    second = (await _export(client, "日本-notes"))["token"]
    assert (await client.get(f"/api/exports/{second}")).status_code == 200
    assert _area(tmp_path) == []


async def test_a_response_that_cannot_be_built_ends_its_ticket(app, client, monkeypatch, tmp_path):
    """Any error after `take` removes the file and frees the project's slot:
    a ticket never stays `streaming` with no stream."""
    from wocai.api import transfer

    await _project(app)
    token = (await _export(client))["token"]

    def broken(*args, **kwargs):
        raise RuntimeError("the response cannot be built")

    monkeypatch.setattr(transfer._OneShotDownload, "__init__", broken)
    with pytest.raises(RuntimeError):
        await client.get(f"/api/exports/{token}")
    monkeypatch.undo()
    assert _area(tmp_path) == []
    assert app.state.exports._by_project == {}
    again = (await _export(client))["token"]
    assert (await client.get(f"/api/exports/{again}")).status_code == 200
