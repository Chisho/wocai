"""The settings of the app on Windows (copilot-local design §6): the default
folders are under the repo, and each `WOCAI_*` variable changes one."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import wocai
from wocai.settings import load_settings

REPO = Path(wocai.__file__).parents[2]


@pytest.fixture
def clean_env(monkeypatch):
    """No `WOCAI_*` variable, as on a tester's machine."""
    for name in list(os.environ):
        if name.startswith("WOCAI_"):
            monkeypatch.delenv(name)
    return monkeypatch


def test_defaults_are_under_the_repo(clean_env):
    settings = load_settings()
    assert settings.projects_root == REPO / "projects"
    assert settings.config_root == REPO / "config-copilot"
    assert settings.exports_root == REPO / ".tmp" / "exports"
    dist = REPO / "frontend" / "dist"
    assert settings.static_root == (dist if dist.is_dir() else None)
    assert settings.venv_scripts == REPO / ".venv" / "Scripts"
    assert settings.copilot_command is None
    assert settings.port == 8700
    assert settings.base_url == "http://127.0.0.1:8700"


def test_the_port_has_its_variable_and_gives_the_base_url(clean_env):
    clean_env.setenv("WOCAI_PORT", "8711")
    settings = load_settings()
    assert settings.port == 8711
    assert settings.base_url == "http://127.0.0.1:8711"


@pytest.mark.parametrize("value", ["eighty", "0", "65536", "-1", "87.5"])
def test_a_port_that_is_not_a_port_stops_the_start(clean_env, value):
    clean_env.setenv("WOCAI_PORT", value)
    with pytest.raises(ValueError, match="WOCAI_PORT"):
        load_settings()


def test_each_folder_has_its_variable(clean_env, tmp_path):
    clean_env.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "p"))
    clean_env.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "c"))
    clean_env.setenv("WOCAI_EXPORTS_ROOT", str(tmp_path / "e"))
    clean_env.setenv("WOCAI_STATIC_ROOT", str(tmp_path / "s"))
    clean_env.setenv("WOCAI_VENV_SCRIPTS", str(tmp_path / "v"))
    settings = load_settings()
    assert settings.projects_root == tmp_path / "p"
    assert settings.config_root == tmp_path / "c"
    assert settings.exports_root == tmp_path / "e"
    assert settings.static_root == tmp_path / "s"
    assert settings.venv_scripts == tmp_path / "v"


def test_an_empty_static_root_serves_no_interface(clean_env):
    clean_env.setenv("WOCAI_STATIC_ROOT", "")
    assert load_settings().static_root is None


def test_the_copilot_command_is_a_json_array(clean_env):
    clean_env.setenv("WOCAI_COPILOT_COMMAND", '["C:\\\\Program Files\\\\py.exe", "fake copilot.py"]')
    assert load_settings().copilot_command == ("C:\\Program Files\\py.exe", "fake copilot.py")


@pytest.mark.parametrize("value", ["copilot", "[1, 2]", '{"a": "b"}', "[]", '"copilot"', "[\"a\""])
def test_a_copilot_command_that_is_not_a_list_of_strings_stops_the_start(clean_env, value):
    clean_env.setenv("WOCAI_COPILOT_COMMAND", value)
    with pytest.raises(ValueError, match="WOCAI_COPILOT_COMMAND"):
        load_settings()


def test_the_module_entry_point_exists():
    from wocai.__main__ import main

    assert callable(main)
