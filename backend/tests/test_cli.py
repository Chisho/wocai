"""The `wocai` command, run as a real subprocess against a real server
(copilot-local design §7)."""

import codecs
import json
import os
import subprocess
from pathlib import Path

import pytest

from tests.copilot_helpers import WOCAI_EXE, EchoToolset, live_app
from wocai.copilot.tokens import Grant
from wocai.main import create_app
from wocai.store.author import Author


class World:
    def __init__(self, url: str, token: str, tokens, toolset: EchoToolset) -> None:
        self.url = url
        self.token = token
        self.tokens = tokens
        self.toolset = toolset

    def run(self, *args: str, env: dict | None = None, token: str | None = None):
        environment = {
            **os.environ,
            "WOCAI_URL": self.url,
            "WOCAI_TOKEN": self.token if token is None else token,
            **(env or {}),
        }
        return subprocess.run(
            [str(WOCAI_EXE), *args],
            env=environment,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )


@pytest.fixture
def world(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    app = create_app()
    toolset = EchoToolset()
    grant = Grant(
        project="demo", author=Author(kind="assistant", id="t1"), kind="turn", toolset=toolset
    )
    token = app.state.tokens.issue(grant)
    with live_app(app) as url:
        yield World(url, token, app.state.tokens, toolset)


def test_tools_lists_the_tools(world):
    done = world.run("tools")
    assert done.returncode == 0, done.stderr
    assert "echo" in done.stdout
    assert "Give the text back." in done.stdout


def test_help_names_the_options_of_a_tool(world):
    done = world.run("help", "echo")
    assert done.returncode == 0, done.stderr
    assert "Give the text back." in done.stdout
    assert "--text" in done.stdout


def test_help_for_an_unknown_tool_is_a_usage_error(world):
    done = world.run("help", "nothing")
    assert done.returncode == 2
    assert "nothing" in done.stderr


def test_a_call_prints_the_content_in_utf8(world):
    done = world.run("echo", "--text", "a b ş")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "a b ş"


def test_a_missing_required_option_is_a_usage_error(world):
    done = world.run("echo")
    assert done.returncode == 2
    assert "--text" in done.stderr
    assert world.toolset.calls == []


def test_an_unknown_command_is_a_usage_error(world):
    done = world.run("no-such-tool")
    assert done.returncode == 2
    assert "no-such-tool" in done.stderr


def test_a_tool_that_says_no_gives_exit_1(world):
    done = world.run("refuse")
    assert done.returncode == 1
    assert done.stdout.strip() == "No."


def test_a_dead_token_gives_exit_3_and_the_message_of_the_app(world):
    world.tokens.revoke(world.token)
    done = world.run("echo", "--text", "late")
    assert done.returncode == 3
    assert "belongs to a stage or turn that has ended" in done.stderr
    assert world.toolset.calls == []


def test_an_app_that_is_not_there_gives_exit_3(world):
    done = world.run("tools", env={"WOCAI_URL": "http://127.0.0.1:9"})
    assert done.returncode == 3
    assert "127.0.0.1:9" in done.stderr


def test_a_missing_environment_gives_exit_3(world):
    done = world.run("tools", env={"WOCAI_URL": ""})
    assert done.returncode == 3
    assert "WOCAI_URL" in done.stderr


def test_the_proxy_of_the_environment_is_never_used(world):
    done = world.run("echo", "--text", "hi", env={"HTTP_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "hi"


def test_options_are_typed_from_the_schema(world):
    done = world.run(
        "shape", "--count", "3", "--ratio", "0.5", "--flag", "true",
        "--names", "a", "--names", "b ş", "--data", '{"k": [1, 2]}',
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {
        "count": 3, "ratio": 0.5, "flag": True, "names": ["a", "b ş"], "data": {"k": [1, 2]},
    }


def test_a_value_that_may_be_null_takes_its_plain_type(world):
    """update-node's 'model' is a string or null: `--model gpt-5` is a
    string, with no JSON quotes, which PowerShell 5.1 would remove. A null
    comes from --args-file."""
    done = world.run("shape", "--label", "claude-sonnet-4.5", "--minutes", "5")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"label": "claude-sonnet-4.5", "minutes": 5}


def test_a_null_comes_from_args_file(world, tmp_path):
    arguments = tmp_path / "null.json"
    arguments.write_text('{"label": null}', encoding="utf-8")
    done = world.run("shape", "--args-file", str(arguments))
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"label": None}


def test_an_option_with_an_underscore_in_its_name_uses_a_dash(world):
    done = world.run("shape", "--note-text", "x")
    assert json.loads(done.stdout) == {"note_text": "x"}


def test_a_bad_number_is_a_usage_error(world):
    done = world.run("shape", "--count", "three")
    assert done.returncode == 2
    assert world.toolset.calls == []


def test_bad_json_for_an_object_is_a_usage_error(world):
    done = world.run("shape", "--data", "{not json")
    assert done.returncode == 2
    assert "--data" in done.stderr


def test_a_value_that_starts_with_at_is_read_from_a_utf8_file(world, tmp_path):
    text = tmp_path / "long ştiinţă.txt"
    text.write_text("line one\nline two ş", encoding="utf-8")
    data = tmp_path / "data.json"
    data.write_text('{"from": "file ş"}', encoding="utf-8")
    done = world.run("shape", "--note-text", f"@{text}", "--data", f"@{data}")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"note_text": "line one\nline two ş", "data": {"from": "file ş"}}


def test_a_file_that_is_not_there_is_a_usage_error(world, tmp_path):
    done = world.run("echo", "--text", f"@{tmp_path / 'missing.txt'}")
    assert done.returncode == 2
    assert "missing.txt" in done.stderr


def test_args_file_gives_all_the_arguments(world, tmp_path):
    arguments = tmp_path / "args.json"
    arguments.write_text(json.dumps({"text": "from file ş"}), encoding="utf-8")
    done = world.run("echo", "--args-file", str(arguments))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "from file ş"


def test_an_option_on_the_command_line_wins_over_args_file(world, tmp_path):
    arguments = tmp_path / "args.json"
    arguments.write_text(json.dumps({"text": "file"}), encoding="utf-8")
    done = world.run("echo", "--args-file", str(arguments), "--text", "line")
    assert done.stdout.strip() == "line"


def test_wocai_help_needs_no_app(world):
    done = world.run("--help", env={"WOCAI_URL": "", "WOCAI_TOKEN": ""})
    assert done.returncode == 0
    assert "wocai tools" in done.stdout


def test_a_file_with_a_byte_order_mark_is_read_without_it(world, tmp_path):
    # PowerShell 5.1 writes a BOM with -Encoding UTF8.
    text = tmp_path / "report.md"
    text.write_bytes(codecs.BOM_UTF8 + "report ş".encode("utf-8"))
    data = tmp_path / "data.json"
    data.write_bytes(codecs.BOM_UTF8 + '{"k": "ş"}'.encode("utf-8"))
    done = world.run("shape", "--note-text", f"@{text}", "--data", f"@{data}")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"note_text": "report ş", "data": {"k": "ş"}}


def test_args_file_with_a_byte_order_mark_is_read(world, tmp_path):
    arguments = tmp_path / "args.json"
    arguments.write_bytes(codecs.BOM_UTF8 + json.dumps({"text": "bom ş"}).encode("utf-8"))
    done = world.run("echo", "--args-file", str(arguments))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "bom ş"


def test_a_trailing_slash_in_the_address_is_fine(world):
    done = world.run("echo", "--text", "hi", env={"WOCAI_URL": world.url + "/"})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "hi"


def test_a_command_may_be_written_with_underscores(world):
    done = world.run("say_twice", "--text", "ab")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "abab"
    helped = world.run("help", "say_twice")
    assert helped.returncode == 0, helped.stderr
    assert "Give the text two times." in helped.stdout


def test_the_help_names_the_address_and_says_json_comes_from_a_file(world):
    done = world.run("--help", env={"WOCAI_URL": "", "WOCAI_TOKEN": ""})
    assert "without /api" in done.stdout
    assert "--position @pos.json" in done.stdout
    helped = world.run("help", "shape")
    assert "--position @pos.json" in helped.stdout
