import json
import os
from pathlib import Path

import pytest

from wocai.models.types import ToolCall
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.scope import AgentScope
from wocai.runtime.tools import TOOL_SPECS, AgentToolset
from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder
from wocai.store.runstate import ScriptLimits
from wocai.store.store import ProjectStore

RUNNER = Author(kind="agent_run", id="r1")
USER = Author()
RUN = "agents/extractor/runs/r1"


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
        executor=ScriptExecutor(),
        limits=ScriptLimits(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=8192),
        project="demo",
        agent="extractor",
        run_id="r1",
        author=RUNNER,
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


async def test_a_large_file_is_truncated_with_a_visible_marker(toolset):
    """Without a cap, one big input becomes a provider 400 the agent cannot
    recover from — the context window is a rail like any other."""
    await toolset.dispatch(call("write_file", {"path": f"{RUN}/big.txt", "text": "x" * 200_000}))
    result = await toolset.dispatch(call("read_file", {"path": f"{RUN}/big.txt"}))
    assert result.is_error is False
    assert len(result.content) < 200_000
    assert "truncated" in result.content.lower()


async def test_a_binary_file_is_reported_not_mangled(toolset):
    project_root = toolset._store.project_root("demo")
    (project_root / "files" / "scan.pdf").write_bytes(b"%PDF-1.4\x00\xff\xfe binary")
    scoped = rescoped(toolset, ("files/input.csv", "files/scan.pdf"))
    result = await scoped.dispatch(call("read_file", {"path": "files/scan.pdf"}))
    assert result.is_error is False
    assert "binary" in result.content.lower()
    # Names the way out, since pypdf and Pillow are in the image (SPEC §9).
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


@pytest.mark.skipif(os.name != "posix", reason="process groups are posix-only")
async def test_a_script_that_leaves_a_helper_behind_is_told_so_not_that_it_was_slow(toolset):
    """Security I-2: the agent must not "fix" the speed of a script that
    finished at once."""
    toolset._limits = ScriptLimits(timeout_s=2, memory_cap_mb=1024, output_cap_bytes=8192)
    await toolset.dispatch(
        call(
            "write_file",
            {
                "path": f"{RUN}/leaver.py",
                "text": "import subprocess, sys\n"
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n",
            },
        )
    )
    result = await toolset.dispatch(call("run_script", {"path": f"{RUN}/leaver.py"}))
    assert result.is_error is True and result.terminal is None
    assert "time limit" not in result.content
    assert "exit code 0" in result.content
    assert "must not leave processes behind" in result.content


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
