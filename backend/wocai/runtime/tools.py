from __future__ import annotations

import json
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from wocai.models.types import ToolCall, ToolSpec
from wocai.runtime.executor import ScriptExecutor, ScriptResult
from wocai.runtime.scope import AgentScope
from wocai.store.commands import Author, WriteFile
from wocai.store.paths import PathError
from wocai.store.runstate import ScriptLimits, run_dir
from wocai.store.store import ProjectStore

# A read that fills the context window becomes a provider 400 the agent cannot
# recover from, so the context window is a rail like the token budget is.
READ_CAP_CHARS = 60_000
SCRIPT_OUTPUT_IN_RESULT = 8_000


class ToolResult(BaseModel):
    content: str
    """What the model sees. Errors are phrased as instructions, not verdicts."""
    is_error: bool = False
    terminal: Literal["finish", "fail"] | None = None
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None


class Toolset(Protocol):
    """The seam that lets agents and the Assistant share one engine (SPEC §6).

    `run_loop` knows this Protocol and nothing else about what a tool does, so
    Phase 3 supplies a different implementation — canvas tools, project-wide
    authoring, run control — and the loop is untouched.
    """

    def specs(self) -> list[ToolSpec]: ...

    async def dispatch(self, call: ToolCall) -> ToolResult: ...


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="read_file",
        description=(
            "Read a text file. Paths are project-relative. You can read your "
            "workspace, this run's folder, the files wired into this run, the "
            "outputs of upstream runs, and your own workflow's rules. Large "
            "files come back truncated; binary files do not come back at all — "
            "process those with a script."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="write_file",
        description=(
            "Write a text file, creating or replacing it. You can write inside "
            "your workspace and inside this run's folder, nowhere else. Report "
            "what a stage did through finish_stage, not by writing the run report."
        ),
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "text": {"type": "string"}},
            "required": ["path", "text"],
        },
    ),
    ToolSpec(
        name="list_files",
        description="List a folder's direct contents. Same reach as read_file.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="run_script",
        description=(
            "Run a Python script and get its exit code, stdout and stderr back. "
            "The script runs with its working directory set to this run's folder, "
            "so inside the script the run folder is '.' — a file you wrote at "
            "'agents/<you>/runs/<run>/data.csv' is just 'data.csv' there. pandas, "
            "openpyxl, Pillow and pypdf are installed. If it crashes you get the "
            "traceback: read it, fix the script, run it again. You can run scripts "
            "in your workspace, in this run's folder, and the ones attached to "
            "your stages — the attached ones are read-only, so copy one into your "
            "workspace to change it."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "args": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="finish_stage",
        description=(
            "Declare this stage done. 'outputs' names the files this stage "
            "produced, project-relative, inside this run's folder — they must "
            "already exist. 'report' is your account of what you did and why; it "
            "becomes this stage's section of the run report, so write what "
            "actually happened, including anything that went wrong on the way."
        ),
        parameters={
            "type": "object",
            "properties": {
                "outputs": {"type": "array", "items": {"type": "string"}},
                "report": {"type": "string"},
            },
            "required": ["outputs", "report"],
        },
    ),
    ToolSpec(
        name="fail_stage",
        description=(
            "Give up on this stage. Only after you have genuinely tried to "
            "recover. 'tried' is what you attempted; 'needed' is what would let "
            "this stage succeed. Both go on the record and are what a human "
            "reads first."
        ),
        parameters={
            "type": "object",
            "properties": {"tried": {"type": "string"}, "needed": {"type": "string"}},
            "required": ["tried", "needed"],
        },
    ),
]

_NAMES = ", ".join(sorted(spec.name for spec in TOOL_SPECS))


class _MissingArgument(PathError):
    """A tool called with the wrong shape. Carried as a PathError so `dispatch`
    turns it into a tool result through the same path as a scope refusal."""


class AgentToolset:
    """SPEC §5's six tools, bound to one agent, one run and one scope.

    Every failure mode below returns a ToolResult with `is_error=True`. None of
    them raises. That is not defensive style — it is the mechanism SPEC §5's
    self-recovery is made of: an exception here ends a run, while a result
    gives the agent the error text and another iteration to act on it. The only
    things that escape this class are genuine infrastructure failures, which
    the loop is meant to end a run on.
    """

    def __init__(
        self,
        *,
        store: ProjectStore,
        scope: AgentScope,
        executor: ScriptExecutor,
        limits: ScriptLimits,
        project: str,
        agent: str,
        run_id: str,
        author: Author,
    ) -> None:
        self._store = store
        self._scope = scope
        self._executor = executor
        self._limits = limits
        self._project = project
        self._agent = agent
        self._run_id = run_id
        self._author = author
        self._run_prefix = run_dir(agent, run_id)

    def specs(self) -> list[ToolSpec]:
        return TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        handler = getattr(self, f"_tool_{call.name}", None)
        if handler is None:
            return _error(f"There is no tool called {call.name!r}. The tools are: {_NAMES}.")
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(
                f"The arguments for {call.name} were not valid JSON ({exc.msg}). "
                "Send them again as a JSON object."
            )
        if not isinstance(arguments, dict):
            return _error(f"The arguments for {call.name} must be a JSON object.")
        try:
            return await handler(arguments)
        except PathError as exc:
            # Scope and path refusals. The message names the allowed roots, so
            # the agent can correct itself on the next iteration.
            return _error(exc.message)
        except OSError as exc:
            # The filesystem refusing an operation the agent asked for is an
            # ordinary agent mistake, not infrastructure breakage. Writing to
            # "data.csv/inner.txt" when data.csv is a file raises
            # NotADirectoryError from mkdir; without this arm that escapes the
            # loop, kills the run, and — because nothing else catches it — the
            # run is left saying "running" on disk and reads back as
            # "interrupted" with a reason that never happened.
            return _error(
                f"{call.name} could not touch {arguments.get('path', 'that path')!r}: "
                f"{exc.strerror or exc}. Check the path and try again."
            )

    # -- the six ------------------------------------------------------

    async def _tool_read_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "read_file")
        self._scope.resolve_read(path)
        content = self._store.read_file(self._project, path)
        if content.binary or content.text is None:
            return ToolResult(
                content=(
                    f"{path} is a binary file, so it cannot be read as text. "
                    "Process it with a script instead — pypdf, Pillow, pandas and "
                    "openpyxl are installed."
                )
            )
        if len(content.text) > READ_CAP_CHARS:
            return ToolResult(
                content=(
                    content.text[:READ_CAP_CHARS]
                    + f"\n\n[truncated: {path} is {len(content.text)} characters, "
                    f"showing the first {READ_CAP_CHARS}. Use a script to process "
                    "the whole file.]"
                )
            )
        return ToolResult(content=content.text)

    async def _tool_write_file(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "write_file")
        text = _require(arguments, "text", "write_file")
        # The runtime-owned carve-out (CR-002 delta C) is enforced inside
        # `resolve_write`, not here. One rule, one place: two spellings of "the
        # run owns this file" drift, and the drift is silent until an agent
        # overwrites its own run report.
        self._scope.resolve_write(path)
        await self._store.apply(
            WriteFile(project=self._project, path=path, text=text), self._author
        )
        return ToolResult(content=f"Wrote {len(text)} characters to {path}.")

    async def _tool_list_files(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "list_files")
        self._scope.resolve_read(path)
        entries = self._store.list_dir(self._project, path)
        if not entries:
            return ToolResult(content=f"{path} is empty.")
        return ToolResult(content="\n".join(entries))

    async def _tool_run_script(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "run_script")
        args = arguments.get("args") or []
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return _error("run_script's 'args' must be a list of strings.")
        script = self._scope.resolve_script(path)
        cwd = self._scope.resolve_read(self._run_prefix)
        result = await self._executor.run(script=script, cwd=cwd, args=args, limits=self._limits)

        if result.timed_out:
            return _error(
                f"{path} was killed after the time limit. Make it finish faster, or "
                f"do the work in smaller pieces.\n{_streams(result)}"
            )
        if result.killed:
            # The script itself exited; a helper it started held the output
            # open and was killed with the group (security I-2). Said plainly,
            # or the agent "fixes" a script that finished in a moment.
            return _error(
                f"{path} finished with exit code {result.exit_code}, but a process it "
                "started was still running and was killed. A script must not leave "
                f"processes behind — wait for every helper before it exits.\n{_streams(result)}"
            )
        summary = f"{path} finished with exit code {result.exit_code}.\n{_streams(result)}"
        # A non-zero exit is a TOOL RESULT, not a run failure (SPEC §5). The
        # traceback is in stderr and the agent gets another iteration.
        return ToolResult(content=summary, is_error=result.exit_code != 0)

    async def _tool_finish_stage(self, arguments: dict) -> ToolResult:
        outputs = arguments.get("outputs")
        report = arguments.get("report")
        if not isinstance(outputs, list) or not all(isinstance(o, str) for o in outputs):
            return _error("finish_stage's 'outputs' must be a list of file paths.")
        if not isinstance(report, str) or not report.strip():
            return _error(
                "finish_stage needs a 'report': what you did and why. It becomes "
                "this stage's section of the run report."
            )
        prefix = f"{self._run_prefix}/"
        for path in outputs:
            if not path.startswith(prefix):
                return _error(
                    f"{path} is not in this run's folder. A stage's outputs live in "
                    f"{self._run_prefix}/ — copy the file there and declare it again."
                )
            self._scope.resolve_read(path)
            if not self._store.file_exists(self._project, path):
                return _error(
                    f"You declared {path} as an output, but it is not on disk. "
                    "Write it first, then finish the stage."
                )
        return ToolResult(
            content="Stage finished.", terminal="finish", outputs=outputs, report=report
        )

    async def _tool_fail_stage(self, arguments: dict) -> ToolResult:
        tried = _require(arguments, "tried", "fail_stage")
        needed = _require(arguments, "needed", "fail_stage")
        return ToolResult(
            content=f"Stage failed.\nTried: {tried}\nNeeded: {needed}",
            terminal="fail",
            report=f"Tried: {tried}\nNeeded: {needed}",
        )


def _require(arguments: dict, field: str, tool_name: str) -> str:
    value = arguments.get(field)
    if not isinstance(value, str):
        raise _MissingArgument(
            "invalid_name", f"{tool_name} needs a '{field}' argument (a string)."
        )
    return value


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


def _streams(result: ScriptResult) -> str:
    parts = []
    if result.stdout:
        parts.append(f"stdout:\n{result.stdout[:SCRIPT_OUTPUT_IN_RESULT]}")
    if result.stderr:
        parts.append(f"stderr:\n{result.stderr[:SCRIPT_OUTPUT_IN_RESULT]}")
    return "\n".join(parts) if parts else "(no output)"
