import json
from pathlib import Path

import httpx
import pytest

from tests.mock_openai import MockOpenAI, cut_text, ok_text, with_reasoning
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore

SECRET = "sk-never-echo-this-0001"


@pytest.fixture
def app_and_mock(tmp_path: Path, monkeypatch):
    """A real app whose model calls land in an in-process mock provider.

    `create_app` takes an optional ModelManager so tests can supply one built
    on the mock's transport. Without that seam the only way to test the API's
    model behavior would be to reach into module globals, and the fake-LLM
    integration tests need the same door.
    """
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    mock = MockOpenAI()
    manager = ModelManager(
        config=ConfigStore(config_root=tmp_path / "config"), client=mock.client()
    )
    app = create_app(model_manager=manager)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    return client, mock, tmp_path


def model_body(**overrides) -> dict:
    body = {
        "label": "glm",
        "base_url": "http://mock",
        "model": "glm-test",
        "api_key": SECRET,
        "temperature": 0.2,
        "max_tokens": 256,
    }
    body.update(overrides)
    return body


async def test_a_created_model_is_listed_without_its_key(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body())
        assert created.status_code == 200, created.text
        assert SECRET not in created.text
        listed = await http.get("/api/config/models")
    assert SECRET not in listed.text
    entry = listed.json()["models"][0]
    assert entry["label"] == "glm"
    assert entry["key_set"] is True
    assert "api_key" not in entry


async def test_no_config_response_ever_contains_the_key(app_and_mock):
    """The one assertion this whole feature exists to keep true (SPEC §8)."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        responses = [
            await http.get("/api/config/models"),
            await http.patch("/api/config/models/glm", json={"temperature": 0.9}),
            await http.get("/api/config/app"),
        ]
    for response in responses:
        assert SECRET not in response.text
        for size in (4, 8, 12):
            assert SECRET[-size:] not in response.text


async def test_patching_without_a_key_keeps_the_stored_one(app_and_mock):
    """A client that round-trips the masked view must not blank the key."""
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        patched = await http.patch("/api/config/models/glm", json={"temperature": 0.7})
        assert patched.status_code == 200
        assert patched.json()["temperature"] == 0.7
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == f"Bearer {SECRET}"


async def test_patching_with_a_key_replaces_it(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.patch("/api/config/models/glm", json={"api_key": "sk-rotated-00002"})
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == "Bearer sk-rotated-00002"


async def test_a_model_may_name_a_key_file_instead_of_an_inline_key(app_and_mock):
    """CR-002 delta L. The key on this machine already lives at config/zai.key;
    making the user paste it through a browser would create a second copy."""
    http, mock, tmp_path = app_and_mock
    (tmp_path / "config" / "provider.key").write_text(SECRET + "\n", encoding="utf-8")
    async with http:
        created = await http.post(
            "/api/config/models", json=model_body(api_key=None, api_key_file="provider.key")
        )
        assert created.status_code == 200, created.text
        assert created.json()["key_file"] == "provider.key"
        mock.push(ok_text("ok"))
        await http.post("/api/config/models/glm/test")
    assert mock.requests[0]["authorization"] == f"Bearer {SECRET}"


async def test_the_connection_test_reports_latency_and_the_reply(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        mock.push(ok_text("ok"))
        response = await http.post("/api/config/models/glm/test")
    body = response.json()
    assert body["ok"] is True
    assert body["model"] == "glm-test"
    assert body["sample"] == "ok"
    assert body["latency_ms"] >= 0


async def test_a_connection_test_with_a_cut_reply_is_not_ok_and_names_max_tokens(app_and_mock):
    """CR-013: every stage on this entry would end cut, so the test says so."""
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(max_tokens=256))
        mock.push(cut_text("ok, but"))
        response = await http.post("/api/config/models/glm/test")
    body = response.json()
    assert response.status_code == 200
    assert body["ok"] is False
    assert "max_tokens 256" in body["message"] and "Raise max_tokens" in body["message"]
    assert body["sample"] == "ok, but"


async def test_a_failing_connection_test_returns_the_envelope_not_a_500(app_and_mock):
    http, mock, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        mock.push((401, {"error": "nope"}))
        response = await http.post("/api/config/models/glm/test")
    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "model_unreachable"
    assert "model settings" in error["message"].lower()
    assert SECRET not in response.text


async def test_deleting_a_model_in_use_refuses_and_names_the_agents(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "glm"},
        )
        refused = await http.delete("/api/config/models/glm")
    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "model_in_use"
    assert "demo/extractor" in error["detail"]


async def test_deleting_with_a_replacement_repoints_every_agent(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/config/models", json=model_body(label="backup"))
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={"model": "glm"},
        )
        deleted = await http.delete("/api/config/models/glm", params={"replacement": "backup"})
        assert deleted.status_code == 204
        settings = await http.get("/api/projects/demo/agents/extractor/settings")
    assert settings.json()["model"] == "backup"


async def test_repointing_to_a_replacement_keeps_the_time_limit_and_the_output_template(app_and_mock):
    """D2: delete_model sends only `model`, so nothing else in agent.json is
    rewritten from a copy that could be stale."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/config/models", json=model_body(label="backup"))
        await http.post("/api/projects", json={"name": "demo"})
        await http.post(
            "/api/projects/demo/agents",
            json={"name": "extractor", "position": {"x": 0, "y": 0}},
        )
        await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={
                "model": "glm",
                "time_limit_minutes": 30,
                "outputs": [{"name": "report.md", "description": "The report."}],
            },
        )
        await http.delete("/api/config/models/glm", params={"replacement": "backup"})
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert settings == {
        "model": "backup",
        "time_limit_minutes": 30,
        "outputs": [{"name": "report.md", "description": "The report."}],
        "append_output": None,
    }


async def test_deleting_a_users_assistant_model_asks_for_a_replacement_and_moves_the_user(app_and_mock):
    """RF5 (R2): the Assistant's model is a setting of each user. A delete
    names every user who uses it; with a replacement, their setting changes."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        await http.post("/api/config/models", json=model_body(label="backup"))
        chosen = await http.patch("/api/me/settings", json={"assistant_model": "glm"})
        assert chosen.status_code == 200, chosen.text
        refused = await http.delete("/api/config/models/glm")
        assert refused.status_code == 409
        assert refused.json()["error"]["code"] == "model_in_use"
        assert "the Assistant's model of local" in refused.json()["error"]["detail"]
        deleted = await http.delete("/api/config/models/glm", params={"replacement": "backup"})
        assert deleted.status_code == 204
        settings = (await http.get("/api/me/settings")).json()
        labels = [m["label"] for m in (await http.get("/api/config/models")).json()["models"]]
    assert settings["assistant_model"] == "backup"
    assert labels == ["backup"]


async def test_a_replacement_must_itself_exist(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        response = await http.delete("/api/config/models/glm", params={"replacement": "ghost"})
    assert response.status_code == 404


async def test_the_label_in_the_path_wins_and_a_conflicting_body_is_refused(app_and_mock):
    """Renaming a model would orphan every agent.json referencing the old
    label, so a PATCH may not change it — and silently ignoring a supplied
    label would be worse than refusing it."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
        response = await http.patch("/api/config/models/glm", json={"label": "renamed"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"


async def test_app_settings_round_trip_through_the_api(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        assert current["defaults"]["stage_time_limit_minutes"] == 20
        assert current["defaults"]["agent_model"] is None
        current["defaults"]["stage_time_limit_minutes"] = 30
        current["defaults"]["agent_model"] = "gpt-5"
        saved = await http.put("/api/config/app", json=current)
    assert saved.json()["defaults"]["stage_time_limit_minutes"] == 30
    assert saved.json()["defaults"]["agent_model"] == "gpt-5"
    assert "max_iterations" not in saved.json()["defaults"]
    assert "stage_token_budget" not in saved.json()["defaults"]


async def test_a_zero_or_negative_rail_is_refused_with_the_field_named(app_and_mock):
    """Security M-5: a rail set to nonsense is a rail that lies."""
    http, _, _ = app_and_mock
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


async def test_masking_defaults_appear_in_app_settings(app_and_mock):
    """R12: the rails and their default values, with no app.json written."""
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
    assert current["defaults"]["masking"] == {
        "enabled": True,
        "trigger_ratio": 0.6,
        "keep_recent": 5,
        "min_clear_tokens": 20000,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("trigger_ratio", 0),
        ("trigger_ratio", 0.96),
        ("keep_recent", 0),
        ("min_clear_tokens", -1),
    ],
)
async def test_a_masking_field_out_of_range_is_refused_with_the_field_named(app_and_mock, field, value):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["masking"][field] = value
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422
    assert any(detail["loc"][-1] == field for detail in refused.json()["detail"])


async def test_masking_range_edges_that_are_valid_are_accepted(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["masking"]["trigger_ratio"] = 0.95
        current["defaults"]["compaction"]["trigger_ratio"] = 0.95
        current["defaults"]["masking"]["min_clear_tokens"] = 0
        saved = await http.put("/api/config/app", json=current)
    assert saved.status_code == 200
    assert saved.json()["defaults"]["masking"]["trigger_ratio"] == 0.95
    assert saved.json()["defaults"]["masking"]["min_clear_tokens"] == 0


async def test_compaction_defaults_appear_in_app_settings(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
    assert current["defaults"]["compaction"] == {
        "enabled": True,
        "trigger_ratio": 0.8,
        "keep_recent": 4,
        "max_per_attempt": 3,
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("trigger_ratio", 0),
        ("trigger_ratio", 0.96),
        ("keep_recent", 0),
        ("max_per_attempt", 0),
        ("max_per_attempt", 21),
    ],
)
async def test_a_compaction_field_out_of_range_is_refused_with_the_field_named(app_and_mock, field, value):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["compaction"][field] = value
        refused = await http.put("/api/config/app", json=current)
    assert refused.status_code == 422
    assert any(detail["loc"][-1] == field for detail in refused.json()["detail"])


async def test_compaction_range_edges_that_are_valid_are_accepted(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["masking"]["trigger_ratio"] = 0.6
        current["defaults"]["compaction"]["trigger_ratio"] = 0.95
        current["defaults"]["compaction"]["keep_recent"] = 1
        current["defaults"]["compaction"]["max_per_attempt"] = 20
        saved = await http.put("/api/config/app", json=current)
        assert saved.status_code == 200, saved.text
        current["defaults"]["compaction"]["max_per_attempt"] = 1
        saved_low = await http.put("/api/config/app", json=current)
    assert saved.json()["defaults"]["compaction"]["trigger_ratio"] == 0.95
    assert saved.json()["defaults"]["compaction"]["max_per_attempt"] == 20
    assert saved_low.status_code == 200, saved_low.text
    assert saved_low.json()["defaults"]["compaction"]["max_per_attempt"] == 1


async def test_a_compaction_trigger_below_the_masking_trigger_is_refused(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["masking"]["trigger_ratio"] = 0.7
        current["defaults"]["compaction"]["trigger_ratio"] = 0.6
        refused = await http.put("/api/config/app", json=current)
        assert refused.status_code == 422
        detail = refused.json()["detail"]
        assert any(d["loc"][-1] == "compaction" and "compaction.trigger_ratio" in d["msg"] for d in detail)
        assert all("masking.trigger_ratio" in d["msg"] for d in detail)
        assert "0.7" not in refused.text and "0.6" not in refused.text
        stored = (await http.get("/api/config/app")).json()
    assert stored["defaults"]["compaction"]["trigger_ratio"] == 0.8
    assert stored["defaults"]["masking"]["trigger_ratio"] == 0.6


async def test_equal_triggers_are_accepted(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["masking"]["trigger_ratio"] = 0.7
        current["defaults"]["compaction"]["trigger_ratio"] = 0.7
        saved = await http.put("/api/config/app", json=current)
    assert saved.status_code == 200, saved.text


async def test_an_app_json_with_masking_above_the_compaction_default_still_loads(app_and_mock):
    """The cross-field rule runs when settings are saved, not when they load:
    Settings must open on this file to fix it."""
    http, _, tmp_path = app_and_mock
    (tmp_path / "config" / "app.json").write_text(
        json.dumps({"version": 1, "defaults": {"masking": {"trigger_ratio": 0.85}}}),
        encoding="utf-8",
    )
    async with http:
        loaded = await http.get("/api/config/app")
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["defaults"]["masking"]["trigger_ratio"] == 0.85
    assert loaded.json()["defaults"]["compaction"]["trigger_ratio"] == 0.8


async def test_a_context_window_below_1024_is_refused(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        response = await http.post("/api/config/models", json=model_body(context_window=1023))
    assert response.status_code == 422
    assert any(detail["loc"][-1] == "context_window" for detail in response.json()["detail"])


async def test_the_model_view_carries_context_window(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body(context_window=64_000))
    assert created.status_code == 200, created.text
    assert created.json()["context_window"] == 64_000


async def test_a_patched_context_window_round_trips_and_null_clears_it(app_and_mock):
    """PATCH with the field absent keeps the stored value; an explicit null
    clears it — the same rule the key field already follows (R12)."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(context_window=128_000))
        kept = await http.patch("/api/config/models/glm", json={"temperature": 0.5})
        assert kept.json()["context_window"] == 128_000
        cleared = await http.patch("/api/config/models/glm", json={"context_window": None})
    assert cleared.json()["context_window"] is None


PRICES = {"input": 0.6, "cached_input": 0.11, "output": 2.2}


async def test_a_model_with_no_prices_shows_null(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body())
    assert created.status_code == 200, created.text
    assert created.json()["prices"] is None


async def test_prices_round_trip_and_an_absent_field_keeps_them(app_and_mock):
    """R3: prices are kept on the model entry, in models.json, and shown in
    the model view. A PATCH without the field keeps them."""
    http, _, tmp_path = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body(prices=PRICES))
        assert created.status_code == 200, created.text
        assert created.json()["prices"] == PRICES
        kept = await http.patch("/api/config/models/glm", json={"temperature": 0.5})
        assert kept.json()["prices"] == PRICES
        listed = await http.get("/api/config/models")
    assert listed.json()["models"][0]["prices"] == PRICES
    on_disk = json.loads((tmp_path / "config" / "models.json").read_text(encoding="utf-8"))
    assert on_disk["models"][0]["prices"] == PRICES


async def test_a_null_prices_clears_them(app_and_mock):
    """The context_window rule: an explicit null clears the stored value."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(prices=PRICES))
        cleared = await http.patch("/api/config/models/glm", json={"prices": None})
        assert cleared.status_code == 200, cleared.text
        listed = await http.get("/api/config/models")
    assert cleared.json()["prices"] is None
    assert listed.json()["models"][0]["prices"] is None


async def test_a_patch_with_prices_replaces_them_whole(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body(prices=PRICES))
        patched = await http.patch(
            "/api/config/models/glm", json={"prices": {"input": 1.0, "output": 3.0}}
        )
    assert patched.json()["prices"] == {"input": 1.0, "cached_input": None, "output": 3.0}


@pytest.mark.parametrize(
    "prices, field",
    [
        ({"input": -1, "output": 1}, "input"),
        ({"input": 1, "output": -0.5}, "output"),
        ({"input": 1, "cached_input": -2, "output": 1}, "cached_input"),
        ({"output": 1}, "input"),
    ],
)
async def test_a_negative_or_missing_price_is_refused_with_the_field_named(
    app_and_mock, prices, field
):
    http, _, _ = app_and_mock
    async with http:
        response = await http.post("/api/config/models", json=model_body(prices=prices))
    assert response.status_code == 422
    assert any(detail["loc"][-1] == field for detail in response.json()["detail"])


async def test_an_infinite_price_is_refused_and_no_model_is_made(app_and_mock):
    """`json.dumps` writes `Infinity`, which Python's JSON reader accepts.
    The body is sent as raw text: httpx's `json=` can refuse to encode it."""
    http, _, _ = app_and_mock
    body = json.dumps(model_body(prices={"input": float("inf"), "output": 1}))
    async with http:
        response = await http.post(
            "/api/config/models", content=body, headers={"content-type": "application/json"}
        )
        listed = await http.get("/api/config/models")
    assert response.status_code == 422
    assert any(detail["loc"][-1] == "input" for detail in response.json()["detail"])
    assert listed.json()["models"] == []


@pytest.mark.parametrize("token", ["NaN", "Infinity"])
async def test_a_non_finite_temperature_is_refused_and_models_json_is_unchanged(app_and_mock, token):
    """`models.json` would hold `null` for a NaN, and no entry would read."""
    http, _, root = app_and_mock
    models_file = root / "config" / "models.json"
    async with http:
        created = await http.post("/api/config/models", json=model_body())
        assert created.status_code == 200, created.text
        before = models_file.read_bytes()
        body = json.dumps(model_body(temperature=0.5)).replace("0.5", token)
        headers = {"content-type": "application/json"}
        refused_post = await http.post("/api/config/models", content=body, headers=headers)
        refused_patch = await http.patch(
            "/api/config/models/glm", content='{"temperature": %s}' % token, headers=headers
        )
        listed = await http.get("/api/config/models")
    assert refused_post.status_code == 422
    assert refused_patch.status_code == 422
    assert any(d["loc"][-1] == "temperature" for d in refused_patch.json()["detail"])
    assert models_file.read_bytes() == before
    assert listed.json()["models"][0]["temperature"] == 0.2


async def test_an_error_whose_input_holds_a_non_finite_number_is_still_a_422(app_and_mock):
    """The error for the missing `output` carries the whole prices object as
    its input, and that object holds `NaN`."""
    http, _, _ = app_and_mock
    body = json.dumps(model_body(prices={"input": float("nan")}))
    async with http:
        response = await http.post(
            "/api/config/models", content=body, headers={"content-type": "application/json"}
        )
    assert response.status_code == 422
    fields = {detail["loc"][-1] for detail in response.json()["detail"]}
    assert {"input", "output"} <= fields


async def test_a_422_body_never_echoes_the_input(app_and_mock):
    """A mis-shaped `api_key` is a secret the user typed: the error names the
    field and the rule, never the value (security L2)."""
    http, _, _ = app_and_mock
    secret = "sk-test-1234567890abcdef"
    async with http:
        response = await http.patch("/api/config/models/x", json={"api_key": [secret]})
    assert response.status_code == 422
    assert secret not in response.text
    errors = response.json()["detail"]
    assert errors and all(set(error) == {"loc", "msg", "type"} for error in errors)
    assert any(error["loc"][-1] == "api_key" or "api_key" in error["loc"] for error in errors)


async def test_agent_settings_default_to_nulls_before_anything_is_set(app_and_mock):
    http, _, _ = app_and_mock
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


async def test_a_settings_patch_sets_only_the_fields_it_carries(app_and_mock):
    """D2: PATCH is partial. The output template set on its own leaves the
    model alone, and a model set on its own leaves the template alone."""
    http, _, _ = app_and_mock
    async with http:
        await http.post("/api/config/models", json=model_body())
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


async def test_an_output_name_that_leaves_the_run_folder_is_refused(app_and_mock):
    http, _, _ = app_and_mock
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


async def test_an_agents_model_is_a_copilot_model_name_with_no_registry_check(app_and_mock):
    """copilot-local design §8.2: the agent's model is the Copilot model,
    free text up to 100 characters; it names no entry of the model list."""
    http, _, _ = app_and_mock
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
        settings = (await http.get("/api/projects/demo/agents/extractor/settings")).json()
    assert response.status_code == 200, response.text
    assert too_long.status_code == 422
    assert settings["model"] == "gpt-5"


async def test_a_base_url_carrying_a_key_is_refused_on_create_and_update(app_and_mock):
    """BUG-025: the base URL is displayed verbatim, so it may not hold a key."""
    http, _, _ = app_and_mock
    async with http:
        created = await http.post(
            "/api/config/models", json=model_body(base_url=f"http://mock/v1?key={SECRET}")
        )
        await http.post("/api/config/models", json=model_body())
        patched = await http.patch(
            "/api/config/models/glm", json={"base_url": f"http://{SECRET}@mock/v1"}
        )
        listed = await http.get("/api/config/models")
    for response in (created, patched):
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_base_url"
        assert SECRET not in response.text
    assert listed.json()["models"][0]["base_url"] == "http://mock"


async def test_a_malformed_base_url_is_a_400_not_a_500(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        response = await http.post("/api/config/models", json=model_body(base_url="http://[::1"))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_base_url"


async def test_app_settings_have_no_host_projects_path(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        current = (await http.get("/api/config/app")).json()
    assert "host_projects_path" not in current


async def test_an_old_host_projects_path_key_is_read_without_error_and_dropped_on_save(app_and_mock):
    http, _, tmp_path = app_and_mock
    app_file = tmp_path / "config" / "app.json"
    async with http:
        current = (await http.get("/api/config/app")).json()
        app_file.write_text(json.dumps({**current, "host_projects_path": "D:/old"}), encoding="utf-8")
        read = await http.get("/api/config/app")
        assert read.status_code == 200
        assert "host_projects_path" not in read.json()
        saved = await http.put("/api/config/app", json=read.json())
    assert saved.status_code == 200
    assert "host_projects_path" not in json.loads(app_file.read_text(encoding="utf-8"))


async def test_append_output_through_the_settings_route(app_and_mock):
    """R11: the Files panel's Promote is one PATCH with `append_output`."""
    http, _, _ = app_and_mock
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


# -- send_reasoning and reasoning_effort (CR-014) --------------------------------


async def test_a_new_model_sends_no_reasoning_and_no_effort_by_default(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post("/api/config/models", json=model_body())
    assert created.status_code == 200, created.text
    assert created.json()["send_reasoning"] is False
    assert created.json()["reasoning_effort"] is None


async def test_the_reasoning_fields_round_trip(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        created = await http.post(
            "/api/config/models", json=model_body(send_reasoning=True, reasoning_effort="high")
        )
        listed = await http.get("/api/config/models")
    assert created.json()["send_reasoning"] is True and created.json()["reasoning_effort"] == "high"
    assert listed.json()["models"][0]["reasoning_effort"] == "high"


@pytest.mark.parametrize("value", ["High", "hi gh", "high1", "", "x" * 17, "high\n", "a-b"])
async def test_a_bad_reasoning_effort_is_a_422_naming_the_field(app_and_mock, value):
    http, _, _ = app_and_mock
    async with http:
        refused_post = await http.post("/api/config/models", json=model_body(reasoning_effort=value))
        await http.post("/api/config/models", json=model_body())
        refused_patch = await http.patch("/api/config/models/glm", json={"reasoning_effort": value})
        listed = await http.get("/api/config/models")
    for refused in (refused_post, refused_patch):
        assert refused.status_code == 422
        assert any(detail["loc"][-1] == "reasoning_effort" for detail in refused.json()["detail"])
    assert listed.json()["models"][0]["reasoning_effort"] is None


async def test_a_patch_keeps_the_reasoning_fields_when_absent_and_null_clears_the_effort(app_and_mock):
    http, _, _ = app_and_mock
    async with http:
        await http.post(
            "/api/config/models", json=model_body(send_reasoning=True, reasoning_effort="max")
        )
        kept = await http.patch("/api/config/models/glm", json={"temperature": 0.5})
        assert kept.json()["send_reasoning"] is True and kept.json()["reasoning_effort"] == "max"
        off = await http.patch("/api/config/models/glm", json={"send_reasoning": False})
        assert off.json()["send_reasoning"] is False and off.json()["reasoning_effort"] == "max"
        cleared = await http.patch("/api/config/models/glm", json={"reasoning_effort": None})
    assert cleared.json()["reasoning_effort"] is None
    assert cleared.json()["send_reasoning"] is False


async def test_the_test_route_works_with_a_reasoning_reply(app_and_mock):
    http, mock, _ = app_and_mock
    mock.push(with_reasoning(ok_text("ok"), "The user wants one word."))
    async with http:
        await http.post("/api/config/models", json=model_body(reasoning_effort="low"))
        tested = await http.post("/api/config/models/glm/test")
    assert tested.status_code == 200, tested.text
    assert tested.json()["ok"] is True and tested.json()["sample"] == "ok"
    assert mock.requests[0]["body"]["reasoning_effort"] == "low"
