from __future__ import annotations

import json
from typing import Callable, Literal, Protocol

from pydantic import BaseModel, Field

from wocai.models.types import ToolCall, ToolSpec
from wocai.runtime.masking import StubKind
from wocai.runtime.scope import AgentScope
from wocai.runtime.worker_client import WorkerClient
from wocai.store.commands import Author, WriteFile
from wocai.store.paths import PathError
from wocai.store.runstate import run_dir
from wocai.store.store import FolderNames, ProjectStore
from wocai.worker.schema import ORPHAN_NOTE, TRUNCATION_NOTE_START, ScriptLimits, ScriptResult

# A read that fills the context window becomes a provider 400 the agent cannot
# recover from, and a large read stays in every later prompt of the stage: one
# 67 KB index made each later call cost about 24 000 tokens (BUG-033). So a
# read returns at most this much, and the rest is read by line with
# offset/limit or processed by a script.
READ_CAP_CHARS = 20_000
# The largest file read_file opens at all: the whole file is read and decoded
# before a window of it is cut (security M-1). Larger is a job for a script.
READ_MAX_BYTES = 50_000_000
SCRIPT_OUTPUT_IN_RESULT = 8_000


class ScriptStreams(BaseModel):
    """The two streams of one script that ran, whole, for run.log (Phase 9,
    R4). The model does not get these: it gets the excerpt in
    `ToolResult.content`. Each stream ends with the notes of the worker, as
    `redact_stream` keeps them."""

    stdout: str
    stderr: str
    stdout_truncated: bool
    """True when the output cap of the worker cut stdout."""
    stderr_truncated: bool
    """True when the output cap of the worker cut stderr."""

    @classmethod
    def from_result(cls, result: ScriptResult) -> ScriptStreams:
        return cls(
            stdout=result.stdout,
            stderr=result.stderr,
            stdout_truncated=result.stdout_truncated,
            stderr_truncated=result.stderr_truncated,
        )

    def redacted(self, redact: Callable[[str], str]) -> ScriptStreams:
        """Each stream redacted whole, before any cut (`redact_stream`).
        Redacting a redacted stream again changes nothing."""
        return self.model_copy(
            update={
                "stdout": redact_stream(self.stdout, self.stdout_truncated, redact),
                "stderr": redact_stream(self.stderr, self.stderr_truncated, redact),
            }
        )


class ToolResult(BaseModel):
    content: str
    """What the model sees. Errors are phrased as instructions, not verdicts."""
    is_error: bool = False
    terminal: Literal["finish", "fail"] | None = None
    outputs: list[str] = Field(default_factory=list)
    report: str | None = None
    streams: ScriptStreams | None = None
    """For run.log only, never for the model (Phase 9, R4): the redacted
    streams of the script that this call ran. None for every other tool,
    and for a run_script call that ran no script (a refusal)."""


class Toolset(Protocol):
    """The seam that lets agents and the Assistant share one engine (SPEC §6).

    `run_loop` knows this Protocol and nothing else about what a tool does, so
    Phase 3 supplies a different implementation — canvas tools, project-wide
    authoring, run control — and the loop is untouched.
    """

    def specs(self) -> list[ToolSpec]: ...

    async def dispatch(self, call: ToolCall) -> ToolResult: ...


LINE_OFFSET = {
    "type": "integer",
    "minimum": 1,
    "description": "The first line to return, counting from 1. Default 1.",
}
LINE_LIMIT = {
    "type": "integer",
    "minimum": 1,
    "description": "The most lines to return. Default: as many as fit in one read.",
}


def read_window(path: str, text: str, arguments: dict, *, tail: bool = False) -> str:
    """What one read_file call returns (BUG-033): the lines asked for, at most
    READ_CAP_CHARS characters, cut at a line boundary, and a note whenever
    the result is not the whole file.

    Shared by the agents' read_file and the Assistant's, so the two cannot
    drift. `tail` is the Assistant's (right for run.log): the last lines that
    fit. A bad `offset` or `limit` raises PathError, which both toolsets
    return as a tool error.
    """
    offset = _line_number(arguments, "offset")
    limit = _line_number(arguments, "limit")
    if tail and (offset is not None or limit is not None):
        raise _MissingArgument(
            "invalid_name", "read_file takes 'tail' or 'offset'/'limit', not both."
        )
    # Lines end at "\n" only: str.splitlines also breaks on form feeds and
    # Unicode separators, and its line numbers would not match an editor's.
    # No per-line list anywhere (security M-1: a list of every line of a
    # 20 MB file of short lines peaked near 700 MB, on every paging call).
    # `str.count` and `str.find` run in C over the text; the Python loops
    # below walk at most one window, READ_CAP_CHARS characters.
    size = len(text)
    total = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    if offset is not None and offset > max(total, 1):
        raise _MissingArgument(
            "invalid_name", f"{path} has {total} lines, so offset {offset} is past its end."
        )

    line_cut = False
    if tail:
        # The first line start at or after size - READ_CAP_CHARS.
        start = max(0, size - READ_CAP_CHARS)
        if start > 0 and text[start - 1] != "\n":
            newline = text.find("\n", start)
            start = size if newline == -1 else newline + 1
        if start >= size and total:
            # The last line alone is over the cap: its end, marked.
            body = text[-READ_CAP_CHARS:]
            first = last = total
            line_cut = True
        else:
            body = text[start:]
            first, last = text.count("\n", 0, start) + 1, total
    else:
        first = offset or 1
        stop = total if limit is None else min(total, first - 1 + limit)
        begin = _line_start(text, first)
        end = begin
        last = first - 1
        bound = min(size, begin + READ_CAP_CHARS)
        while last < stop:
            newline = text.find("\n", end, bound)
            if newline != -1:
                end = newline + 1
            elif size <= bound and end < size:
                end = size  # the last line, unterminated, fits
            else:
                break  # the next line does not fit in this read
            last += 1
        if last == first - 1 and last < stop:
            # The first line alone is over the cap: its start, marked.
            last = first
            body = text[begin : begin + READ_CAP_CHARS]
            line_cut = True
        else:
            body = text[begin:end]

    if first <= 1 and last >= total and not line_cut:
        return body
    gap = "\n" if body.endswith("\n") else "\n\n"  # one blank line before the note
    return f"{body}{gap}{_window_note(path, len(text), total, first, last, line_cut, tail)}"


def _line_start(text: str, line: int) -> int:
    """The index where 1-based `line` starts: just after the (line - 1)th
    "\\n". A binary search on `str.count`, so finding line 2 000 000 is some
    25 scans in C rather than two million steps in Python."""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high) // 2
        if text.count("\n", 0, middle) >= line - 1:
            high = middle
        else:
            low = middle + 1
    return low


def _window_note(
    path: str, chars: int, total: int, first: int, last: int, line_cut: bool, tail: bool
) -> str:
    """Says what the read left out and the exact call that reads on."""
    shown = f"lines {first}-{last}" if last > first else f"line {first}"
    parts = [f"[cut: {path} is {chars} characters in {total} lines; this shows {shown}."]
    if line_cut:
        parts.append(
            f"Line {last} alone is over {READ_CAP_CHARS} characters, so only its "
            f"{'end' if tail else 'start'} is shown; read it whole with a script."
        )
    if tail and first > 1:
        parts.append(f"For earlier lines, call read_file with offset=1 and limit={first - 1}.")
    if not tail and last < total:
        parts.append(f"For the rest, call read_file with offset={last + 1}.")
    parts.append("To work on the whole file at once, use a script.]")
    return " ".join(parts)


def _line_number(arguments: dict, field: str) -> int | None:
    value = arguments.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _MissingArgument(
            "invalid_name",
            f"read_file's '{field}' must be a line number: a whole number, 1 or more.",
        )
    return value


TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="read_file",
        description=(
            "Read a text file. Paths are project-relative. You can read your "
            "workspace, this run's folder, the files wired into this run, the "
            "outputs of upstream runs, and your own workflow's rules. One read "
            f"returns at most {READ_CAP_CHARS} characters: a longer file comes "
            "back cut at a line, with a note that gives its size and the offset "
            "to read on from. 'offset' and 'limit' read a part, by line. What "
            "you read stays in every later prompt of this stage, so read what "
            "you need and process a large file with a script. Binary files do "
            "not come back at all — process those with a script."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "offset": LINE_OFFSET,
                "limit": LINE_LIMIT,
            },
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
            "'agents/<you>/runs/<run>/data.csv' is just 'data.csv' there. The "
            "project's environment decides what a script can import: see "
            "`environment/requirements.txt`. If it crashes you get the "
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

CLEARABLE: dict[str, StubKind] = {
    "read_file": "refetch",
    "list_files": "refetch",
    "run_script": "rerun_agent",
}
"""The agent tools whose old results masking may clear (Phase 8D, R4), with
the stub each gets. write_file, finish_stage and fail_stage are not in it:
their results are short, and they say what the agent did."""


class _MissingArgument(PathError):
    """A tool called with the wrong shape. Carried as a PathError so `dispatch`
    turns it into a tool result through the same path as a scope refusal."""


def hidden_note(count: int) -> str:
    """How many names a list leaves out because the app cannot use them
    (SPEC §12), for a tool result, the stage context and the run report."""
    if count == 1:
        return "1 name hidden: the app cannot use it; rename it in VS Code"
    return f"{count} names hidden: the app cannot use them; rename them in VS Code"


def list_files_result(path: str, listed: FolderNames) -> ToolResult:
    """`list_files` of the agent and of the Assistant: one path a line, and
    a last line that counts the hidden names when there are some."""
    if listed.paths:
        lines = list(listed.paths)
    elif listed.skipped:
        lines = [f"{path} holds no usable name."]
    else:
        lines = [f"{path} is empty."]
    if listed.skipped:
        lines.append(f"({hidden_note(listed.skipped)})")
    return ToolResult(content="\n".join(lines))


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
        executor: WorkerClient,
        limits: ScriptLimits,
        project: str,
        agent: str,
        run_id: str,
        author: Author,
        redact: Callable[[str], str],
        holds_secret: Callable[[str], bool],
    ) -> None:
        """`redact` is the run's redactor: a text is redacted whole before
        any cut, so a cut never leaves part of a key in view.
        `holds_secret` tells whether a text holds a configured key: a
        run_script command line that does is refused."""
        self._store = store
        self._scope = scope
        self._redact = redact
        self._holds_secret = holds_secret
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
        content = self._store.read_file(self._project, path, max_bytes=READ_MAX_BYTES)
        if content.binary or content.text is None:
            return ToolResult(
                content=(
                    f"{path} is a binary file, so it cannot be read as text. "
                    "Process it with a script instead. The project's environment "
                    "decides what a script can import: see `environment/requirements.txt`."
                )
            )
        # The whole file first: a window, or a later page, can then never
        # return part of a key.
        return ToolResult(content=read_window(path, self._redact(content.text), arguments))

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
        return list_files_result(path, self._store.list_dir(self._project, path))

    async def _tool_run_script(self, arguments: dict) -> ToolResult:
        path = _require(arguments, "path", "run_script")
        args = arguments.get("args") or []
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return _error("run_script's 'args' must be a list of strings.")
        refuse_oversized_arguments(args)
        refuse_secret_arguments(self._holds_secret, path, args)
        script = self._scope.resolve_script(path)
        cwd = self._scope.resolve_read(self._run_prefix)
        result = await self._executor.run(
            project_root=self._scope.project_root, script=script, cwd=cwd, args=args, limits=self._limits
        )
        # Redacted one time, whole, here: the excerpt that the model gets and
        # the streams that run.log gets come from the same redacted text.
        streams = ScriptStreams.from_result(result).redacted(self._redact)

        if result.timed_out:
            return ToolResult(
                content=(
                    f"{path} was killed after the time limit. Make it finish faster, or "
                    f"do the work in smaller pieces.\n{_streams(streams)}"
                ),
                is_error=True,
                streams=streams,
            )
        if result.killed:
            # The script itself exited; a helper it started held the output
            # open and was killed with the group (security I-2). Said plainly,
            # or the agent "fixes" a script that finished in a moment.
            return ToolResult(
                content=(
                    f"{path} finished with exit code {result.exit_code}, but a process it "
                    "started was still running and was killed. A script must not leave "
                    f"processes behind — wait for every helper before it exits.\n{_streams(streams)}"
                ),
                is_error=True,
                streams=streams,
            )
        summary = f"{path} finished with exit code {result.exit_code}.\n{_streams(streams)}"
        # A non-zero exit is a TOOL RESULT, not a run failure (SPEC §5). The
        # traceback is in stderr and the agent gets another iteration.
        return ToolResult(content=summary, is_error=result.exit_code != 0, streams=streams)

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


SCRIPT_ARGS_MAX = 256
SCRIPT_ARG_MAX_CHARS = 4_096
SCRIPT_ARGS_MAX_TOTAL_CHARS = 65_536
"""The caps on a script's command-line arguments. JSON sends a character
in at most 12 bytes, so the arguments stay well under the worker's 1 MiB
request."""


def refuse_oversized_arguments(args: list[str]) -> None:
    """Refuse arguments over the caps: the worker refuses a request over
    1 MiB, and that is no script failure but a run failure."""
    if (
        len(args) > SCRIPT_ARGS_MAX
        or any(len(arg) > SCRIPT_ARG_MAX_CHARS for arg in args)
        or sum(len(arg) for arg in args) > SCRIPT_ARGS_MAX_TOTAL_CHARS
    ):
        raise PathError(
            "arguments_too_large",
            f"A script takes at most {SCRIPT_ARGS_MAX} arguments, each at most "
            f"{SCRIPT_ARG_MAX_CHARS:,} characters and {SCRIPT_ARGS_MAX_TOTAL_CHARS:,} characters in "
            "total. Write large data to a file and give its path.",
        )


def refuse_secret_arguments(
    holds_secret: Callable[[str], bool], path: str, args: list[str]
) -> None:
    """Refuse a script command line that holds a configured key. Redaction
    is not enough: the command line reaches the worker's argv, which any
    script can read, and the worker holds no key (Phase 8B)."""
    if any(holds_secret(text) for text in (path, *args)):
        raise PathError("invalid_name", "A script argument may not hold an API key.")


def _require(arguments: dict, field: str, tool_name: str) -> str:
    value = arguments.get(field)
    if not isinstance(value, str):
        raise _MissingArgument(
            "invalid_name", f"{tool_name} needs a '{field}' argument (a string)."
        )
    return value


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


def _streams(streams: ScriptStreams) -> str:
    """The excerpt of each stream that the model gets: the start of the
    redacted stream, at most SCRIPT_OUTPUT_IN_RESULT characters."""
    parts = []
    if streams.stdout:
        parts.append(f"stdout:\n{streams.stdout[:SCRIPT_OUTPUT_IN_RESULT]}")
    if streams.stderr:
        parts.append(f"stderr:\n{streams.stderr[:SCRIPT_OUTPUT_IN_RESULT]}")
    return "\n".join(parts) if parts else "(no output)"


def redact_stream(text: str, truncated: bool, redact: Callable[[str], str]) -> str:
    """One stream of a script, whole and redacted. The worker's notes are
    split off first, so the stream's own text ends where the worker's
    output cap cut it — the place a cut key is — and the redactor sees that
    end. For a tool result and for a script run's stdout.txt and stderr.txt."""
    body, notes = text, ""
    if body.endswith(ORPHAN_NOTE):
        body, notes = body[: -len(ORPHAN_NOTE)], ORPHAN_NOTE
    if truncated:
        start = body.rfind(TRUNCATION_NOTE_START)
        if start != -1:
            body, notes = body[:start], body[start:] + notes
    return redact(body) + notes
