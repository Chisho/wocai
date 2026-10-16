"""Phase 9 Task 2: the /me routes — the user's settings, pins, layouts and
app-wide memory, keyed by the author id (`local` until Phase 10)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app

KEY = "sk-me-api-must-never-land-0001"


@pytest.fixture
async def http(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/projects", json={"name": "demo"})
        await app.state.environments.wait_idle("demo")
        yield client


def model(label: str) -> dict:
    return {"label": label, "base_url": "http://mock", "model": "fake-1", "api_key": f"{KEY}-{label}"}


async def test_settings_have_defaults_and_a_patch_keeps_what_it_does_not_send(http):
    assert (await http.get("/api/me/settings")).json() == {
        "version": 1,
        "appearance": {"theme": "auto", "accent": "blue", "text_size": "default"},
        "assistant_model": None,
        "pins": [],
    }
    await http.post("/api/config/models", json=model("glm"))
    chosen = await http.patch("/api/me/settings", json={"assistant_model": "glm"})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["assistant_model"] == "glm"
    themed = await http.patch(
        "/api/me/settings", json={"appearance": {"theme": "dark", "accent": "pink", "text_size": "larger"}}
    )
    assert themed.json()["assistant_model"] == "glm"
    assert themed.json()["appearance"] == {"theme": "dark", "accent": "pink", "text_size": "larger"}
    cleared = await http.patch("/api/me/settings", json={"assistant_model": None})
    assert cleared.json()["assistant_model"] is None
    assert cleared.json()["appearance"]["theme"] == "dark"


async def test_an_unknown_model_or_a_bad_appearance_is_refused(http):
    unknown = await http.patch("/api/me/settings", json={"assistant_model": "ghost"})
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == "not_found"
    bad = await http.patch("/api/me/settings", json={"appearance": {"accent": "neon"}})
    assert bad.status_code == 422
    assert (await http.get("/api/me/settings")).json()["assistant_model"] is None


async def test_a_corrupt_settings_file_is_a_named_error_on_every_route_that_reads_it(http, tmp_path):
    """RF4: a hand-edited settings.json that does not parse."""
    folder = tmp_path / "config" / "users" / "local"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_text("{", encoding="utf-8")
    for response in (
        await http.get("/api/me/settings"),
        await http.patch("/api/me/settings", json={"assistant_model": None}),
        await http.put("/api/me/pins/demo"),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "invalid_config"
        assert "config/users/local/settings.json" in response.json()["error"]["message"]
    assert (folder / "settings.json").read_text(encoding="utf-8") == "{"


async def test_pins_keep_their_order_and_pinning_twice_changes_nothing(http):
    await http.post("/api/projects", json={"name": "beta"})
    await http.put("/api/me/pins/beta")
    await http.put("/api/me/pins/demo")
    again = await http.put("/api/me/pins/beta")
    assert again.status_code == 200 and again.json()["pins"] == ["beta", "demo"]
    unpinned = await http.delete("/api/me/pins/beta")
    assert unpinned.json()["pins"] == ["demo"]
    assert (await http.delete("/api/me/pins/beta")).json()["pins"] == ["demo"]
    ghost = await http.put("/api/me/pins/ghost")
    assert ghost.status_code == 404 and ghost.json()["error"]["code"] == "project_not_found"


async def test_a_layout_round_trips_and_a_corrupt_one_reads_as_none(http, tmp_path):
    """RF4: the bad layout gives `layout: null` and a 200, so the shell opens
    the default layout instead of an error."""
    assert (await http.get("/api/me/layouts/demo")).json() == {"layout": None}
    body = {"dockview": {"grid": {"root": {"type": "branch"}}, "panels": {}}, "palette": "expanded"}
    assert (await http.put("/api/me/layouts/demo", json=body)).status_code == 204
    assert (await http.get("/api/me/layouts/demo")).json() == {"layout": body}
    path = tmp_path / "config" / "users" / "local" / "layouts" / "demo.json"
    path.write_text("{broken", encoding="utf-8")
    broken = await http.get("/api/me/layouts/demo")
    assert broken.status_code == 200 and broken.json() == {"layout": None}
    assert (await http.delete("/api/me/layouts/demo")).status_code == 204
    assert not path.exists()
    assert (await http.get("/api/me/layouts/ghost")).status_code == 404
    assert (await http.put("/api/me/layouts/ghost", json=body)).status_code == 404


async def test_a_layout_over_the_cap_is_refused(http, tmp_path):
    big = {"dockview": {"blob": "x" * 70_000}, "palette": "collapsed"}
    refused = await http.put("/api/me/layouts/demo", json=big)
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "layout_too_large"
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()


async def test_the_memory_routes_round_trip_and_refuse_a_key(http, tmp_path):
    assert (await http.get("/api/me/memory")).json() == {"text": ""}
    saved = await http.put("/api/me/memory", json={"text": "# Assistant memory (app-wide)\n\n- 2026-10-01: hi\n"})
    assert saved.status_code == 200 and "hi" in saved.json()["text"]
    assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()
    assert not (tmp_path / "config" / "assistant-memory.md").exists()
    await http.post("/api/config/models", json=model("m"))
    refused = await http.put("/api/me/memory", json={"text": f"- 2026-10-01: the key is {KEY}-m\n"})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "invalid_name"
    assert f"{KEY}-m" not in refused.text
    assert f"{KEY}-m" not in (await http.get("/api/me/memory")).json()["text"]


async def test_renaming_and_deleting_a_project_move_and_drop_its_pin_and_layout(http, tmp_path):
    layout = {"dockview": {}, "palette": "collapsed"}
    await http.put("/api/me/pins/demo")
    await http.put("/api/me/layouts/demo", json=layout)
    renamed = await http.patch("/api/projects/demo", json={"name": "renamed"})
    assert renamed.status_code == 200, renamed.text
    assert (await http.get("/api/me/settings")).json()["pins"] == ["renamed"]
    assert (await http.get("/api/me/layouts/renamed")).json() == {"layout": layout}
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()
    assert (await http.delete("/api/projects/renamed")).status_code == 204
    assert (await http.get("/api/me/settings")).json()["pins"] == []
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "renamed.json").exists()


async def test_app_settings_carry_no_assistant_model_and_config_memory_is_gone(http):
    assert "assistant_model" not in (await http.get("/api/config/app")).json()
    paths = (await http.get("/openapi.json")).json()["paths"]
    assert "/api/config/memory" not in paths
    assert {"/api/me/settings", "/api/me/memory"} <= set(paths)
