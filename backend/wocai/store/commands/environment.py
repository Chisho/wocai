"""Environment logs (Phase 8C): records of what a sync did, like run files —
logged, never undoable, deleted explicitly (SPEC §7)."""

from __future__ import annotations

import re

from wocai.store import confined
from wocai.store.commands.base import FILE_HANDLERS, Command, CommandResult
from wocai.store.layout import ENV_LOGS
from wocai.store.paths import PathError, resolve_in_project
from wocai.store.tx import Tx

LOG_NAME = re.compile(r"^\d{8}-\d{6}(-\d+)?-(sync|update|install)\.log$")
"""`<date>-<time>[-<n>]-<mode>.log`. Group 1 is the `-<n>` that tells two
logs of one second apart; group 2 is the mode."""


class WriteEnvironmentLog(Command):
    project: str
    name: str
    text: str


class DeleteEnvironmentLog(Command):
    project: str
    name: str


def _log_path(name: str) -> str:
    """The name is the whole check: the pattern allows no folder part."""
    if not LOG_NAME.match(name):
        raise PathError("invalid_name", f"{name!r} is not an environment log name")
    return f"{ENV_LOGS}/{name}"


def _write_environment_log(tx: Tx, cmd: WriteEnvironmentLog) -> CommandResult:
    relpath = _log_path(cmd.name)
    resolve_in_project(tx.root, relpath)
    if confined.exists(tx.root, relpath):
        raise PathError("name_conflict", f"{relpath} already exists")
    tx.mkdir(ENV_LOGS)
    tx.write_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


def _delete_environment_log(tx: Tx, cmd: DeleteEnvironmentLog) -> CommandResult:
    relpath = _log_path(cmd.name)
    resolve_in_project(tx.root, relpath)
    if not confined.is_file(tx.root, relpath):
        raise PathError("not_found", f"No log {cmd.name!r}")
    tx.unlink(relpath)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


FILE_HANDLERS[WriteEnvironmentLog] = _write_environment_log
FILE_HANDLERS[DeleteEnvironmentLog] = _delete_environment_log
