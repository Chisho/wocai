"""The production image serves the built frontend from the one FastAPI
process (SPEC §9, §10). Dev and the test suite mount nothing."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def static_root(tmp_path: Path) -> Path:
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Wocai</title>", encoding="utf-8")
    (root / "assets" / "app-abc123.js").write_text("console.log('hi')", encoding="utf-8")
    return root


@pytest.fixture
async def http(tmp_path: Path, monkeypatch, static_root: Path):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", str(static_root))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_root_serves_index_with_no_cache(http):
    res = await http.get("/")
    assert res.status_code == 200
    assert "Wocai" in res.text
    assert res.headers["cache-control"] == "no-cache"


async def test_hashed_assets_are_immutable(http):
    res = await http.get("/assets/app-abc123.js")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"


async def test_an_app_route_falls_back_to_index(http):
    res = await http.get("/some/client/route")
    assert res.status_code == 200
    assert "Wocai" in res.text


async def test_a_head_request_for_an_app_route_falls_back_too(http):
    res = await http.head("/some/client/route")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-cache"


async def test_a_missing_asset_is_404_not_index(http):
    res = await http.get("/assets/missing.js")
    assert res.status_code == 404


async def test_api_and_health_are_not_shadowed(http):
    res = await http.get("/api/health")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")


async def test_an_unknown_api_path_is_404_not_index(http):
    """Final review, Important 3: the mount at `/` matches every path, so
    without the guard a GET no API route serves (a typo, a POST-only route,
    `/ws` over plain HTTP) got `200 text/html`. Never HTML: an API client
    must see the error, and dev (no mount) answers 404 for the same GETs."""
    for path in ("/api/nope", "/api/projects/x/history/undo", "/ws", "/ws/x"):
        res = await http.get(path)
        assert res.status_code == 404, path
        assert not res.headers["content-type"].startswith("text/html"), path
        assert "<title>" not in res.text, path
    res = await http.head("/api/nope")
    assert res.status_code == 404
    # The client-route fallback beside them still works.
    assert (await http.get("/apiary")).status_code == 200


async def test_traversal_stays_inside_the_static_root(http, tmp_path: Path):
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    res = await http.get("/../secret.txt")
    assert res.status_code in (200, 404)
    assert "nope" not in res.text
    res = await http.get("/%2e%2e/secret.txt")
    assert "nope" not in res.text


def test_a_static_root_that_is_not_a_folder_fails_at_startup(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", str(tmp_path / "absent"))
    (tmp_path / "projects").mkdir()
    with pytest.raises(RuntimeError, match="WOCAI_STATIC_ROOT"):
        create_app()


async def test_nothing_is_mounted_without_the_setting(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/")).status_code == 404
