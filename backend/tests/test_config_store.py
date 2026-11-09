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


# -- the sandbox mode (SPEC §5, sandbox design §8) ---------------------------


def _write_app_json(tmp_path: Path, content: dict) -> Path:
    path = tmp_path / "config" / "app.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def test_sandbox_mode_is_on_with_no_file_and_with_no_key(config, tmp_path):
    assert config.sandbox_mode() is True
    _write_app_json(tmp_path, {"defaults": {"stage_time_limit_minutes": 5}})
    assert config.sandbox_mode() is True


@pytest.mark.parametrize("value, mode", [(True, True), (False, False)])
def test_the_sandbox_key_sets_the_mode(config, tmp_path, value, mode):
    _write_app_json(tmp_path, {"defaults": {"sandbox": value}})
    assert config.sandbox_mode() is mode


@pytest.mark.parametrize("value", ["false", "off", 0, 1])
def test_a_sandbox_key_that_is_not_a_boolean_is_invalid_config(config, tmp_path, value):
    """StrictBool: "false" or 0 is not read as off."""
    _write_app_json(tmp_path, {"defaults": {"sandbox": value}})
    with pytest.raises(PathError) as exc:
        config.app_settings()
    assert exc.value.code == "invalid_config"
    assert (exc.value.detail or "").startswith("defaults.sandbox")


@pytest.mark.parametrize("held", [None, True, False])
def test_a_save_keeps_the_sandbox_key_as_the_file_holds_it(config, tmp_path, held):
    """No save adds, changes or removes the key (sandbox design §8)."""
    path = tmp_path / "config" / "app.json"
    if held is not None:
        _write_app_json(tmp_path, {"defaults": {"sandbox": held}})
    config.save_app_settings(AppSettings(defaults=Defaults(stage_time_limit_minutes=9)))
    saved = json.loads(path.read_text(encoding="utf-8"))["defaults"]
    assert saved["stage_time_limit_minutes"] == 9
    if held is None:
        assert "sandbox" not in saved
    else:
        assert saved["sandbox"] is held
    assert config.app_settings().defaults.sandbox is held


def test_a_save_over_an_invalid_file_is_refused(config, tmp_path):
    """The key that an invalid file holds is not known: a save would lose
    it. The file must be corrected first."""
    _write_app_json(tmp_path, {"defaults": {"sandbox": "off"}})
    with pytest.raises(PathError) as exc:
        config.save_app_settings(AppSettings())
    assert exc.value.code == "invalid_config"


def test_the_sandbox_key_is_never_dumped(config, tmp_path):
    _write_app_json(tmp_path, {"defaults": {"sandbox": False}})
    assert "sandbox" not in config.app_settings().model_dump()["defaults"]
