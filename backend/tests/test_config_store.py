import json
import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from wocai.store.config import AppSettings, Compaction, ConfigStore, Defaults, Masking, ModelEntry
from wocai.store.paths import PathError

SECRET = "sk-super-secret-value-1234"


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    root = tmp_path / "config"
    root.mkdir()
    return ConfigStore(config_root=root)


def entry(**overrides) -> ModelEntry:
    fields = {
        "label": "glm",
        "base_url": "https://api.example.com/v1",
        "model": "glm-test",
        "api_key": SECRET,
    }
    fields.update(overrides)
    return ModelEntry(**fields)


def test_a_saved_model_comes_back(config):
    config.save_model(entry())
    assert [m.label for m in config.list_models()] == ["glm"]
    assert config.entry("glm").model == "glm-test"


def test_the_view_carries_no_part_of_the_key(config):
    config.save_model(entry())
    view = config.view("glm")
    serialized = view.model_dump_json()
    assert SECRET not in serialized
    # Not even a fragment: a last-4 hint is a leak this app does not need.
    for size in (4, 6, 8):
        assert SECRET[-size:] not in serialized
    assert view.key_set is True
    assert view.key_file is None


def test_an_api_key_under_16_characters_is_refused(config):
    """F3: a short key (the test fixtures used to pass api_key="k") turns
    redaction into "replace every occurrence of that character"."""
    with pytest.raises(PathError) as exc:
        config.save_model(entry(api_key="x" * 15))
    assert exc.value.code == "invalid_name"
    assert "16 characters" in exc.value.message
    assert config.list_models() == []


def test_a_16_character_api_key_is_accepted(config):
    config.save_model(entry(api_key="x" * 16))
    assert config.entry("glm").api_key == "x" * 16


def test_a_model_needs_exactly_one_key_source(config):
    with pytest.raises(PathError) as exc:
        config.save_model(entry(api_key=None))
    assert exc.value.code == "invalid_name"
    with pytest.raises(PathError):
        config.save_model(entry(api_key_file="zai.key"))  # both set


def test_a_key_file_is_read_from_config_and_stripped(config, tmp_path):
    (tmp_path / "config" / "zai.key").write_text(SECRET + "\n", encoding="utf-8")
    config.save_model(entry(api_key=None, api_key_file="zai.key"))
    assert config.resolve_key(config.entry("glm")) == SECRET
    view = config.view("glm")
    assert view.key_file == "zai.key" and SECRET not in view.model_dump_json()


@pytest.mark.parametrize("bad", ["../outside.key", "sub/dir.key", "/etc/passwd", ".."])
def test_a_key_file_outside_config_is_refused(config, bad):
    with pytest.raises(PathError):
        config.save_model(entry(api_key=None, api_key_file=bad))


def test_a_missing_key_file_names_itself_without_guessing(config):
    config.save_model(entry(api_key=None, api_key_file="absent.key"))
    with pytest.raises(PathError) as exc:
        config.resolve_key(config.entry("glm"))
    assert exc.value.code == "not_found"
    assert "absent.key" in exc.value.message


def test_an_empty_key_file_is_an_error_not_an_empty_key(config, tmp_path):
    (tmp_path / "config" / "blank.key").write_text("   \n", encoding="utf-8")
    config.save_model(entry(api_key=None, api_key_file="blank.key"))
    with pytest.raises(PathError):
        config.resolve_key(config.entry("glm"))


@pytest.mark.parametrize("bad", ["ftp://x/y", "not-a-url", "file:///etc", "https://"])
def test_a_base_url_must_be_http(config, bad):
    with pytest.raises(PathError) as exc:
        config.save_model(entry(base_url=bad))
    assert exc.value.code == "invalid_base_url"


@pytest.mark.parametrize(
    ("bad", "names"),
    [
        ("https://api.example.com/v1?key=sk-secret", "query string"),
        ("https://api.example.com/v1?", "query string"),
        ("https://api.example.com/v1#sk-secret", "fragment"),
        ("https://user:sk-secret@api.example.com/v1", "user name or password"),
        ("https://sk-secret@api.example.com/v1", "user name or password"),
    ],
)
def test_a_base_url_may_not_carry_a_query_fragment_or_user_info(config, bad, names):
    # BUG-025: the URL is displayed verbatim, so a key hidden in it would be too.
    with pytest.raises(PathError) as exc:
        config.save_model(entry(base_url=bad))
    assert exc.value.code == "invalid_base_url"
    assert names in exc.value.message and "sk-secret" not in exc.value.message
    assert config.list_models() == []


@pytest.mark.parametrize(
    "bad", ["http://[::1", "http://[sk-secret/v1", "http://host:sk-secret/v1", "http://host:99999/v1"]
)
def test_a_malformed_base_url_is_a_clear_refusal_not_a_crash(config, bad):
    """urlsplit and its hostname/port raise ValueError on a malformed netloc
    (security L-1): refused as invalid_base_url, the URL not echoed."""
    with pytest.raises(PathError) as exc:
        config.save_model(entry(base_url=bad))
    assert exc.value.code == "invalid_base_url"
    assert "sk-secret" not in exc.value.message and "[" not in exc.value.message


def test_a_base_url_with_a_port_and_path_is_accepted(config):
    config.save_model(entry(base_url="http://localhost:11434/api/coding/paas/v4"))
    assert config.view("glm").base_url == "http://localhost:11434/api/coding/paas/v4"


def test_saving_the_same_label_replaces_rather_than_duplicates(config):
    config.save_model(entry())
    config.save_model(entry(model="glm-newer"))
    assert len(config.list_models()) == 1
    assert config.entry("glm").model == "glm-newer"


def test_an_unknown_label_is_not_found(config):
    with pytest.raises(PathError) as exc:
        config.entry("nope")
    assert exc.value.code == "not_found"


def test_deleting_a_model_removes_it(config):
    config.save_model(entry())
    config.delete_model("glm")
    assert config.list_models() == []


def test_app_settings_have_working_defaults_before_any_file_exists(config):
    settings = config.app_settings()
    assert settings.defaults.agent_model is None  # Copilot's own default
    assert settings.defaults.stage_time_limit_minutes == 20
    assert settings.defaults.script_timeout_s > 0


def test_app_settings_round_trip(config):
    config.save_app_settings(
        AppSettings(defaults=Defaults(agent_model="gpt-5", stage_time_limit_minutes=7))
    )
    defaults = config.app_settings().defaults
    assert (defaults.agent_model, defaults.stage_time_limit_minutes) == ("gpt-5", 7)


def test_masking_defaults_before_any_file_exists(config):
    """R12: the masking rails have working values with no app.json at all."""
    masking = config.app_settings().defaults.masking
    assert masking == Masking(enabled=True, trigger_ratio=0.6, keep_recent=5, min_clear_tokens=20000)


def test_an_app_json_without_masking_loads_the_defaults(config, tmp_path):
    """A pydantic default, not a legacy path (R12): an app.json written before
    masking existed still reads, with the default rail values."""
    app_file = tmp_path / "config" / "app.json"
    app_file.write_text(
        json.dumps({"version": 1, "defaults": {"script_timeout_s": 200}}),
        encoding="utf-8",
    )
    settings = config.app_settings()
    assert settings.defaults.script_timeout_s == 200
    assert settings.defaults.masking == Masking()


@pytest.mark.parametrize(
    "overrides",
    [
        {"trigger_ratio": 0},
        {"trigger_ratio": 0.96},
        {"keep_recent": 0},
        {"min_clear_tokens": -1},
    ],
)
def test_a_masking_field_out_of_range_is_refused(overrides):
    with pytest.raises(ValidationError):
        Masking(**overrides)


def test_masking_range_edges_that_are_valid_are_accepted():
    assert Masking(trigger_ratio=0.95).trigger_ratio == 0.95
    assert Masking(min_clear_tokens=0).min_clear_tokens == 0


def test_an_app_json_with_no_compaction_loads_the_defaults(config, tmp_path):
    """A pydantic default (Pass 7): an app.json with no `compaction` key reads
    with the default values, also when its masking trigger is above them."""
    app_file = tmp_path / "config" / "app.json"
    app_file.write_text(
        json.dumps({"version": 1, "defaults": {"masking": {"trigger_ratio": 0.85}}}),
        encoding="utf-8",
    )
    defaults = config.app_settings().defaults
    assert defaults.masking.trigger_ratio == 0.85
    assert defaults.compaction == Compaction(
        enabled=True, trigger_ratio=0.8, keep_recent=4, max_per_attempt=3
    )


def test_compaction_defaults_before_any_file_exists(config):
    assert config.app_settings().defaults.compaction == Compaction()


@pytest.mark.parametrize(
    "overrides",
    [
        {"trigger_ratio": 0},
        {"trigger_ratio": 0.96},
        {"keep_recent": 0},
        {"max_per_attempt": 0},
        {"max_per_attempt": 21},
    ],
)
def test_a_compaction_field_out_of_range_is_refused(overrides):
    with pytest.raises(ValidationError):
        Compaction(**overrides)


def test_compaction_range_edges_that_are_valid_are_accepted():
    assert Compaction(trigger_ratio=0.95).trigger_ratio == 0.95
    assert Compaction(keep_recent=1).keep_recent == 1
    assert Compaction(max_per_attempt=1).max_per_attempt == 1
    assert Compaction(max_per_attempt=20).max_per_attempt == 20


def test_a_model_entry_carries_context_window(config):
    config.save_model(entry(context_window=200_000))
    assert config.entry("glm").context_window == 200_000
    assert config.view("glm").context_window == 200_000


def test_context_window_defaults_to_none(config):
    config.save_model(entry())
    assert config.entry("glm").context_window is None
    assert config.view("glm").context_window is None


def test_a_context_window_below_1024_is_refused():
    with pytest.raises(ValidationError):
        entry(context_window=1023)


def test_config_files_land_in_config_root_only(config, tmp_path):
    config.save_model(entry())
    config.save_app_settings(AppSettings())
    written = sorted(p.name for p in (tmp_path / "config").iterdir())
    assert written == ["app.json", "models.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_config_files_are_owner_only(config, tmp_path):
    """Security M-7: models.json may hold an inline key, so the umask must
    not leave it world-readable on a Linux host."""
    config.save_model(entry())
    config.save_app_settings(AppSettings())
    for name in ("models.json", "app.json"):
        assert (tmp_path / "config" / name).stat().st_mode & 0o777 == 0o600, name


def test_contains_secret_answers_with_a_bool_only(config):
    config.save_model(entry())
    assert config.contains_secret(f"the key is {SECRET} ok") is True
    assert config.contains_secret("nothing here") is False


@pytest.mark.parametrize("source", ["file", "hand-edited"])
def test_a_short_key_from_any_source_is_refused_when_it_is_resolved(config, tmp_path, source):
    """Phase 8B final review: the length floor holds for every source, so no
    short key is ever used or fed to the redactor."""
    if source == "file":
        (tmp_path / "config" / "short.key").write_text("short-key\n", encoding="utf-8")
        config.save_model(entry(api_key=None, api_key_file="short.key"))
    else:
        config.save_model(entry())
        models = tmp_path / "config" / "models.json"
        models.write_text(models.read_text(encoding="utf-8").replace(SECRET, "short-key"), encoding="utf-8")
    with pytest.raises(PathError) as exc:
        config.resolve_key(config.entry("glm"))
    assert exc.value.code == "invalid_name"
    assert "16 characters" in exc.value.message and "short-key" not in exc.value.message
