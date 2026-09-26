"""Run folders and run state — the commands the run orchestrator and
`wocai/api/runs.py` drive (TASK-051 B1). Runs never write the canvas: an
agent's Outputs are derived from its output template and resolve through
their pin when the canvas is read (SPEC §5 step 5)."""

from __future__ import annotations

from wocai.store import confined
from wocai.store.commands.agents import read_agent_settings
from wocai.store.commands.base import FILE_HANDLERS, Command, CommandResult
from wocai.store.paths import PathError, resolve_in_project, validate_segment
from wocai.store.runstate import RUN_STATE_FILE, TERMINAL_STATUSES, RunState, run_dir
from wocai.store.tx import Tx


class CreateRunFolder(Command):
    project: str
    agent: str
    run_id: str


class WriteRunState(Command):
    project: str
    agent: str
    run_id: str
    state: RunState


class DeleteRun(Command):
    project: str
    agent: str
    run_id: str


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


def _delete_run(tx: Tx, cmd: DeleteRun) -> CommandResult:
    """Remove a run, and unpin every template entry pinned to it (SPEC §2:
    deleting the pinned run unpins the entry) — the template edit lands in
    the same entry.

    SPEC §7: run files are not undoable, and "runs are deleted explicitly
    instead" — this is that escape hatch, so it is deliberately NOT itself
    undoable (CR-002 delta G).
    """
    validate_segment(cmd.agent)
    validate_segment(cmd.run_id)
    relpath = run_dir(cmd.agent, cmd.run_id)
    resolve_in_project(tx.root, relpath)
    if not confined.is_dir(tx.root, relpath):
        raise PathError("not_found", f"No run {cmd.run_id!r} for agent {cmd.agent!r}")
    tx.rmtree(relpath)
    changed = [relpath]
    try:
        settings = read_agent_settings(tx.root, cmd.agent)
    except PathError:
        # An agent.json that does not parse names no pin this code can
        # read; deleting a run must not wait on repairing it.
        settings = None
    if settings is not None and any(entry.pin == cmd.run_id for entry in settings.outputs):
        unpinned = settings.model_copy(
            update={
                "outputs": [
                    entry.model_copy(update={"pin": None}) if entry.pin == cmd.run_id else entry
                    for entry in settings.outputs
                ]
            }
        )
        settings_path = f"agents/{cmd.agent}/agent.json"
        tx.write_text(settings_path, unpinned.model_dump_json(indent=2) + "\n")
        changed.append(settings_path)
    return CommandResult(changed_paths=changed, canvas_changed=True)


FILE_HANDLERS[CreateRunFolder] = _create_run_folder
FILE_HANDLERS[WriteRunState] = _write_run_state
FILE_HANDLERS[DeleteRun] = _delete_run
