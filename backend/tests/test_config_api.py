"""The settings routes: the app settings of Settings (copilot-local design
§9.1) and the settings of one agent."""

import json
from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def app_http(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    app = create_app()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, tmp_path


async def test_app_settings_round_trip_through_the_api(app_http):
    http, tmp_path = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        assert current["defaults"] == {
            "copilot_path": None,
            "agent_model": None,
            "assistant_model": None,
            "stage_time_limit_minutes": 20,
            "turn_time_limit_minutes": 15,
            "script_timeout_s": 120,
            "script_output_cap_bytes": 65536,
            "history_max_entries": 2000,
            "history_max_bytes": 268435456,
            "history_blob_cap_bytes": 8388608,
            "history_mirror_cap_bytes": 1048576,
        }
        current["defaults"].update(
            copilot_path="D:/Tools/Ana Maria/copilot.exe",
            agent_model="gpt-5",
            assistant_model="claude-sonnet-4.5",
            stage_time_limit_minutes=30,
            turn_time_limit_minutes=10,
        )
        saved = await http.put("/api/config/app", json=current)
        read = await http.get("/api/config/app")
    assert saved.status_code == 200, saved.text
    assert saved.json() == current and read.json() == current
    on_disk = json.loads((tmp_path / "config" / "app.json").read_text(encoding="utf-8"))
    assert on_disk["defaults"]["copilot_path"] == "D:/Tools/Ana Maria/copilot.exe"


async def test_a_stage_time_limit_of_zero_is_refused_with_the_field_named(app_http):
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["stage_time_limit_minutes"] = 0
        refused = await http.put("/api/config/app", json=current)
        stored = (await http.get("/api/config/app")).json()
    assert refused.status_code == 422
    assert [detail["loc"] for detail in refused.json()["detail"]] == [
        ["body", "defaults", "stage_time_limit_minutes"]
    ]
    assert stored["defaults"]["stage_time_limit_minutes"] == 20


@pytest.mark.parametrize("minutes", [0, 121])
async def test_a_turn_time_limit_out_of_range_is_refused(app_http, minutes):
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["turn_time_limit_minutes"] = minutes
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"][-1] == "turn_time_limit_minutes"


@pytest.mark.parametrize("field", ["agent_model", "assistant_model"])
async def test_a_copilot_model_over_100_characters_is_refused(app_http, field):
    """Both go to `--model`: the same limit for each."""
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"][field] = "m" * 101
        refused = await http.put("/api/config/app", json=current)
        current["defaults"][field] = "m" * 100
        accepted = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422 and refused.json()["detail"][0]["loc"][-1] == field
    assert accepted.status_code == 200


@pytest.mark.parametrize("field", ["agent_model", "assistant_model"])
@pytest.mark.parametrize("value", ["-p", "--add-dir=C:\\", "gpt 5", "gpt-5\n"])
async def test_a_copilot_model_that_is_a_flag_or_holds_a_space_is_refused(app_http, field, value):
    """The model is the value of --model (ruling R34, F9): the refusal names
    the field, so the Settings toast names it too."""
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"][field] = value
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422
    detail = refused.json()["detail"][0]
    assert detail["loc"][-1] == field
    assert "--model" in detail["msg"]


@pytest.mark.parametrize(
    "where, key, value",
    [
        ("defaults", "masking", {"enabled": True}),
        ("defaults", "compaction", {"enabled": True}),
        ("defaults", "stage_token_budget", 1000),
        ("defaults", "script_memory_cap_mb", 1024),
        ("top", "assistant_model", "glm"),
    ],
)
async def test_a_key_the_app_does_not_have_is_refused(app_http, where, key, value):
    """The old keys of the model engine are not settings now (extra forbidden)."""
    http, tmp_path = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        target = current["defaults"] if where == "defaults" else current
        target[key] = value
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"][-1] == key
    assert refused.json()["detail"][0]["type"] == "extra_forbidden"
    assert not (tmp_path / "config" / "app.json").exists()


async def test_a_422_body_never_echoes_the_input(app_http):
    """The error names the field and the rule, never the value (security L2)."""
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["copilot_path"] = ["sk-test-1234567890abcdef"]
        response = await http.put("/api/config/app", json=current)
    assert response.status_code == 422
    assert "sk-test-1234567890abcdef" not in response.text
    errors = response.json()["detail"]
    assert errors and all(set(error) == {"loc", "msg", "type"} for error in errors)
    assert errors[0]["loc"][-1] == "copilot_path"


async def test_an_old_key_in_app_json_is_a_409_that_names_the_file_and_the_field(app_http):
    """An app.json of an older Wocai holds keys that the app does not have
    now. The read refuses it loudly, and the file stays as it is."""
    http, tmp_path = app_http
    app_file = tmp_path / "config" / "app.json"
    old = json.dumps({"version": 1, "defaults": {"masking": {"enabled": True}, "script_timeout_s": 90}})
    app_file.write_text(old, encoding="utf-8")
    async with http:
        read = await http.get("/api/config/app")
    assert read.status_code == 409
    error = read.json()["error"]
    assert error["code"] == "invalid_config"
    assert "app.json" in error["message"] and "defaults.masking" in error["message"]
    assert error["detail"].startswith("defaults.masking")
    assert app_file.read_text(encoding="utf-8") == old


@pytest.mark.parametrize(
    "raw", [b"{not json", b'{"defaults": {"stage_time_limit_minutes": 0}}', b"\xff"],
    ids=["not JSON", "a bad value", "not UTF-8"],
)
async def test_an_invalid_app_json_is_invalid_config(app_http, raw):
    http, tmp_path = app_http
    (tmp_path / "config" / "app.json").write_bytes(raw)
    async with http:
        read = await http.get("/api/config/app")
    assert read.status_code == 409
    assert read.json()["error"]["code"] == "invalid_config"
    assert "app.json" in read.json()["error"]["message"]


async def test_no_model_route_is_left(app_http):
    """Copilot has its own models and its own sign-in: no model, key or
    price route stays (copilot-local design §9.3)."""
    http, _ = app_http
    async with http:
        listed = await http.get("/api/config/models")
        created = await http.post("/api/config/models", json={"label": "glm"})
    assert listed.status_code == 404 and created.status_code in (404, 405)


async def test_a_zero_or_negative_rail_is_refused_with_the_field_named(app_http):
    """Security M-5: a rail set to nonsense is a rail that lies."""
    http, _ = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["script_timeout_s"] = 0
        refused = await http.put("/api/config/app", json=current)
        assert refused.status_code == 422
        assert any(detail["loc"][-1] == "script_timeout_s" for detail in refused.json()["detail"])
        assert (await http.get("/api/config/app")).json()["defaults"]["script_timeout_s"] == 120
        current["defaults"]["script_timeout_s"] = 120
        for minutes in (0, 601):
            current["defaults"]["stage_time_limit_minutes"] = minutes
            refused = await http.put("/api/config/app", json=current)
            assert refused.status_code == 422
            assert any(detail["loc"][-1] == "stage_time_limit_minutes" for detail in refused.json()["detail"])
        current["defaults"]["stage_time_limit_minutes"] = 20
        assert (await http.put("/api/config/app", json=current)).status_code == 200
        await http.post("/api/projects", json={"name": "demo"})
        await http.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        response = await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": None, "time_limit_minutes": -1},
        )
        assert response.status_code == 422
        assert any(detail["loc"][-1] == "time_limit_minutes" for detail in response.json()["detail"])


async def test_agent_settings_default_to_nulls_before_anything_is_set(app_http):
    http, _ = app_http
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert settings == {
        "model": None,
        "time_limit_minutes": None,
        "outputs": [],
        "append_output": None,
    }


async def test_a_settings_patch_sets_only_the_fields_it_carries(app_http):
    """D2: PATCH is partial. The output template set on its own leaves the
    model alone, and a model set on its own leaves the template alone."""
    http, _ = app_http
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch("/api/projects/demo/agents/extractor/settings", json={"model": "glm"})
        patched = await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"outputs": [{"name": "report.md", "description": "The report."}]},
        )
        assert patched.status_code == 200, patched.text
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"time_limit_minutes": 15},
        )
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert settings == {
        "model": "glm",
        "time_limit_minutes": 15,
        "outputs": [{"name": "report.md", "description": "The report."}],
        "append_output": None,
    }


async def test_an_output_name_that_leaves_the_run_folder_is_refused(app_http):
    http, _ = app_http
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        response = await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"outputs": [{"name": "../soul.md"}]},
        )
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert response.status_code == 422
    assert settings["outputs"] == []


async def test_an_agents_model_is_a_copilot_model_name_with_no_registry_check(app_http):
    """copilot-local design §8.2: the agent's model is the Copilot model,
    free text up to 100 characters; it names no entry of the model list."""
    http, _ = app_http
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        response = await http.patch(
            "/api/projects/demo/agents/extractor/settings", json={"model": "gpt-5"}
        )
        too_long = await http.patch(
            "/api/projects/demo/agents/extractor/settings", json={"model": "m" * 101}
        )
        a_flag = await http.patch(
            "/api/projects/demo/agents/extractor/settings", json={"model": "--yolo"}
        )
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert response.status_code == 200, response.text
    assert too_long.status_code == 422
    assert a_flag.status_code == 422 and a_flag.json()["detail"][0]["loc"][-1] == "model"
    assert settings["model"] == "gpt-5"


async def test_append_output_through_the_settings_route(app_http):
    """R11: the Files panel's Promote is one PATCH with `append_output`."""
    http, _ = app_http
    settings = "/api/projects/demo/agents/extractor/settings"
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        await http.patch(settings, json={"outputs": [{"name": "report.md"}]})
        appended = await http.patch(
            settings, json={"append_output": {"name": "notes.md", "description": "Promoted."}}
        )
        assert appended.status_code == 200, appended.text
        current = (await http.get(settings)).json()
        again = await http.patch(settings, json={"append_output": {"name": "notes.md"}})
        both = await http.patch(settings, json={"outputs": [], "append_output": {"name": "x.md"}})
        history = (await http.get("/api/projects/demo/history")).json()
    assert [item["name"] for item in current["outputs"]] == ["report.md", "notes.md"]
    assert current["append_output"] is None
    assert again.status_code == 409 and again.json()["error"]["code"] == "name_conflict"
    assert both.status_code == 400 and both.json()["error"]["code"] == "invalid_name"
    assert history["entries"][0]["summary"] == "changed extractor's output template"  # newest first


async def test_the_api_never_gives_the_sandbox_key(app_http):
    http, tmp_path = app_http
    (tmp_path / "config" / "app.json").write_text(json.dumps({"defaults": {"sandbox": False}}), encoding="utf-8")
    async with http:
        read = await http.get("/api/config/app")
    assert read.status_code == 200
    assert "sandbox" not in read.json()["defaults"]


async def test_a_put_that_carries_the_sandbox_key_is_refused(app_http):
    """Only a hand edit of app.json sets the mode (sandbox design §8)."""
    http, tmp_path = app_http
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["sandbox"] = False
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "sandbox_setting"
    assert not (tmp_path / "config" / "app.json").exists()


async def test_a_put_keeps_the_sandbox_key_of_the_file(app_http):
    http, tmp_path = app_http
    path = tmp_path / "config" / "app.json"
    path.write_text(json.dumps({"defaults": {"sandbox": False}}), encoding="utf-8")
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["turn_time_limit_minutes"] = 11
        saved = await http.put("/api/config/app", json=current)
    assert saved.status_code == 200, saved.text
    held = json.loads(path.read_text(encoding="utf-8"))["defaults"]
    assert held["sandbox"] is False and held["turn_time_limit_minutes"] == 11
