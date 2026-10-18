"""CR-015, security M1: a request body that is too large is refused before the
app stores any of it (SPEC §11 "Request size").

The unit half runs the guard around a recording ASGI app, so "the app is not
called" is observed, not assumed. The app half runs the real app.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import httpx
import pytest
from starlette.responses import JSONResponse

import wocai.store.commands.files as file_commands
from wocai.api.guard import FORM_OVERHEAD_BYTES, REQUEST_MAX_BYTES, RequestSizeGuard
from wocai.main import create_app
from wocai.store import transfer_format

MIB = 1024 * 1024


class Recorder:
    """An inner app: it reads the whole body, then answers 200."""

    def __init__(self) -> None:
        self.calls = 0
        self.body = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            self.calls += 1
            return
        self.calls += 1
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            self.body += len(message.get("body", b""))
            if not message.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


def refuse(message: str) -> JSONResponse:
    return JSONResponse(status_code=413, content={"error": {"code": "request_too_large", "message": message}})


def client(
    inner: Recorder, upload: int = 100, project_import: int = 50, other: int = 10
) -> httpx.AsyncClient:
    guard = RequestSizeGuard(
        inner,
        upload_limit=upload,
        project_import_limit=project_import,
        other_limit=other,
        refuse=refuse,
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=guard), base_url="http://test")


async def chunks(*sizes: int):
    for size in sizes:
        yield b"x" * size


async def multipart_of(size: int):
    """A valid form with one file of `size` bytes, sent in 1 MiB pieces."""
    yield b'--x\r\nContent-Disposition: form-data; name="uploads"; filename="big.bin"\r\n\r\n'
    for _ in range(size // MIB):
        yield b"x" * MIB
    yield b"\r\n--x--\r\n"


# -- the guard around a recording app -------------------------------------


async def test_a_content_length_over_the_limit_is_refused_and_the_app_is_not_called():
    inner = Recorder()
    async with client(inner) as http:
        response = await http.post("/api/other", content=b"x" * 11)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert "10 bytes" in response.json()["error"]["message"]
    assert inner.calls == 0


async def test_a_body_at_the_limit_passes_and_one_byte_more_does_not():
    inner = Recorder()
    async with client(inner) as http:
        assert (await http.post("/api/other", content=b"x" * 10)).status_code == 200
        assert inner.body == 10
        assert (await http.post("/api/other", content=b"x" * 11)).status_code == 413


async def test_a_body_without_a_length_is_counted_and_refused_at_the_limit():
    inner = Recorder()
    async with client(inner) as http:
        ok = await http.post("/api/other", content=chunks(4, 6))
        assert ok.status_code == 200 and inner.body == 10
        over = await http.post("/api/other", content=chunks(4, 4, 4))
    assert over.status_code == 413
    assert over.json()["error"]["code"] == "request_too_large"
    # The app was called, and was given no more than the limit.
    assert inner.body == 10 + 8


async def test_the_answer_of_an_app_that_fails_on_the_cut_body_is_not_sent():
    """FastAPI answers 400 when reading the body raises; the client must get
    the 413 and nothing else."""

    async def failing(scope, receive, send):
        try:
            while (await receive()).get("more_body"):
                pass
        except Exception:  # noqa: BLE001
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"bad body"})

    guard = RequestSizeGuard(failing, upload_limit=100, project_import_limit=50, other_limit=10, refuse=refuse)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=guard), base_url="http://test") as http:
        response = await http.post("/x", content=chunks(6, 6))
    assert response.status_code == 413
    assert b"bad body" not in response.content


async def test_the_upload_route_has_its_own_limit():
    inner = Recorder()
    async with client(inner) as http:
        assert (await http.post("/api/projects/demo/files", content=b"x" * 100)).status_code == 200
        assert (await http.post("/api/projects/demo/files", content=b"x" * 101)).status_code == 413
        # Only a POST to that route; the same path with another method, and a
        # route that looks like it, have the general limit.
        assert (await http.put("/api/projects/demo/files", content=b"x" * 11)).status_code == 413
        assert (await http.post("/api/projects/demo/files/x", content=b"x" * 11)).status_code == 413
        assert (await http.post("/api/projects/a/b/files", content=b"x" * 11)).status_code == 413


async def test_the_project_import_route_has_its_own_limit():
    inner = Recorder()
    async with client(inner, upload=100, project_import=50, other=10) as http:
        assert (await http.post("/api/project-imports", content=b"x" * 50)).status_code == 200
        refused = await http.post("/api/project-imports", content=b"x" * 51)
        assert refused.status_code == 413
        assert "50 bytes" in refused.json()["error"]["message"]
        # Only a POST to that exact path: no other method, no longer path,
        # and the path is never read as a project id.
        assert (await http.post("/api/project-imports/x", content=b"x" * 10)).status_code == 200
        assert (await http.post("/api/project-imports/x", content=b"x" * 11)).status_code == 413
        assert (await http.post("/api/project-imports/", content=b"x" * 11)).status_code == 413
        assert (await http.put("/api/project-imports", content=b"x" * 11)).status_code == 413
        assert (await http.post("/api/projects/project-imports/files", content=b"x" * 51)).status_code == 200


def test_a_path_with_a_newline_after_the_import_route_has_the_general_limit():
    guard = RequestSizeGuard(Recorder(), upload_limit=100, project_import_limit=50, other_limit=10, refuse=refuse)
    assert guard.limit_for({"method": "POST", "path": "/api/project-imports"}) == 50
    assert guard.limit_for({"method": "POST", "path": "/api/project-imports\n"}) == 10
    assert guard.limit_for({"method": "GET", "path": "/api/project-imports"}) == 10


async def test_websocket_and_lifespan_scopes_pass_through():
    inner = Recorder()
    guard = RequestSizeGuard(inner, upload_limit=1, project_import_limit=1, other_limit=1, refuse=refuse)

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        raise AssertionError(message)

    await guard({"type": "websocket", "path": "/ws"}, receive, send)
    await guard({"type": "lifespan"}, receive, send)
    assert inner.calls == 2


# -- the real app ----------------------------------------------------------


def guard_of(app) -> RequestSizeGuard:
    """The guard in the middleware stack of `app`."""
    layer = app.build_middleware_stack()
    while not isinstance(layer, RequestSizeGuard):
        layer = layer.app
    return layer


def test_the_project_import_limit_is_one_gib_and_the_margin(tmp_path, monkeypatch):
    # The user's decision of 2026-10-18: 1 GiB in all, and the zip margin.
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    app = create_app()
    guard = guard_of(app)
    assert guard.project_import_limit == 1_082_130_432
    assert guard.upload_limit == 268_435_456 + FORM_OVERHEAD_BYTES  # the Files panel, unchanged


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    # The upload limit is the import cap plus the form: a small cap, so that
    # a body the guard refuses is still large enough to be spooled to disk.
    monkeypatch.setattr(file_commands, "IMPORT_TOTAL_MAX_BYTES", 8)
    monkeypatch.setattr(transfer_format, "PROJECT_IMPORT_TOTAL_MAX_BYTES", 8)
    return create_app()


def temp_files() -> set[str]:
    return {path.name for path in Path(tempfile.gettempdir()).iterdir()}


async def test_a_large_upload_is_refused_before_a_temp_file_is_made(app):
    before = temp_files()
    body = b"x" * (2 * MIB)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        response = await http.post(
            "/api/projects/demo/files",
            files={"uploads": ("big.bin", body, "application/octet-stream")},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert "1048584 bytes" in response.json()["error"]["message"]
    assert temp_files() - before == set()


async def test_a_large_project_import_is_refused_before_a_temp_file_is_made(app):
    # The limit is the import cap (8 here) plus the zip margin of 8 MiB.
    assert transfer_format.ZIP_MARGIN_BYTES == 8 * MIB
    before = temp_files()
    body = b"x" * (9 * MIB)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        response = await http.post(
            "/api/project-imports", files={"upload": ("demo.zip", body, "application/zip")}
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    assert "8388616 bytes" in response.json()["error"]["message"]
    assert temp_files() - before == set()
    assert app.state.store.project_ids() == []


async def test_a_large_upload_without_a_length_is_refused_too(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        response = await http.post(
            "/api/projects/demo/files",
            content=multipart_of(3 * MIB),
            headers={"Content-Type": "multipart/form-data; boundary=x"},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


async def test_a_small_upload_still_works(app, tmp_path):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        await http.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        response = await http.post(
            "/api/projects/demo/files", files={"uploads": ("a.txt", b"hi", "text/plain")}
        )
    assert response.status_code == 200, response.text
    assert (tmp_path / "projects" / "demo" / "files" / "a.txt").read_bytes() == b"hi"


async def test_a_json_route_refuses_a_body_of_32_mib_and_one_byte(app):
    text = b"a" * (REQUEST_MAX_BYTES - len(b'{"text":""}') + 1)
    body = b'{"text":"' + text + b'"}'
    assert len(body) == REQUEST_MAX_BYTES + 1
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        response = await http.put(
            "/api/projects/demo/file?path=files/a.txt",
            content=body,
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 413
        assert "32 MiB" in response.json()["error"]["message"]
        # The same body, one byte shorter, reaches the route (a missing project here).
        reached = await http.put(
            "/api/projects/demo/file?path=files/a.txt",
            content=body[:-3] + b'"}',
            headers={"Content-Type": "application/json"},
        )
    assert reached.status_code != 413


# -- odd requests -----------------------------------------------------------


async def test_a_content_length_of_non_ascii_digits_is_not_a_length():
    """"²".isdigit() is true and int("²") fails: such a header is not a
    length, and the body is counted as it arrives."""
    inner = Recorder()
    guard = RequestSizeGuard(inner, upload_limit=100, project_import_limit=50, other_limit=10, refuse=refuse)
    sent: list[dict] = []
    bodies = iter([{"type": "http.request", "body": b"x" * 5, "more_body": False}])

    async def receive():
        return next(bodies)

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/other",
        "headers": [(b"content-length", "²".encode("latin-1"))],
    }
    await guard(scope, receive, send)
    assert inner.calls == 1 and inner.body == 5
    assert sent[0]["status"] == 200


def test_a_path_with_a_newline_after_the_upload_route_has_the_general_limit():
    guard = RequestSizeGuard(Recorder(), upload_limit=100, project_import_limit=50, other_limit=10, refuse=refuse)
    assert guard.limit_for({"method": "POST", "path": "/api/projects/demo/files"}) == 100
    assert guard.limit_for({"method": "POST", "path": "/api/projects/demo/files\n"}) == 10
