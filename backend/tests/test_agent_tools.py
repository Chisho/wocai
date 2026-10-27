import json
import os
import tracemalloc
from pathlib import Path

import pytest

from tests.local_runs import local_executor
from wocai.models.types import ToolCall
from wocai.runtime.scope import AgentScope
from wocai.runtime import tools as tools_module
from wocai.runtime.tools import READ_CAP_CHARS, TOOL_SPECS, AgentToolset, read_window
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder
from wocai.store.store import ProjectStore
from wocai.runtime.scripts import ScriptLimits

RUNNER = Author(kind="agent_run", id="r1")
USER = Author()
RUN = "agents/extractor/runs/r1"
SECRET = "sk-agent-tools-secret-0123456789"
"""A configured key, as far as the toolset's `holds_secret` can tell."""


@pytest.fixture
async def toolset(tmp_path: Path) -> AgentToolset:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    project_root = store.project_root("demo")
    (project_root / "files").mkdir(exist_ok=True)
    (project_root / "files" / "input.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    return AgentToolset(
        store=store,
        scope=AgentScope(
            project_root=project_root,
            agent="extractor",
            run_id="r1",
            inputs=("files/input.csv",),
            upstream=(),
        ),
        executor=local_executor(),
        limits=ScriptLimits(timeout_s=20, output_cap_bytes=8192),
        project="demo",
        agent="extractor",
        run_id="r1",
        author=RUNNER,
        redact=lambda text: text,
        holds_secret=lambda text: SECRET in text,
    )


def call(name: str, arguments: dict | str, call_id: str = "c1") -> ToolCall:
    raw = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return ToolCall(id=call_id, name=name, arguments=raw)


def rescoped(toolset: AgentToolset, inputs: tuple[str, ...]) -> AgentToolset:
    """A toolset over the same run with a different set of wired inputs.

    Built here rather than on AgentToolset: production resolves wiring once per
    stage and constructs a fresh toolset, so a `with_inputs` helper on the class
    would be code only tests call.
    """
    return AgentToolset(
        store=toolset._store,
        scope=AgentScope(
            project_root=toolset._store.project_root("demo"),
            agent="extractor",
            run_id="r1",
            inputs=inputs,
            upstream=(),
        ),
        executor=toolset._executor,
        limits=toolset._limits,
        project="demo",
        agent="extractor",
        run_id="r1",
        author=RUNNER,
        redact=lambda text: text,
        holds_secret=lambda text: SECRET in text,
    )


def test_the_toolset_offers_exactly_the_six_tools_the_spec_names():
    """SPEC §5 lists six. Adding a seventh needs a spec amendment, not a commit."""
    assert sorted(spec.name for spec in TOOL_SPECS) == [
        "fail_stage",
        "finish_stage",
        "list_files",
        "read_file",
        "run_script",
        "write_file",
    ]
    for spec in TOOL_SPECS:
        assert spec.parameters["type"] == "object"
        assert spec.description.strip()


async def test_reading_a_wired_input_returns_its_content(toolset):
    result = await toolset.dispatch(call("read_file", {"path": "files/input.csv"}))
    assert result.is_error is False
    assert "a,b" in result.content


async def test_writing_lands_in_the_run_folder_through_the_store(toolset):
    result = await toolset.dispatch(call("write_file", {"path": f"{RUN}/out.csv", "text": "x\n"}))
    assert result.is_error is False
    assert toolset._store.read_file("demo", f"{RUN}/out.csv").text == "x\n"


async def test_malformed_arguments_come_back_as_a_tool_error_not_an_exception(toolset):
    """The single most important behavior in this file. A model that emits bad
    JSON has made a recoverable mistake; raising here would end the run."""
    result = await toolset.dispatch(call("read_file", "{not json"))
    assert result.is_error is True
    assert result.terminal is None
    assert "json" in result.content.lower()


async def test_a_missing_required_argument_is_a_tool_error(toolset):
    result = await toolset.dispatch(call("read_file", {}))
    assert result.is_error is True
    assert "path" in result.content


async def test_an_unknown_tool_name_is_a_tool_error_that_lists_the_real_ones(toolset):
    result = await toolset.dispatch(call("delete_everything", {}))
    assert result.is_error is True
    assert "read_file" in result.content


async def test_an_out_of_scope_path_is_a_tool_error_naming_what_is_allowed(toolset):
    """The message is the agent's only way to self-correct, so it must say
    where it MAY go, not just that it may not go there."""
    result = await toolset.dispatch(call("read_file", {"path": "../../etc/passwd"}))
    assert result.is_error is True


async def test_reading_another_agents_workspace_names_the_allowed_roots(toolset):
    result = await toolset.dispatch(call("read_file", {"path": "agents/other/workspace/x.txt"}))
    assert result.is_error is True
    assert "workspace" in result.content


async def test_reading_a_file_that_is_not_there_is_a_tool_error(toolset):
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/absent.csv"}))
    assert result.is_error is True
    assert result.terminal is None


async def test_a_large_file_is_cut_at_a_line_with_a_note_that_says_how_to_read_on(toolset):
    """Without a cap, one big input becomes a provider 400 the agent cannot
    recover from — and a big read stays in every later prompt of the stage:
    one 67 KB read made each later call cost about 24 000 tokens (BUG-033)."""
    text = "".join(f"row {n:05}\n" for n in range(10_000))  # 100 000 characters
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/big.txt", "text": text}))
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/big.txt"}))
    assert result.is_error is False
    body, note = result.content.split("\n[cut: ")
    assert len(body) == READ_CAP_CHARS  # 2 000 whole lines of 10 characters
    assert body.endswith("row 01999\n")
    assert note == (
        f"{RUN}/big.txt is 100000 characters in 10000 lines; this shows lines 1-2000. "
        "For the rest, call read_file with offset=2001. "
        "To work on the whole file at once, use a script.]"
    )

    rest = await toolset.dispatch(call("read_file", {"path": f"{RUN}/big.txt", "offset": 2001}))
    assert rest.content.startswith("row 02000\n")
    assert "this shows lines 2001-4000" in rest.content


async def test_offset_and_limit_read_a_part_by_line(toolset):
    text = "".join(f"line {n}\n" for n in range(1, 11))
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/ten.txt", "text": text}))
    part = await toolset.dispatch(
        call("read_file", {"path": f"{RUN}/ten.txt", "offset": 4, "limit": 3})
    )
    assert part.content.startswith("line 4\nline 5\nline 6\n\n[cut:")
    assert "this shows lines 4-6. For the rest, call read_file with offset=7." in part.content
    end = await toolset.dispatch(call("read_file", {"path": f"{RUN}/ten.txt", "offset": 9}))
    assert end.content.startswith("line 9\nline 10\n\n[cut:")
    assert "For the rest" not in end.content
    whole = await toolset.dispatch(call("read_file", {"path": f"{RUN}/ten.txt", "limit": 10}))
    assert whole.content == text


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"offset": 0}, "'offset' must be a line number"),
        ({"limit": "5"}, "'limit' must be a line number"),
        ({"offset": True}, "'offset' must be a line number"),
        ({"offset": 12}, "has 10 lines, so offset 12 is past its end"),
    ],
)
async def test_a_bad_offset_or_limit_is_a_tool_error_that_says_why(toolset, arguments, message):
    text = "".join(f"line {n}\n" for n in range(1, 11))
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/ten.txt", "text": text}))
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/ten.txt", **arguments}))
    assert result.is_error is True
    assert message in result.content


async def test_a_line_longer_than_the_cap_is_cut_and_says_so(toolset):
    await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/wide.txt", "text": "x" * (READ_CAP_CHARS + 5) + "\nend\n"})
    )
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/wide.txt"}))
    body, note = result.content.split("\n\n[cut: ")
    assert body == "x" * READ_CAP_CHARS  # no newline after a cut line: the gap adds one
    assert f"Line 1 alone is over {READ_CAP_CHARS} characters" in note
    assert "offset=2" in note


def test_a_window_of_a_huge_file_of_short_lines_allocates_about_one_window():
    """Security M-1: a list of every line of 20 MB of "1\\n" peaked at 688 MB,
    on every paging call. The window is found by scanning the text, so a
    read allocates about what it returns."""
    text = "1\n" * 2_500_000  # 5 MB, 2.5 million lines
    for arguments, tail in (({}, False), ({"offset": 2_400_000}, False), ({}, True)):
        tracemalloc.start()
        try:
            result = read_window("big.txt", text, arguments, tail=tail)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        assert peak < 1_000_000, (arguments, tail, peak)
        assert "2500000 lines" in result
    assert read_window("big.txt", text, {"offset": 2_400_000}).startswith("1\n")
    assert "lines 2400001-2410000" in read_window("big.txt", text, {"offset": 2_400_001})
    assert "lines 2490001-2500000" in read_window("big.txt", text, {}, tail=True)


def test_the_window_matches_line_numbers_on_awkward_text():
    text = "a\n\nccc\r\nd"  # an empty line, a CRLF line, no final newline
    assert read_window("t", text, {}) == text
    assert read_window("t", text, {"offset": 2, "limit": 1}).startswith(
        "\n\n[cut: t is 9 characters in 4 lines; this shows line 2."
    )
    assert read_window("t", text, {"offset": 4}).startswith("d\n\n[cut:")
    assert read_window("t", "", {}) == ""


async def test_a_file_over_the_read_limit_is_refused_before_it_is_read(toolset, monkeypatch):
    """Security M-1: the whole file is read and decoded before a window is
    cut, so read_file does not open one over READ_MAX_BYTES at all."""
    monkeypatch.setattr(tools_module, "READ_MAX_BYTES", 100)
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/big.txt", "text": "x" * 101}))
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/big.txt"}))
    assert result.is_error is True
    assert "101 bytes, more than the 100 bytes read_file can open" in result.content
    assert "script" in result.content


def test_read_file_offers_offset_and_limit_in_its_schema():
    spec = next(spec for spec in TOOL_SPECS if spec.name == "read_file")
    assert set(spec.parameters["properties"]) == {"path", "offset", "limit"}
    assert spec.parameters["required"] == ["path"]


async def test_a_binary_file_is_reported_not_mangled(toolset):
    project_root = toolset._store.project_root("demo")
    (project_root / "files" / "scan.pdf").write_bytes(b"%PDF-1.4\x00\xff\xfe binary")
    scoped = rescoped(toolset, ("files/input.csv", "files/scan.pdf"))
    result = await scoped.dispatch(call("read_file", {"path": "files/scan.pdf"}))
    assert result.is_error is False
    assert "binary" in result.content.lower()
    # Names the way out: the project's environment decides what a script
    # can import (Phase 8C), not a fixed set the image installs.
    assert "script" in result.content.lower()


async def test_listing_a_folder_shows_its_files(toolset):
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/a.txt", "text": "1"}))
    result = await toolset.dispatch(call("list_files", {"path": RUN}))
    assert "a.txt" in result.content


async def test_running_a_script_returns_its_output(toolset):
    await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/ok.py", "text": "print('hello from the script')"})
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/ok.py"}))
    assert result.is_error is False
    assert "hello from the script" in result.content
    assert "exit code 0" in result.content


async def test_a_script_that_leaves_a_helper_behind_is_told_so_not_that_it_was_slow(toolset):
    """Security I-2: the agent must not "fix" the speed of a script that
    finished at once. The helper is killed when the script ends."""
    import subprocess
    import time

    toolset._limits = ScriptLimits(timeout_s=30, output_cap_bytes=8192)
    helper = (
        "import os, pathlib, time; "
        "pathlib.Path('helper.pid').write_text(str(os.getpid())); time.sleep(60)"
    )
    await toolset.dispatch(
        call(
            "write_file",
            {
                "path": f"{RUN}/leaver.py",
                "text": "import pathlib, subprocess, sys, time\n"
                f"subprocess.Popen([sys.executable, '-c', {helper!r}])\n"
                "while not pathlib.Path('helper.pid').exists():\n"
                "    time.sleep(0.05)\n",
            },
        )
    )
    started = time.monotonic()
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/leaver.py"}))
    assert time.monotonic() - started < 15
    assert result.is_error is True and result.terminal is None
    assert "time limit" not in result.content
    assert "exit code 0" in result.content
    assert "was still running after the script ended and was killed" in result.content
    assert "must not leave processes behind" in result.content
    pid = (toolset._store.project_root("demo") / RUN / "helper.pid").read_text(encoding="utf-8")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        listing = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True
        ).stdout
        if f'"{pid}"' not in listing:
            break
        time.sleep(0.1)
    assert f'"{pid}"' not in listing, f"the helper {pid} is still running"


async def test_a_crashing_script_is_a_tool_result_carrying_the_traceback(toolset):
    """SPEC §5, stated as a test: the traceback flows back into the loop and
    the agent is free to fix it. `is_error` is True so the model sees it went
    wrong; `terminal` is None so the run continues."""
    await toolset.dispatch(
        call(
            "write_file",
            {"path": f"{RUN}/boom.py", "text": "raise ValueError('deliberate crash')"},
        )
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/boom.py"}))
    assert result.is_error is True
    assert result.terminal is None
    assert "ValueError" in result.content
    assert "deliberate crash" in result.content


async def test_run_script_carries_its_streams_for_the_run_log(toolset):
    """R4: the result carries the whole streams of the script for run.log.
    The model gets only `content`. A tool that runs no script carries none."""
    await toolset.dispatch(
        call(
            "write_file",
            {
                "path": f"{RUN}/two.py",
                "text": "import sys\nprint('out')\nprint('err', file=sys.stderr)\n",
            },
        )
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/two.py"}))
    assert result.streams is not None
    # Intact: print() writes CRLF on Windows.
    assert (result.streams.stdout, result.streams.stderr) == ("out\r\n", "err\r\n")
    assert result.streams.stdout_truncated is False and result.streams.stderr_truncated is False
    listed = await toolset.dispatch(call("list_files", {"path": RUN}))
    assert listed.streams is None


async def test_a_refused_run_script_carries_no_streams(toolset):
    """No script ran, so there is nothing to put in run.log."""
    result = await toolset.dispatch(call("run_script", {"path": "files/input.csv"}))
    assert result.is_error is True
    assert result.streams is None


async def test_a_key_in_a_script_command_line_is_a_tool_error_and_never_reaches_the_executor(toolset):
    """A script can read any process's argv:
    the command line is refused, not redacted. A tool error, not a run end."""

    class Spy:
        calls: list = []

        async def run(self, **request):
            self.calls.append(request)
            raise AssertionError("the executor was called")

    toolset._executor = Spy()
    for arguments in (
        {"path": f"{RUN}/ok.py", "args": ["--token", SECRET]},
        {"path": f"{RUN}/{SECRET}.py"},
    ):
        result = await toolset.dispatch(call("run_script", arguments))
        assert result.is_error is True and result.terminal is None
        assert "may not hold an API key" in result.content
        assert SECRET not in result.content
    assert Spy.calls == []


async def test_a_script_outside_the_executable_scope_is_refused(toolset):
    """`files/` is readable but not executable."""
    project_root = toolset._store.project_root("demo")
    (project_root / "files" / "evil.py").write_text("print('no')", encoding="utf-8")
    scoped = rescoped(toolset, ("files/input.csv", "files/evil.py"))
    result = await scoped.dispatch(call("run_script", {"path": "files/evil.py"}))
    assert result.is_error is True


async def test_the_agent_cannot_overwrite_the_runtimes_own_files(toolset):
    """CR-002 delta C: the report is the trail, so a run may not edit it directly."""
    for name in ("run.json", "run-report.md", "run.log"):
        result = await toolset.dispatch(
            call("write_file", {"path": f"{RUN}/{name}", "text": "rewritten"})
        )
        assert result.is_error is True, name
        assert "finish_stage" in result.content


async def test_finish_stage_declares_outputs_and_ends_the_stage(toolset):
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/report.md", "text": "# done"}))
    result = await toolset.dispatch(
        call("finish_stage", {"outputs": [f"{RUN}/report.md"], "report": "Extracted 5 rows."})
    )
    assert result.terminal == "finish"
    assert result.outputs == [f"{RUN}/report.md"]
    assert result.report == "Extracted 5 rows."


async def test_finish_stage_refuses_an_output_that_does_not_exist(toolset):
    """"If a file exists, the work it represents is done" cuts both ways: a
    declared output that is not on disk means the stage is not done, and the
    agent gets told so rather than the run recording a file that is not there."""
    result = await toolset.dispatch(
        call("finish_stage", {"outputs": [f"{RUN}/ghost.csv"], "report": "all good"})
    )
    assert result.is_error is True
    assert "ghost.csv" in result.content


async def test_finish_stage_refuses_an_output_outside_the_run_folder(toolset):
    await toolset.dispatch(
        call("write_file", {"path": "agents/extractor/workspace/scratch.csv", "text": "x"})
    )
    result = await toolset.dispatch(
        call(
            "finish_stage",
            {"outputs": ["agents/extractor/workspace/scratch.csv"], "report": "done"},
        )
    )
    assert result.is_error is True
    # The refusal has to name where outputs DO live, or the agent has nothing
    # to act on — asserting on the path rather than on a turn of phrase.
    assert RUN in result.content


async def test_finish_stage_with_no_outputs_is_allowed(toolset):
    """A stage that only reasons — reading, deciding, writing its report — is a
    legitimate stage; requiring a file would push agents to invent one."""
    result = await toolset.dispatch(
        call("finish_stage", {"outputs": [], "report": "Nothing to do."})
    )
    assert result.terminal == "finish"


async def test_fail_stage_carries_what_was_tried_and_what_is_needed(toolset):
    result = await toolset.dispatch(
        call("fail_stage", {"tried": "parsed the PDF three ways", "needed": "a text-layer PDF"})
    )
    assert result.terminal == "fail"
    assert "tried" in result.content.lower()
    assert "text-layer PDF" in result.content


async def test_a_filesystem_refusal_is_a_tool_error_not_a_dead_run(toolset):
    """Found by review. Writing under a path whose parent is a FILE raises
    NotADirectoryError from mkdir — an OSError, not a PathError. Before the
    fix it escaped dispatch, escaped the loop, and left the run saying
    "running" on disk with a reason about a backend that never stopped."""
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/data.csv", "text": "a\n"}))
    result = await toolset.dispatch(
        call("write_file", {"path": f"{RUN}/data.csv/inner.txt", "text": "x"})
    )
    assert result.is_error is True
    assert result.terminal is None
    assert "data.csv" in result.content



@pytest.mark.parametrize("args", [["a"] * 257, ["a" * 4097], ["a" * 4096] * 17])
async def test_run_script_arguments_over_the_caps_are_a_tool_error(toolset, args):
    """Arguments over the caps (SPEC §11)
    are the agent's mistake: a tool error, and the executor is not called."""

    class Spy:
        calls: list = []

        async def run(self, **request):
            self.calls.append(request)
            raise AssertionError("the executor was called")

    toolset._executor = Spy()
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/ok.py", "args": args}))
    assert result.is_error is True and result.terminal is None
    assert "at most 256 arguments" in result.content
    assert Spy.calls == []


async def test_a_nul_character_in_an_argument_is_a_tool_error(toolset):
    """Windows cannot put a NUL character on a command line: a tool error
    with the reason, and the executor is not called."""

    class Spy:
        calls: list = []

        async def run(self, **request):
            self.calls.append(request)
            raise AssertionError("the executor was called")

    toolset._executor = Spy()
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/ok.py", "args": ["a\x00b"]}))
    assert result.is_error is True and result.terminal is None
    assert "NUL character" in result.content
    assert Spy.calls == []


@pytest.mark.skipif(os.name != "posix", reason="names Windows cannot hold")
async def test_listing_a_folder_skips_names_the_app_cannot_use_and_says_so(toolset):
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/a.txt", "text": "1"}))
    raw = os.fsencode(toolset._scope.project_root / RUN)
    with open(raw + b"/" + b"\xe9" * 100, "wb") as handle:
        handle.write(b"odd")
    os.mkdir(raw + b"/a:b")
    result = await toolset.dispatch(call("list_files", {"path": RUN}))
    assert result.is_error is False
    lines = result.content.splitlines()
    assert f"{RUN}/a.txt" in lines
    assert lines[-1] == "(2 names hidden: the app cannot use them; rename them in VS Code)"
    result.content.encode("utf-8")
