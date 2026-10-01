"""Phase 9 Task 2 (R1): the per-user config store — the settings, the panel
layouts and the app-wide Assistant memory of one user, in
config/users/<user>/. Config, not project state: no history entry."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tests.test_config_store import SECRET, entry
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.user_config import (
    LAYOUT_MAX_BYTES,
    Appearance,
    ProjectLayout,
    UserConfigStore,
    UserSettings,
)


@pytest.fixture
def config(tmp_path: Path) -> ConfigStore:
    (tmp_path / "config").mkdir()
    return ConfigStore(config_root=tmp_path / "config")


@pytest.fixture
def users(config: ConfigStore) -> UserConfigStore:
    return UserConfigStore(config)


def a_layout() -> ProjectLayout:
    return ProjectLayout(dockview={"grid": {"root": {"type": "branch"}}, "panels": {}}, palette="expanded")


def test_settings_have_defaults_before_any_file_exists(users, tmp_path):
    assert users.settings("local") == UserSettings()
    assert users.settings("local").appearance == Appearance(theme="auto", accent="blue", text_size="default")
    assert not (tmp_path / "config" / "users").exists()


def test_settings_round_trip_in_the_users_folder(users, tmp_path):
    saved = UserSettings(
        appearance=Appearance(theme="dark", accent="green", text_size="large"),
        assistant_model="glm",
        pins=["beta", "alpha"],
    )
    users.save_settings("local", saved)
    assert users.settings("local") == saved
    on_disk = json.loads((tmp_path / "config" / "users" / "local" / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["pins"] == ["beta", "alpha"] and on_disk["assistant_model"] == "glm"


@pytest.mark.parametrize(
    "raw", [b"{not json", b'{"appearance": {"theme": "neon"}}', b'{"pins": "demo"}', b"\xff"]
)
def test_a_corrupt_settings_file_is_a_named_error_and_is_not_repaired(users, tmp_path, raw):
    """RF4: a hand-edited settings.json that does not parse is named; it is
    never read as the defaults, because a save over it would lose the pins
    and the model the user chose."""
    folder = tmp_path / "config" / "users" / "local"
    folder.mkdir(parents=True)
    (folder / "settings.json").write_bytes(raw)
    with pytest.raises(PathError) as exc:
        users.settings("local")
    assert exc.value.code == "invalid_config"
    assert "config/users/local/settings.json" in exc.value.message
    assert (folder / "settings.json").read_bytes() == raw


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "con", "x:y"])
def test_a_user_id_that_is_not_one_safe_name_is_refused(users, bad):
    with pytest.raises(PathError) as exc:
        users.settings(bad)
    assert exc.value.code == "invalid_name"


@pytest.mark.skipif(os.name != "posix", reason="symlinks; the container run covers this")
def test_a_link_in_the_users_folder_does_not_take_a_read_out_of_it(users, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "settings.json").write_text('{"assistant_model": "x"}', encoding="utf-8")
    (tmp_path / "config" / "users").mkdir()
    os.symlink(outside, tmp_path / "config" / "users" / "evil")
    with pytest.raises(PathError) as exc:
        users.settings("evil")
    assert exc.value.code == "path_outside_project"


def test_a_layout_round_trips_per_user_and_project(users):
    assert users.layout("local", "demo") is None
    users.save_layout("local", "demo", a_layout())
    assert users.layout("local", "demo") == a_layout()
    assert users.layout("local", "other") is None
    assert users.layout("ana", "demo") is None
    users.delete_layout("local", "demo")
    assert users.layout("local", "demo") is None
    users.delete_layout("local", "demo")  # nothing to delete is not an error


@pytest.mark.parametrize(
    "text", ["{not json", '{"dockview": {}, "palette": "sideways"}', '{"palette": "collapsed"}']
)
def test_a_corrupt_layout_reads_as_no_layout_and_is_logged(users, tmp_path, text, caplog):
    """RF4: a bad layout is ignored; the shell then opens the default layout."""
    folder = tmp_path / "config" / "users" / "local" / "layouts"
    folder.mkdir(parents=True)
    (folder / "demo.json").write_text(text, encoding="utf-8")
    assert users.layout("local", "demo") is None
    assert "config/users/local/layouts/demo.json" in caplog.text


def test_an_oversized_layout_is_refused_on_save_and_ignored_on_read(users, tmp_path):
    big = ProjectLayout(dockview={"blob": "x" * LAYOUT_MAX_BYTES})
    with pytest.raises(PathError) as exc:
        users.save_layout("local", "demo", big)
    assert exc.value.code == "layout_too_large"
    assert not (tmp_path / "config" / "users" / "local" / "layouts" / "demo.json").exists()
    folder = tmp_path / "config" / "users" / "local" / "layouts"
    folder.mkdir(parents=True)
    (folder / "demo.json").write_text(big.model_dump_json(), encoding="utf-8")
    assert users.layout("local", "demo") is None


@pytest.mark.parametrize("bad", ["..", "a/b", "x:y"])
def test_a_layout_for_a_project_id_that_is_not_one_safe_name_is_refused(users, bad):
    with pytest.raises(PathError):
        users.save_layout("local", bad, a_layout())


def test_memory_lives_in_the_users_folder_and_round_trips(users, tmp_path):
    assert users.read_memory("local") == ""
    users.append_memory("local", "The user wants CSV outputs with a header row.")
    text = users.read_memory("local")
    assert text.startswith("# Assistant memory (app-wide)")
    assert "- 20" in text and "CSV outputs" in text
    assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()
    assert not (tmp_path / "config" / "assistant-memory.md").exists()
    assert users.read_memory("ana") == ""
    removed = users.remove_memory("local", "csv outputs")
    assert removed is not None and removed.endswith(": The user wants CSV outputs with a header row.")
    assert "CSV outputs" not in users.read_memory("local")
    assert users.remove_memory("local", "never there") is None
    users.write_memory("local", "# Assistant memory (app-wide)\n\n- 2026-10-01: hand-written")
    assert users.read_memory("local").endswith("hand-written\n")


def test_a_memory_write_that_holds_a_configured_key_is_refused(users, config):
    config.save_model(entry())
    with pytest.raises(PathError) as exc:
        users.append_memory("local", f"remember {SECRET}")
    assert exc.value.code == "invalid_name" and SECRET not in exc.value.message
    with pytest.raises(PathError):
        users.write_memory("local", f"- 2026-10-01: the key is {SECRET}\n")
    assert users.read_memory("local") == ""


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_user_config_files_are_owner_only(users, tmp_path):
    users.save_settings("local", UserSettings())
    users.save_layout("local", "demo", a_layout())
    users.write_memory("local", "# m")
    folder = tmp_path / "config" / "users" / "local"
    for path in (folder / "settings.json", folder / "layouts" / "demo.json", folder / "assistant-memory.md"):
        assert path.stat().st_mode & 0o777 == 0o600, path


def test_users_and_the_users_of_a_model(users, tmp_path):
    users.save_settings("local", UserSettings(assistant_model="glm"))
    users.save_settings("ana", UserSettings(assistant_model="backup"))
    (tmp_path / "config" / "users" / "x:y").mkdir()
    (tmp_path / "config" / "users" / "stray.txt").write_text("x", encoding="utf-8")
    assert users.users() == ["ana", "local"]
    assert users.users_of_model("glm") == ["local"]
    assert users.users_of_model("ghost") == []


def test_a_user_whose_settings_do_not_parse_is_skipped_by_the_model_check(users, tmp_path):
    users.save_settings("local", UserSettings(assistant_model="glm"))
    broken = tmp_path / "config" / "users" / "broken"
    broken.mkdir()
    (broken / "settings.json").write_text("{", encoding="utf-8")
    assert users.users_of_model("glm") == ["local"]


def test_renaming_a_project_moves_its_pin_and_its_layout(users):
    users.save_settings("local", UserSettings(pins=["a", "old", "b"]))
    users.save_layout("local", "old", a_layout())
    users.save_settings("ana", UserSettings(pins=["new", "old"]))
    users.rename_project("old", "new")
    assert users.settings("local").pins == ["a", "new", "b"]
    assert users.settings("ana").pins == ["new"]
    assert users.layout("local", "new") == a_layout()
    assert users.layout("local", "old") is None


def test_forgetting_a_project_unpins_it_and_deletes_its_layout(users):
    users.save_settings("local", UserSettings(pins=["a", "gone"]))
    users.save_layout("local", "gone", a_layout())
    users.forget_project("gone")
    assert users.settings("local").pins == ["a"]
    assert users.layout("local", "gone") is None
