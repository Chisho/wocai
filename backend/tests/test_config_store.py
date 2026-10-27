import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from wocai.store.config import AppSettings, ConfigStore, Defaults
from wocai.store.paths import PathError


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    root = tmp_path / "config"
    root.mkdir()
    return ConfigStore(config_root=root)


def test_app_settings_have_working_defaults_before_any_file_exists(config):
    defaults = config.app_settings().defaults
    assert defaults.copilot_path is None  # `copilot` on PATH
    assert defaults.agent_model is None and defaults.assistant_model is None  # Copilot's own default
    assert defaults.stage_time_limit_minutes == 20
    assert defaults.turn_time_limit_minutes == 15
    assert defaults.script_timeout_s > 0


def test_app_settings_round_trip(config):
    config.save_app_settings(
        AppSettings(
            defaults=Defaults(
                copilot_path="C:/Tools/copilot.cmd",
                agent_model="gpt-5",
                assistant_model="claude-sonnet-4.5",
                stage_time_limit_minutes=7,
                turn_time_limit_minutes=9,
            )
        )
    )
    defaults = config.app_settings().defaults
    assert defaults.copilot_path == "C:/Tools/copilot.cmd"
    assert (defaults.agent_model, defaults.assistant_model) == ("gpt-5", "claude-sonnet-4.5")
    assert (defaults.stage_time_limit_minutes, defaults.turn_time_limit_minutes) == (7, 9)


@pytest.mark.parametrize("field", ["masking", "compaction", "stage_token_budget", "script_memory_cap_mb"])
def test_a_field_the_app_does_not_have_is_refused(field):
    with pytest.raises(ValidationError) as exc:
        Defaults.model_validate({field: 1})
    assert exc.value.errors()[0]["type"] == "extra_forbidden"


@pytest.mark.parametrize(
    "content, field",
    [
        ({"assistant_model": "zai"}, "assistant_model"),
        ({"defaults": {"masking": {"enabled": True}}}, "defaults.masking"),
        ({"defaults": {"max_iterations": 40}}, "defaults.max_iterations"),
    ],
)
def test_an_old_app_json_is_refused_with_the_file_and_the_field_named(config, tmp_path, content, field):
    (tmp_path / "config" / "app.json").write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(PathError) as exc:
        config.app_settings()
    assert exc.value.code == "invalid_config"
    assert "app.json" in exc.value.message and field in exc.value.message
    assert (exc.value.detail or "").startswith(field)


def test_an_app_json_with_a_bad_value_names_the_file_and_the_field(config, tmp_path):
    (tmp_path / "config" / "app.json").write_text(
        json.dumps({"defaults": {"stage_time_limit_minutes": 0}}), encoding="utf-8"
    )
    with pytest.raises(PathError) as exc:
        config.app_settings()
    assert exc.value.code == "invalid_config"
    assert "app.json" in exc.value.message
    assert (exc.value.detail or "").startswith("defaults.stage_time_limit_minutes")


def test_config_files_land_in_config_root_only(config, tmp_path):
    config.save_app_settings(AppSettings())
    written = sorted(p.name for p in (tmp_path / "config").iterdir())
    assert written == ["app.json"]
