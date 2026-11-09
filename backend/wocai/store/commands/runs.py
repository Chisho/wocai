"""Run folders and run state — the commands the run orchestrator and
`wocai/api/runs.py` drive (TASK-051 B1). Runs never write the canvas: an
agent's Outputs are derived from its output template and resolve to the
newest succeeded run when the canvas is read (SPEC §5 step 5)."""

from __future__ import annotations

import stat
from pathlib import Path, PurePosixPath
from typing import ClassVar

from pydantic import Field

from wocai.store import confined, transfer_format
from wocai.store.commands.agents import require_agent
from wocai.store.commands.base import FILE_HANDLERS, Command, CommandResult, RunGuard
from wocai.store.mirror import is_temp_path
from wocai.store.paths import PathError, normalize_relpath, resolve_in_project, validate_segment
from wocai.store.runstate import (
    RUN_STATE_FILE,
    RUNTIME_OWNED,
    TERMINAL_STATUSES,
    RunState,
    run_dir,
    runs_dir,
    source_path,
)
from wocai.store.sizes import size_text
from wocai.store.tx import Tx

STAGE_COPY_FILE_MAX_BYTES = transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES
STAGE_COPY_TOTAL_MAX_BYTES = transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES
"""The copy limits of a stage run: the export limits, 256 MiB a file and
1 GiB in all (C9). The planner (`runtime/stage_run.py`) refuses a start with
them; `CopyRunFiles` checks them again."""

# Folded: on NTFS "RUN.LOG" and "run.log" are one file.
_RUNTIME_OWNED_FOLDED = frozenset(name.casefold() for name in RUNTIME_OWNED)


class CreateRunFolder(Command):
    project: str
    agent: str
    run_id: str


class CreateRunsFolders(Command):
    """Make the `runs` folder of each agent in `agents` that has none (SPEC
    §6): a turn in sandbox mode makes each agent's `runs` read-only, and a
    path of the lists must exist. `CreateAgent` makes the folder; an agent
    made by hand or by an old import can lack it. A record, never
    undoable."""

    project: str
    agents: list[str]


class WriteRunState(Command):
    project: str
    agent: str
    run_id: str
    state: RunState


class DeleteRun(Command):
    project: str
    agent: str
    run_id: str
    guard: RunGuard | None = Field(default=None, exclude=True, repr=False)
    """The caller's check that the run is not held. The handler does it under
    the lock, with the exact names: a resume can hold the run while the
    command waits behind a copy."""


class CopyRunFiles(Command):
    """Copy the declared results of the run `source_run` into the folder of
    the stage run `run_id` (Pass 8, design §3). `paths` are paths in the
    folder of `run_id`; each one is copied from the same relative path in
    the folder of `source_run`. The handler runs in a worker thread (P3).
    A record of a run, not an edit: logged, never undoable."""

    in_thread: ClassVar[bool] = True
    project: str
    agent: str
    run_id: str
    source_run: str
    paths: list[str]


def _create_run_folder(tx: Tx, cmd: "CreateRunFolder") -> CommandResult:
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    if not confined.is_dir(tx.root, f"agents/{cmd.agent}"):
        raise PathError("not_found", f"No agent named {cmd.agent!r}")
    relpath = run_dir(cmd.agent, cmd.run_id)
    resolve_in_project(tx.root, relpath)
    if confined.exists(tx.root, relpath):
        raise PathError("name_conflict", f"Run {cmd.run_id!r} already exists")
    tx.mkdir(relpath)
    return CommandResult(changed_paths=[relpath], canvas_changed=True)


def _create_runs_folders(tx: Tx, cmd: "CreateRunsFolders") -> CommandResult:
    made: list[str] = []
    for agent in cmd.agents:
        validate_segment(agent)
        if not confined.is_dir(tx.root, f"agents/{agent}"):
            raise PathError("not_found", f"No agent named {agent!r}")
        relpath = runs_dir(agent)
        resolve_in_project(tx.root, relpath)
        if not confined.exists(tx.root, relpath):
            tx.mkdir(relpath)
            made.append(relpath)
    return CommandResult(changed_paths=made)


def _write_run_state(tx: Tx, cmd: "WriteRunState") -> CommandResult:
    """The store owns run.json's location and serialization, not the runtime.

    The runtime hands over a RunState and never learns that it lands at
    `runs/<id>/run.json` — that is the layout knowledge the store seam exists
    to keep in one place (SPEC §9, the future database swap).
    """
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    relpath = f"{run_dir(cmd.agent, cmd.run_id)}/{RUN_STATE_FILE}"
    resolve_in_project(tx.root, relpath)
    if not confined.is_dir(tx.root, run_dir(cmd.agent, cmd.run_id)):
        raise PathError("not_found", f"Run folder for {cmd.run_id!r} does not exist")
    created = not confined.exists(tx.root, relpath)
    # Tx writes are atomic (tmp + rename): the run monitor polls this file
    # while the run is writing it, and must never read half of one.
    tx.write_text(relpath, cmd.state.model_dump_json(indent=2) + "\n")
    # A run that ends changes what its agent's Outputs resolve to, so the
    # canvas refreshes then — and not on every model call's spend update.
    return CommandResult(
        changed_paths=[relpath],
        canvas_changed=created or cmd.state.status in TERMINAL_STATUSES,
    )


def require_run(root: Path, agent: str, run_id: str) -> None:
    """`agent` and `run_id` are the exact names of a real run folder. NTFS
    also opens it for another case of the agent and for an 8.3 name of the
    run, but a run is held under its exact key, so another spelling would
    pass the check of a held run. A link is not a run."""
    require_agent(root, agent)
    validate_segment(run_id)
    folder = runs_dir(agent)
    folders = confined.listdir(root, folder) if confined.is_dir(root, folder) else []
    if (run_id, "dir") not in folders:
        raise PathError("not_found", f"No run {run_id!r} for agent {agent!r}")


def _delete_run(tx: Tx, cmd: DeleteRun) -> CommandResult:
    """Remove a run. It writes nothing else.

    SPEC §7: run files are not undoable, and "runs are deleted explicitly
    instead" — this is that escape hatch, so it is deliberately NOT itself
    undoable (CR-002 delta G).
    """
    require_run(tx.root, cmd.agent, cmd.run_id)
    if cmd.guard is not None:
        cmd.guard(cmd.agent, cmd.run_id)
    relpath = run_dir(cmd.agent, cmd.run_id)
    tx.rmtree(relpath)
    return CommandResult(changed_paths=[relpath], canvas_changed=True)


def _copy_run_files(tx: Tx, cmd: CopyRunFiles) -> CommandResult:
    """Check every path, then copy. The planner chose the paths, but the
    handler checks each one again (defense in depth): the target is a file
    in the folder of this run and is no record of the run (P4); the source
    is a regular file in the folder of the source run, with no link at any
    component; the limits. A refusal in the checks writes nothing. A path
    given two times is copied one time.

    It runs in a worker thread (`in_thread`): it touches only `tx` and the
    disk through `confined`, never a state of the store."""
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    validate_segment(cmd.source_run)
    if cmd.source_run == cmd.run_id:
        raise PathError("invalid_name", f"Run {cmd.run_id} cannot copy files from itself")
    target_dir = run_dir(cmd.agent, cmd.run_id)
    source_dir = run_dir(cmd.agent, cmd.source_run)
    for folder, run_id in ((target_dir, cmd.run_id), (source_dir, cmd.source_run)):
        resolve_in_project(tx.root, folder)
        if not confined.is_dir(tx.root, folder):
            raise PathError("not_found", f"No run {run_id!r} for agent {cmd.agent!r}")
    source_root = resolve_in_project(tx.root, source_dir)

    planned: dict[str, str] = {}
    total = 0
    for path in cmd.paths:
        target = _copy_target(tx.root, target_dir, cmd.run_id, path)
        if target in planned:
            continue
        source = source_path(cmd.agent, cmd.source_run, cmd.run_id, target)
        size = _copy_source_size(tx.root, source_root, cmd.source_run, source)
        if size > STAGE_COPY_FILE_MAX_BYTES:
            raise PathError(
                "copy_too_large",
                f"{source} is {size_text(size)}, more than 256 MiB, the limit for one copied "
                "file. Run the agent instead.",
            )
        total += size
        planned[target] = source
    if total > STAGE_COPY_TOTAL_MAX_BYTES:
        raise PathError(
            "copy_too_large",
            f"The results to copy are {size_text(total)}, more than 1 GiB. Run the agent instead.",
        )

    copied = 0
    for target, source in planned.items():
        # The stream keeps the limits too: a source that grows after the
        # check stops at the file limit or at what is left of the total.
        try:
            copied += tx.copy_from(
                target,
                source,
                max_bytes=min(STAGE_COPY_FILE_MAX_BYTES, STAGE_COPY_TOTAL_MAX_BYTES - copied),
            )
        except OSError as exc:
            # A full disk names no file. The run's reason must name it.
            raise OSError(exc.errno, f"{source} could not be copied: {exc.strerror}") from exc
    return CommandResult(changed_paths=list(planned), canvas_changed=True)


def _refuse_temp(path: str) -> None:
    """A temp name of the app or of an editor (`mirror.is_temp_path`): an
    in-flight write, never a result. The rule of Save a copy."""
    if is_temp_path(path):
        raise PathError(
            "invalid_name", f"{path} is a temp name. A copy never reads or writes a temp name."
        )


def _copy_target(root: Path, target_dir: str, run_id: str, path: str) -> str:
    """The checked target, read by its parts: a path below the folder of
    this run, not a temp name, not a record of the run at its root (by name,
    and, when the target exists, by its file: an alias such as an 8.3 name
    on a Windows mount, or a hard link, is the record), and not a folder."""
    parts = normalize_relpath(path).parts
    prefix = PurePosixPath(target_dir).parts
    rest = parts[len(prefix):]
    if parts[: len(prefix)] != prefix or not rest:
        raise PathError("out_of_scope", f"{path} is not a file in the folder of run {run_id}")
    if len(rest) == 1 and rest[0].casefold() in _RUNTIME_OWNED_FOLDED:
        raise PathError(
            "out_of_scope",
            f"{path} is a record of run {run_id}. A copy never writes over a record of the run.",
        )
    target = "/".join(parts)
    _refuse_temp(target)
    resolve_in_project(root, target)
    found = confined.lstat(root, target)
    if found is None:
        return target
    if stat.S_ISLNK(found.st_mode):
        raise PathError(
            "path_outside_project",
            f"{target} is a symbolic link; the project store does not follow links",
        )
    if not stat.S_ISREG(found.st_mode):
        raise PathError("name_conflict", f"{target} is a folder or a special file, not a file")
    for name in sorted(RUNTIME_OWNED):
        record = confined.lstat(root, f"{target_dir}/{name}")
        if record is not None and (record.st_dev, record.st_ino) == (found.st_dev, found.st_ino):
            raise PathError(
                "out_of_scope",
                f"{target} is the same file as {name}, a record of run {run_id}. A copy never "
                "writes over a record of the run.",
            )
    return target


def _copy_source_size(root: Path, source_root: Path, source_run: str, source: str) -> int:
    """The size of a source: a regular file in the folder of the source run.
    A link that leaves that folder is refused by the resolve; any other link
    by `confined`, which follows no link at any component."""
    _refuse_temp(source)
    resolved = resolve_in_project(root, source)
    if source_root not in resolved.parents:
        raise PathError("out_of_scope", f"{source} is not in the folder of run {source_run}")
    found = confined.lstat(root, source)
    if found is not None and stat.S_ISLNK(found.st_mode):
        raise PathError(
            "path_outside_project",
            f"{source} is a symbolic link; the project store does not follow links",
        )
    if found is None or not stat.S_ISREG(found.st_mode):
        raise PathError(
            "not_found", f"{source} is gone or is not a regular file. Nothing was copied."
        )
    return found.st_size


FILE_HANDLERS[CreateRunFolder] = _create_run_folder
FILE_HANDLERS[CreateRunsFolders] = _create_runs_folders
FILE_HANDLERS[WriteRunState] = _write_run_state
FILE_HANDLERS[DeleteRun] = _delete_run
FILE_HANDLERS[CopyRunFiles] = _copy_run_files
