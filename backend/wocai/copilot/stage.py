"""One attempt of an agent stage through Copilot CLI (copilot-local design
§8.2).

The run manager gives each stage attempt to `run_copilot_stage`. It saves
the prompt (`stage_prompt`) in the stage's folder of the run folder, gives
the attempt's `StageToolset` to the exchange of the `wocai` command, starts
`copilot -p` through the Copilot runner, and turns how Copilot ended into a
`StageOutcome`.

A stage ends only through the toolset: Copilot runs `wocai finish-stage` or
`wocai fail-stage`, and the exchange of the attempt calls the toolset. The
exchange stops when the attempt ends, so a late call records nothing.
Copilot that ends with neither command fails the stage (`no_result`); it is
never "finished".
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

from pydantic import BaseModel

from wocai.copilot.events import CopilotEvent
from wocai.copilot.runner import CopilotRun, CopilotRunner, copilot_end, run_with_grant
from wocai.copilot.exchange import Grant
from wocai.copilot.open_mode import stage_open
from wocai.copilot.sandbox import STOP_PREFIX, Sandboxed, SandboxRefused
from wocai.store.attempts import AttemptStore
from wocai.store.author import Author
from wocai.store.attempts import SESSION_FILE
from wocai.store.commands import WriteCopilotRecord, WriteFile
from wocai.store.paths import PathError, is_store_owned, resolve_in_project
from wocai.store.runstate import RUNTIME_OWNED, EndedBy, plain_path, run_dir
from wocai.store.store import ProjectStore, hidden_note
from wocai.tooltypes import ToolCall, ToolResult, ToolSpec

LAST_MESSAGE_CAP = 300
"""The characters of Copilot's last message that a `no_result` reason quotes."""

class Deliverable(BaseModel):
    """One entry of the agent's output template, as the agent sees it."""

    name: str
    description: str = ""


class Manifest(BaseModel):
    """What this stage can reach, as PATHS, and what the agent delivers.

    SPEC §5: "a manifest of input/upstream files and prior-stage outputs
    (paths, not inlined content)". Every path is absolute, as Copilot's file
    tools and its shell take it. Copilot reads what it decides it needs.
    """

    workspace: str = ""
    """The agent's workspace: Copilot's working folder."""
    deliverables: tuple[Deliverable, ...] = ()
    inputs: tuple[str, ...] = ()
    upstream: tuple[str, ...] = ()
    prior_outputs: tuple[str, ...] = ()
    run_files: tuple[str, ...] = ()
    run_files_cut: bool = False
    """True when `run_files` stopped at the listing cap: the section says so
    rather than passing a partial list off as the whole folder."""
    run_files_hidden: int = 0
    """Names each list leaves out because the app cannot use them (SPEC
    §12); its section says how many."""
    workspace_files: tuple[str, ...] = ()
    workspace_hidden: int = 0
    stage_scripts: tuple[str, ...] = ()
    stage_scripts_hidden: int = 0
    stage_run: bool = False
    """True in a stage run (Pass 8): only this stage runs, and the prompt
    says so."""
    prior_source: str | None = None
    """In a stage run, the run that `prior_outputs` were copied from; None
    for the first stage and in a full run."""


class PreviousAttempt(BaseModel):
    """How the attempt before this one ended: what a resumed stage is told
    (BUG-033). Without it each attempt starts with no knowledge of the files
    that the last one left, and does the work again."""

    attempt: int
    ended_by: EndedBy | None
    """None when the backend stopped during the attempt: nothing ended it."""
    reason: str | None


_ENDED: dict[str, str] = {
    "finish_stage": "the agent ran wocai finish-stage",
    "fail_stage": "the agent ran wocai fail-stage",
    "no_result": "Copilot ended without wocai finish-stage or wocai fail-stage",
    "copilot_error": "Copilot CLI did not start or exited with an error",
    "time_limit": "the stage passed its time limit",
    "internal_error": "Wocai hit an internal error",
    "cancelled": "the run was cancelled",
}


def ended_words(ended_by: EndedBy | None) -> str:
    """How a stage attempt ended, in words, for the prompt and the report."""
    return _ENDED[ended_by] if ended_by else "the backend stopped during the attempt"


# -- the toolset of a stage -------------------------------------------------

STAGE_TOOL_SPECS: list[ToolSpec] = [
    ToolSpec(
        name="finish_stage",
        description=(
            "End this stage as done. 'outputs' names the files that this stage made, each in "
            "this run's folder; each file must be on disk already. A stage that made no file "
            "gives none. "
            "'report' is your account of what you did and why: it becomes this stage's "
            "section of the run report, so write what actually happened, also what went "
            "wrong on the way."
        ),
        parameters={
            "type": "object",
            "properties": {
                "outputs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "A file that this stage made, in the run folder.",
                },
                "report": {"type": "string", "description": "What you did and why."},
            },
            "required": ["report"],
        },
    ),
    ToolSpec(
        name="fail_stage",
        description=(
            "End this stage as failed, only after you tried to recover. 'tried' is what you "
            "did; 'needed' is what would let this stage succeed. A person reads both first."
        ),
        parameters={
            "type": "object",
            "properties": {
                "tried": {"type": "string", "description": "What you tried."},
                "needed": {"type": "string", "description": "What would let the stage succeed."},
            },
            "required": ["tried", "needed"],
        },
    ),
]


class StageResult(BaseModel):
    """The one result that a stage attempt records."""

    status: Literal["finished", "failed"]
    outputs: list[str]
    """Project-relative paths, in the run folder."""
    report: str
    reason: str | None = None
    """For a failed stage: what it tried and what it needs."""


def _error(message: str) -> ToolResult:
    return ToolResult(content=message, is_error=True)


class StageToolset:
    """The two tools of one stage attempt, `finish_stage` and `fail_stage`.

    Each call that is not correct gives a ToolResult with `is_error=True`
    and a message that tells how to correct it: the `wocai` command prints
    it, and Copilot can try again. The first correct call records the
    `result`; a call after it is refused. The toolset writes nothing and
    takes no lock: the run manager writes the result when the attempt ends.
    """

    def __init__(self, *, store: ProjectStore, project: str, agent: str, run_id: str) -> None:
        self._store = store
        self._project = project
        self._run_rel = run_dir(agent, run_id)
        self.result: StageResult | None = None

    def specs(self) -> list[ToolSpec]:
        return STAGE_TOOL_SPECS

    async def dispatch(self, call: ToolCall) -> ToolResult:
        handler = {"finish_stage": self._finish, "fail_stage": self._fail}.get(call.name)
        if handler is None:
            return _error(f"There is no tool called {call.name!r}. The tools are: fail_stage, finish_stage.")
        if self.result is not None:
            return _error("The stage already has a result.")
        try:
            return handler(call.arguments)
        except PathError as exc:
            return _error(exc.message)

    def _finish(self, arguments: dict) -> ToolResult:
        # No `outputs` is no file: the command sends nothing for an option
        # that is not given.
        outputs = arguments.get("outputs", [])
        report = arguments.get("report")
        if not isinstance(outputs, list) or not all(isinstance(item, str) for item in outputs):
            return _error("finish_stage's 'outputs' must be a list of file paths.")
        if not isinstance(report, str) or not report.strip():
            return _error(
                "finish_stage needs a 'report': what you did and why. It becomes this stage's "
                "section of the run report."
            )
        paths = [self._output_path(item) for item in outputs]
        self.result = StageResult(status="finished", outputs=paths, report=report)
        return ToolResult(
            content="The stage is finished. Wocai keeps the outputs and the report. Stop now."
        )

    def _fail(self, arguments: dict) -> ToolResult:
        texts = {}
        for field in ("tried", "needed"):
            value = arguments.get(field)
            if not isinstance(value, str) or not value.strip():
                return _error(f"fail_stage needs a '{field}' text.")
            texts[field] = value
        account = f"Tried: {texts['tried']}\nNeeded: {texts['needed']}"
        self.result = StageResult(status="failed", outputs=[], report=account, reason=account)
        return ToolResult(content="The stage is failed. Wocai keeps what you tried and what is needed. Stop now.")

    def _run_folder(self) -> Path:
        return self._store.project_root(self._project) / self._run_rel

    def _output_path(self, text: str) -> str:
        """The project-relative path of one declared output, or a PathError
        whose message tells what to do. An absolute path must be in the
        project; either form must end in the run folder, as the path
        resolves, not only as it is spelled."""
        root = self._store.project_root(self._project)
        outside = PathError(
            "out_of_scope",
            f"{text} is not in this run's folder. The outputs of a stage are in "
            f"{self._run_folder()}. Put the file there, then run wocai finish-stage again.",
        )
        spelled = PureWindowsPath(text)
        if spelled.drive.startswith(("\\\\", "//")):
            # A UNC or device path. The app is not sandboxed, and a disk call
            # on it leaves the computer or opens a pipe (BUG-055).
            raise outside
        if spelled.is_absolute():
            # Compared as text, so no disk call follows a path outside the
            # project; the checks below resolve the path in the project.
            relpath = None
            for base in (PureWindowsPath(root), PureWindowsPath(root.resolve())):
                if spelled.is_relative_to(base):
                    relpath = spelled.relative_to(base).as_posix()
                    break
            if relpath is None:
                raise outside
        else:
            relpath = text.replace("\\", "/")
        relpath = plain_path(relpath)
        if ".." in PurePosixPath(relpath).parts or not relpath.startswith(f"{self._run_rel}/"):
            raise outside
        if resolve_in_project(root, self._run_rel) not in resolve_in_project(root, relpath).parents:
            raise outside
        if not self._store.file_exists(self._project, relpath):
            raise PathError(
                "not_found",
                f"You named {text} as an output, but it is not on disk. Write it first, then "
                "run wocai finish-stage again.",
            )
        return relpath


# -- the prompt -------------------------------------------------------------

WORKING_AGREEMENT = """\
- Your working folder is your workspace. Your workspace stays between runs;
  the run folder is the record of this run.
- You can read the files named under "What you can reach". Write only in your
  workspace and in your run folder. Do not change canvas.json, agent.json or
  the history folder of the project.
- Write each file with your own file tool, in UTF-8. Do not write a file with
  PowerShell `>` or `Out-File`: Windows PowerShell 5.1 writes UTF-16 with
  them, and other programs cannot read that file.
- Run Python as `python`: it is the Python of Wocai. If a script crashes, read
  the traceback, fix the script and run it again. That is expected, not a
  failure.
- Do not run pip, and do not install, upgrade or remove a Python package:
  Wocai itself runs in this Python. If a package that you need is missing,
  end the stage with wocai fail-stage and name the package.
- The scripts attached to this stage are read-only. To change one, copy it
  into your workspace and change the copy.
- The files of failed attempts stay on disk on purpose. Do not delete them.
- If a file that you need does not exist, do not make it up. Say what is
  missing and which earlier stage or agent makes it, with wocai fail-stage.
- Give a JSON value or a long text to the `wocai` command through a file:
  `--option "@file"`. Put double quotes around each value that starts with @:
  PowerShell reads @ at the start of a word as its own operator.
- When everything under the rules' "Done when" is true, end the stage at
  once. Do not do again a check that passed, and do not make again a result
  that is on disk.\
"""

SANDBOX_AGREEMENT = """\
- Put temporary files in $env:TEMP. A script has no internet, no local
  network, no git and no node: a script that needs one of them fails, and
  that is a result to report. Ignore the PowerShell line
  "InitializeDefaultDrives ... failed" at the start of each shell command.\
"""
"""The lines that sandbox mode adds to the working agreement (SPEC §5)."""

HOW_TO_FINISH = """\
End the stage with one of the two commands below. Run the command in your
shell. A command that succeeds prints a short confirmation and exits with
code 0. A command that refuses prints why and exits with code 1: correct
the cause and run it again.

1. The stage is done. Write your report (what you did and why, also what
   went wrong on the way) in UTF-8 to {report_file} with your file tool.
   Then run:

       wocai finish-stage --outputs "<path>" --outputs "<path>" --report "@{report_file}"

   Give one --outputs for each file that this stage made; give none when the
   stage made no file. Each file must be in the run folder. The report becomes this stage's section of the run
   report, which a person reads.

2. You cannot continue. Run:

       wocai fail-stage --tried "<what you tried>" --needed "<what would let the stage succeed>"

   For a long text, write it to a file and give "@<file>" in place of the
   text.

Do not stop before one of the two commands succeeded.\
"""


def _list(paths: tuple[str, ...], hidden: int = 0) -> str:
    """One path a line; a last line counts the names the list leaves out
    (SPEC §12)."""
    lines = [f"- {path}" for path in paths]
    if hidden:
        lines.append(f"- ({hidden_note(hidden)})")
    return "\n".join(lines) or "- (none)"


def _reach(manifest: Manifest) -> str:
    prior = (
        f"Made by the earlier stages (copied from run {manifest.prior_source})"
        if manifest.prior_source is not None
        else "Made by the earlier stages of this run"
    )
    run_files = _list(manifest.run_files, manifest.run_files_hidden)
    if manifest.run_files_cut:
        run_files += "\n- (the list stops here; there is more in the folder)"
    sections = [
        ("Files wired into this run", _list(manifest.inputs)),
        ("Outputs of upstream runs", _list(manifest.upstream)),
        (prior, _list(manifest.prior_outputs)),
        ("Already in this run's folder", run_files),
        ("In your workspace", _list(manifest.workspace_files, manifest.workspace_hidden)),
        ("Scripts attached to this stage", _list(manifest.stage_scripts, manifest.stage_scripts_hidden)),
    ]
    return "\n\n".join(f"### {title}\n\n{listed}" for title, listed in sections)


def _deliverables(deliverables: tuple[Deliverable, ...], run_folder: str) -> str:
    """The output template, as the files that the run folder must hold. An
    Output shows the file of that name in the run's folder, so the name is
    the contract."""
    if not deliverables:
        return "- (none declared)"
    listed = "\n".join(
        f"- {os.path.join(run_folder, *item.name.split('/'))}"
        + (f" — {item.description}" if item.description else "")
        for item in deliverables
    )
    return (
        f"{listed}\n\nWrite each one at exactly that path, in the stage whose rules make it, "
        "and name it in that stage's wocai finish-stage."
    )


def _stage_run(source: str | None) -> str:
    """The line that tells a stage that it runs alone (Pass 8)."""
    line = "This is a stage run: only this stage runs, and the later stages do not run in this run."
    if source is None:
        return f"{line} This is the first stage, so there are no earlier results."
    return f"{line} The results of the earlier stages were copied from run {source} into your run folder."


def _resume(previous: PreviousAttempt) -> str:
    """The facts a resumed stage starts from, and what to do with them."""
    return (
        f"This is attempt {previous.attempt + 1} at this stage. Attempt {previous.attempt} "
        f"ended because {ended_words(previous.ended_by)} "
        f"(ended_by: {previous.ended_by or 'none, interrupted'}). Its message: "
        f"{previous.reason or 'none was recorded'}\n\n"
        "Every file that the earlier attempts wrote is still on disk: the lists above show "
        "them, and this stage's sections in run-report.md of the run folder tell what each "
        "attempt did. Look at what exists before you do any work again. Keep a result that "
        "is there and correct, and continue from where the last attempt stopped. If the "
        "rules' \"Done when\" is already true, check it one time and run wocai finish-stage."
    )


def attempt_suffix(attempt: int) -> str:
    """What the files of one attempt add to their names: nothing for the
    first attempt, `-<attempt>` for a later one, so the files of each
    attempt stay."""
    return "" if attempt <= 1 else f"-{attempt}"


def stage_prompt(
    *,
    soul: str,
    rules: str,
    agent: str,
    stage_folder: str,
    position: tuple[int, int],
    run_folder: str,
    manifest: Manifest,
    previous: PreviousAttempt | None,
    attempt: int,
    sandbox: bool,
) -> str:
    """The prompt file of one stage attempt, as Markdown. `sandbox` adds the
    lines of sandbox mode to the working agreement (`SANDBOX_AGREEMENT`).

    It has no file content other than `soul` and `rules`, which are the
    instructions, not data. All else is a path that Copilot reads when it
    needs it, so a large input cannot fill the context before the work
    starts. `run_folder` and the manifest's paths are absolute. The resume
    facts and the way to finish come last: they are what to act on. The
    report draft has the suffix of the attempt (`attempt_suffix`), so a
    later attempt does not write over the draft of an earlier one.
    """
    index, total = position
    parts = [
        f"# Stage {stage_folder} of agent {agent}",
        f"You are {agent}, an agent in Wocai. You run stage {index} of {total} of your "
        f"workflow: {stage_folder}. Do the job of this stage, then end it with wocai "
        "finish-stage or wocai fail-stage (see \"How to finish\").",
        "## Who you are",
        soul.strip() or "(soul.md is empty)",
        "## The rules of this stage",
        "These rules are the job.",
        rules.strip() or "(rules.md is empty)",
        "## Your folders",
        f"- Run folder: {run_folder}\n- Workspace (your working folder): {manifest.workspace or '(not given)'}",
        *([_stage_run(manifest.prior_source)] if manifest.stage_run else []),
        "## What you can reach",
        _reach(manifest),
        "## What you deliver (your output template)",
        _deliverables(manifest.deliverables, run_folder),
        "## How to work",
        f"{WORKING_AGREEMENT}\n{SANDBOX_AGREEMENT}" if sandbox else WORKING_AGREEMENT,
        *(["## The attempt before this one", _resume(previous)] if previous is not None else []),
        "## How to finish",
        HOW_TO_FINISH.format(
            report_file=os.path.join(run_folder, stage_folder, f"report{attempt_suffix(attempt)}.md")
        ),
    ]
    return "\n\n".join(parts) + "\n"


# -- one attempt ------------------------------------------------------------


SandboxState = Literal["on", "off", "not measured"]


class StageOutcome(BaseModel):
    """How one stage attempt ended."""

    status: Literal["finished", "failed"]
    ended_by: EndedBy
    outputs: list[str] = []
    report: str | None = None
    reason: str | None = None
    session_file: str | None = None
    """The Copilot session of the attempt, relative to the run folder; None
    when Copilot wrote none."""
    sandbox: SandboxState = "not measured"
    """What the attempt observed of the sandbox (`sandbox_state`), for the
    line `Sandbox: …` of its report section."""
    copilot_version: str | None = None
    """The version of Copilot CLI that stop 1 checked; None in mode off and
    when Copilot did not start."""



def sandbox_state(sandbox: bool, ran: CopilotRun | None) -> SandboxState:
    """"off" in mode off; "on" when the stops read a policy of the session
    and it was Wocai's; else "not measured" (SPEC §5: `on` comes from what
    the stops observed, not from the config)."""
    if not sandbox:
        return "off"
    return "on" if ran is not None and ran.sandbox_seen else "not measured"


def record_name(name: str, suffix: str) -> str:
    """The name of a sandbox record in the stage folder: `sandbox-<name>`,
    with the attempt's suffix before the extension (`sandbox-<stem>-2.json`
    for attempt 2), as the session file has it."""
    stem, dot, extension = name.rpartition(".")
    if not dot:
        return f"sandbox-{name}{suffix}"
    return f"sandbox-{stem}{suffix}.{extension}"


def _failed(ended_by: EndedBy, reason: str, session_file: str | None) -> StageOutcome:
    return StageOutcome(status="failed", ended_by=ended_by, reason=reason, session_file=session_file)


def _outcome(
    result: StageResult | None,
    ran: CopilotRun | None,
    unavailable: str | None,
    time_limit_s: int,
    session_file: str | None,
) -> StageOutcome:
    """The end of an attempt: a sandbox stop first, so a recorded
    `finish-stage` cannot hide it (SPEC §5); then the toolset's result;
    else why Copilot ended without one."""
    if ran is not None and ran.sandbox_stop is not None:
        return _failed("copilot_error", ran.sandbox_stop, session_file)
    if result is not None:
        return StageOutcome(
            status=result.status,
            ended_by="finish_stage" if result.status == "finished" else "fail_stage",
            outputs=result.outputs,
            report=result.report,
            reason=result.reason,
            session_file=session_file,
        )
    ended = copilot_end(ran, unavailable, time_limit_s, "stage")
    if not isinstance(ended, CopilotRun):
        return _failed(*ended, session_file)
    last = ended.final or ended.last_message
    if last is None:
        said = "It gave no message."
    else:
        quoted = last if len(last) <= LAST_MESSAGE_CAP else f"{last[:LAST_MESSAGE_CAP]}…"
        said = f"Its last message: «{quoted}»"
    return _failed("no_result", f"Copilot ended without `wocai finish-stage`. {said}", session_file)


def _folder_exists(store: ProjectStore, project: str, folder: str) -> bool:
    try:
        store.list_dir(project, folder)
    except PathError:
        return False
    return True


ATTEMPT_RECORDS = ("prompt", "copilot-session", "report")
"""The records of one attempt in its stage folder: `<name>.md`, and
`<name>-<n>.md` for attempt n from 2 on (`attempt_suffix`)."""


def _stage_lists(
    store: ProjectStore,
    project: str,
    *,
    workspace: str,
    run_rel: str,
    stage: str,
    attempt: int,
    scripts: str | None,
    reach: list[str],
    finished: list[str],
    produced: list[str],
) -> Sandboxed:
    """The lists of one attempt in sandbox mode (SPEC §5): the workspace and
    the run folder are read-write. Read-only, also inside the run folder:
    the stage's scripts folder and the folder of each `finished` stage; and,
    as files (`Sandboxed.files`: regular files with one name), each input
    and upstream output (not its folder), each output of an earlier stage
    and each copy of a stage run (`produced`), the run's records that the
    runtime writes, the prompt of this attempt and the records of the older
    attempts of this stage (those that exist). The workspace, its agent
    folder, `agents` and the project folder must hold no file that Copilot
    reads as its own settings (`Sandboxed.clean`). `run_with_grant` adds the fixed roots and the
    attempt's own folders, and checks every path. Raises SandboxRefused for
    an input that names a file of the store (`canvas.json`, `history`,
    `assistant`) or an `agent.json`: the stage has no access to them."""
    root = store.project_root(project)
    for path in dict.fromkeys(reach):
        _refuse_owned_input(root, path)
    older = [
        f"{run_rel}/{stage}/{name}{attempt_suffix(number)}.md"
        for number in range(1, attempt)
        for name in ATTEMPT_RECORDS
    ]
    if attempt > 1 and _folder_exists(store, project, f"{run_rel}/{stage}"):
        # The sandbox records of the older attempts (`record_name`).
        older += [
            path.removesuffix("/")
            for path in store.list_dir(project, f"{run_rel}/{stage}").paths
            if PurePosixPath(path.removesuffix("/")).name.startswith("sandbox-")
        ]
    files = [
        *dict.fromkeys([*reach, *produced]),
        *(f"{run_rel}/{name}" for name in sorted(RUNTIME_OWNED)),
        f"{run_rel}/{stage}/prompt{attempt_suffix(attempt)}.md",
        *(path for path in older if store.file_exists(project, path)),
    ]
    readonly = [
        *([scripts] if scripts else []),
        *(f"{run_rel}/{folder}" for folder in finished if folder != stage),
    ]
    agent_folder = workspace.removesuffix("/workspace")
    return Sandboxed(
        project=root,
        readwrite=(workspace, run_rel),
        readonly=tuple(readonly),
        files=tuple(files),
        clean=(workspace, agent_folder, "agents", "."),
    )


def _refuse_owned_input(root: Path, path: str) -> None:
    """Raise SandboxRefused when `path`, as it resolves, is a file of the
    store or an agent's `agent.json`. As it resolves: an 8.3 short name or
    a case variant is the same file."""
    try:
        resolved = resolve_in_project(root, path).relative_to(root.resolve()).as_posix()
    except PathError as exc:
        raise SandboxRefused(f"{STOP_PREFIX}the input {path} is refused: {exc.message}") from exc
    parts = PurePosixPath(resolved).parts
    if is_store_owned(resolved) or (
        len(parts) == 3 and parts[0].casefold() == "agents" and parts[2].casefold() == "agent.json"
    ):
        raise SandboxRefused(f"{STOP_PREFIX}the input {path} is a file that Wocai owns, not an input.")


async def run_copilot_stage(
    *,
    runner: CopilotRunner,
    attempts: AttemptStore,
    store: ProjectStore,
    project: str,
    agent: str,
    run_id: str,
    stage: str,
    attempt: int,
    reach: list[str],
    finished: list[str],
    produced: list[str],
    prompt: str,
    model: str | None,
    time_limit_s: int,
    author: Author,
    on_event: Callable[[CopilotEvent], Awaitable[None]],
) -> StageOutcome:
    """Run one attempt of `stage`, and say how it ended.

    `reach` is the project-relative inputs and upstream outputs of the run,
    `finished` the folders of the run's finished stages, and `produced` the
    outputs of the earlier stages (and the copies of a stage run). Copilot runs
    in the mode of the runner (`CopilotRunner.sandbox`): with the lists of
    `_stage_lists`, or in mode off with the folders of `stage_open`.
    The prompt is saved as `<stage>/prompt.md` in the run folder, and
    Copilot's session as `<stage>/copilot-session.md`; a later attempt adds
    `-<attempt>` to each name, so the files of each attempt stay. Writes go
    through the store, with `author` (the run). A cancel raises
    CancelledError after Copilot's process tree ended; the exchange of the
    attempt stops in every case.
    """
    root = store.project_root(project)
    run_rel = run_dir(agent, run_id)
    workspace = f"agents/{agent}/workspace"
    suffix = attempt_suffix(attempt)
    prompt_rel = f"{run_rel}/{stage}/prompt{suffix}.md"
    session_rel = f"{stage}/copilot-session{suffix}.md"
    await store.apply(WriteFile(project=project, path=prompt_rel, text=prompt), author)
    if not _folder_exists(store, project, workspace):
        # Copilot's working folder. Without it Copilot cannot start, and
        # Windows says only "[WinError 267]": the missing folder is named.
        return _failed(
            "copilot_error",
            f"The workspace folder of agent {agent} is missing: {root / workspace}. Copilot "
            "cannot start without its working folder. Make the folder again (an empty folder "
            "is enough), then resume the run.",
            None,
        )
    scripts_rel = f"agents/{agent}/workflow/{stage}/scripts"
    scripts = scripts_rel if _folder_exists(store, project, scripts_rel) else None
    toolset = StageToolset(store=store, project=project, agent=agent, run_id=run_id)
    try:
        mode = (
            _stage_lists(
                store, project, workspace=workspace, run_rel=run_rel, stage=stage, attempt=attempt,
                scripts=scripts, reach=reach, finished=finished, produced=produced,
            )
            if runner.sandbox
            else stage_open(root, agent, run_rel, [workspace, run_rel, *([scripts] if scripts else [])], scripts, reach)
        )
    except SandboxRefused as exc:
        return _failed("copilot_error", str(exc), None)
    ran, unavailable = await run_with_grant(
        runner,
        attempts,
        Grant(project=project, author=author, toolset=toolset),
        cwd=root / workspace,
        prompt_file=root / prompt_rel,
        model=model,
        mode=mode,
        share_file=root / run_rel / session_rel,
        time_limit_s=time_limit_s,
        on_event=on_event,
    )
    if ran is not None:
        # Sandbox mode: the records of the attempt folder, as records of
        # the run (SPEC §5, "The trail").
        for name, data in ran.records:
            path = f"{run_rel}/{session_rel}" if name == SESSION_FILE else f"{run_rel}/{stage}/{record_name(name, suffix)}"
            await store.apply(
                WriteCopilotRecord(project=project, path=path, text=data.decode("utf-8", errors="replace")), author
            )
    session = session_rel if store.file_exists(project, f"{run_rel}/{session_rel}") else None
    outcome = _outcome(toolset.result, ran, unavailable, time_limit_s, session)
    return outcome.model_copy(
        update={
            "sandbox": sandbox_state(runner.sandbox, ran),
            "copilot_version": None if ran is None else ran.copilot_version,
        }
    )
