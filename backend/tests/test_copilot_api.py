"""The token-checked routes of the `wocai` command (copilot-local design §7)."""

from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import EchoToolset
from wocai.copilot.tokens import Grant
from wocai.main import create_app
from wocai.store.author import Author


@pytest.fixture
def world(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    toolset = EchoToolset()
    grant = Grant(
        project="demo", author=Author(kind="assistant", id="t1"), kind="turn", toolset=toolset
    )
    return http, app, app.state.tokens.issue(grant), toolset


def header(token: str) -> dict:
    return {"X-Wocai-Token": token}


async def test_the_tools_route_lists_the_tools_of_the_grant(world):
    http, _, token, _ = world
    async with http:
        response = await http.get("/api/copilot/tools", headers=header(token))
    assert response.status_code == 200
    names = [tool["name"] for tool in response.json()]
    assert "echo" in names
    echo = next(tool for tool in response.json() if tool["name"] == "echo")
    assert echo["parameters"]["required"] == ["text"]
    assert echo["description"]


async def test_the_call_route_gives_the_result_of_the_tool(world):
    http, _, token, _ = world
    async with http:
        response = await http.post(
            "/api/copilot/call",
            headers=header(token),
            json={"name": "echo", "arguments": {"text": "hi"}},
        )
    assert response.status_code == 200
    assert response.json() == {"ok": True, "content": "hi"}


async def test_a_tool_that_says_error_gives_ok_false(world):
    http, _, token, _ = world
    async with http:
        response = await http.post(
            "/api/copilot/call", headers=header(token), json={"name": "refuse", "arguments": {}}
        )
    assert response.status_code == 200
    assert response.json() == {"ok": False, "content": "No."}


async def test_a_dead_token_gets_401_and_nothing_is_recorded(world):
    http, app, token, toolset = world
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        before = (await http.get("/api/projects/demo/history")).json()
        app.state.tokens.revoke(token)
        call = await http.post(
            "/api/copilot/call",
            headers=header(token),
            json={"name": "echo", "arguments": {"text": "late"}},
        )
        listing = await http.get("/api/copilot/tools", headers=header(token))
        after = (await http.get("/api/projects/demo/history")).json()
    for response in (call, listing):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "token_expired"
    assert toolset.calls == []
    assert after == before


async def test_no_token_gets_401(world):
    http, _, _, toolset = world
    async with http:
        listing = await http.get("/api/copilot/tools")
        call = await http.post("/api/copilot/call", json={"name": "echo", "arguments": {}})
    for response in (listing, call):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "token_missing"
    assert toolset.calls == []
