"""The `wocai` command, run as a real subprocess against a real exchange
(copilot-local design §7, sandbox design §5.1). The exchange runs on an
event loop of its own thread: `subprocess.run` blocks the test's thread."""

import codecs
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.copilot_helpers import WOCAI_EXE, EchoToolset, ThreadExchange, exchange_thread, turn_grant
from tests.junctions import held_exclusively
from wocai import cli
from wocai.copilot import runner
from wocai.store import attempts as attempt_files
from wocai.store.attempts import AttemptStore


class World:
    def __init__(self, live: ThreadExchange, toolset: EchoToolset) -> None:
        self.live = live
        self.calls = live.folder.calls
        self.toolset = toolset

    def run(self, *args: str, env: dict | None = None):
        environment = {**os.environ, "WOCAI_CALLS": str(self.calls), **(env or {})}
        return subprocess.run(
            [str(WOCAI_EXE), *args],
            env=environment,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )


@pytest.fixture
def world(tmp_path: Path):
    toolset = EchoToolset()
    with exchange_thread(AttemptStore(tmp_path / "config"), turn_grant(toolset)) as live:
        yield World(live, toolset)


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


def test_an_ended_attempt_gives_exit_3_and_records_nothing(world):
    world.live.end()
    for args in (("echo", "--text", "late"), ("tools",)):
        done = world.run(*args)
        assert done.returncode == 3
        assert "has ended" in done.stderr
    assert world.toolset.calls == []


def test_a_calls_folder_that_is_not_there_gives_exit_3(world, tmp_path):
    done = world.run("tools", env={"WOCAI_CALLS": str(tmp_path / "no-such-folder")})
    assert done.returncode == 3
    assert "has ended" in done.stderr


def test_a_missing_environment_gives_exit_3(world):
    done = world.run("tools", env={"WOCAI_CALLS": ""})
    assert done.returncode == 3
    assert "WOCAI_CALLS" in done.stderr


def test_a_call_leaves_no_request_and_no_answer_in_the_calls_folder(world):
    """The round trip: the request is moved into taken, and the command
    removes the answer that it read."""
    done = world.run("echo", "--text", "hi")
    assert done.returncode == 0, done.stderr
    assert sorted(path.name for path in world.calls.iterdir()) == ["tools.json"]
    taken = [path.name for path in world.live.folder.taken.iterdir()]
    assert len(taken) == 1 and taken[0].endswith(".request.json")


def test_the_names_of_the_exchange_are_equal_in_the_command_and_the_app():
    """cli.py must not import the store or the runner: the names are written
    two times, and this test keeps them equal."""
    assert cli.TOOLS_FILE == attempt_files.TOOLS_FILE
    assert cli.REQUEST_SUFFIX == attempt_files.REQUEST_SUFFIX
    assert cli.RESPONSE_SUFFIX == attempt_files.RESPONSE_SUFFIX
    assert cli.CALLS_VARIABLE == runner.CALLS_VARIABLE
    assert attempt_files.CALL_ID.fullmatch("0" * (2 * cli.CALL_ID_BYTES))
    assert not attempt_files.CALL_ID.fullmatch("0" * (2 * cli.CALL_ID_BYTES + 1))
    assert not cli.TEMP_SUFFIX.endswith(attempt_files.REQUEST_SUFFIX)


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
    done = world.run("--help", env={"WOCAI_CALLS": ""})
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


def test_a_command_may_be_written_with_underscores(world):
    done = world.run("say_twice", "--text", "ab")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "abab"
    helped = world.run("help", "say_twice")
    assert helped.returncode == 0, helped.stderr
    assert "Give the text two times." in helped.stdout


def test_the_help_names_the_calls_folder_and_says_json_comes_from_a_file(world):
    done = world.run("--help", env={"WOCAI_CALLS": ""})
    assert "WOCAI_CALLS" in done.stdout
    assert "--position @pos.json" in done.stdout
    helped = world.run("help", "shape")
    assert "--position @pos.json" in helped.stdout


def test_a_tools_file_of_a_wrong_shape_is_exit_3(world):
    """S4: an entry with no name, no description, or parameters that are not
    an object is read as a broken session, not as a traceback."""
    tools = world.calls / "tools.json"
    for entries in ([{"name": 1}], [{"name": "echo", "description": "d"}], ["echo"], {"name": "echo"}):
        with open(tools, "w", encoding="utf-8") as handle:  # the app keeps it open, and shares the write
            json.dump(entries, handle)
        done = world.run("tools")
        assert done.returncode == 3, done.stderr
        assert "cannot be read" in done.stderr and "Traceback" not in done.stderr


@pytest.mark.parametrize(
    "answer", [{"outcome": "maybe", "content": "x"}, {"outcome": "done", "content": 5}, [1], {"content": "x"}]
)
def test_an_answer_of_an_unknown_shape_is_exit_3(tmp_path, monkeypatch, answer):
    """L4: never exit 1 or a traceback for an answer that the command cannot
    read."""
    calls = tmp_path / "calls"
    calls.mkdir()
    spec = {"name": "echo", "description": "Give the text back.", "parameters": {"type": "object"}}
    (calls / "tools.json").write_text(json.dumps([spec]), encoding="utf-8")
    (calls / f"{'f' * 32}.response.json").write_text(json.dumps(answer), encoding="utf-8")
    monkeypatch.setenv("WOCAI_CALLS", str(calls))
    monkeypatch.setattr(cli, "secrets", SimpleNamespace(token_hex=lambda size: "f" * 32))
    with pytest.raises(cli.Failure) as failure:
        cli._run(["echo"])
    assert failure.value.code == 3
    assert failure.value.message == "The answer of Wocai cannot be read."


def test_a_request_that_another_program_holds_for_a_moment_is_renamed(tmp_path):
    """W5: a virus scanner can hold the new request for a moment."""
    temporary = tmp_path / "x.request.tmp"
    temporary.write_text("{}", encoding="utf-8")
    opened = threading.Event()

    def hold_for_a_moment() -> None:
        with held_exclusively(temporary):
            opened.set()
            time.sleep(0.3)

    holder = threading.Thread(target=hold_for_a_moment)
    holder.start()
    assert opened.wait(5)
    cli._rename_request(temporary, tmp_path / "x.request.json")
    holder.join()
    assert (tmp_path / "x.request.json").read_text(encoding="utf-8") == "{}"
