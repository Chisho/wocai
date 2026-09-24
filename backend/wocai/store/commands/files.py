"""Project lifecycle and plain file writes — the commands behind
`wocai/api/projects.py` and `wocai/api/files.py` (TASK-051 B1), plus the two
commands that write the Assistant's own trail (`assistant/`)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from pydantic import BaseModel, ValidationError

from wocai.store.canvas import Canvas, Node, Position, new_id
from wocai.store.commands.base import (
    CANVAS_HANDLERS,
    FILE_HANDLERS,
    PROJECT_HANDLERS,
    Command,
    CommandResult,
    shapes_the_canvas,
)
from wocai.store.history import sha256
from wocai.store.paths import (
    PathError,
    assert_writable,
    resolve_in_project,
    slugify,
    validate_project_id,
    validate_segment,
)
from wocai.store.scaffold import scaffold_project
from wocai.store.transcript import (
    ASSISTANT_DIR,
    ASSISTANT_LOG,
    TRANSCRIPT_JSONL,
    TRANSCRIPT_MD,
    TurnRecord,
    turn_section,
)
from wocai.store.tx import Tx


class CreateProject(Command):
    name: str

    def locked_projects(self) -> tuple[str, ...]:
        return (slugify(self.name),)


class RenameProject(Command):
    project: str
    name: str

    def locked_projects(self) -> tuple[str, ...]:
        # Both ends of the rename: another command must not be mid-transaction
        # on either the folder being moved or the name being moved onto.
        return (self.project, slugify(self.name))


class DeleteProject(Command):
    project: str


def _create_project(projects_root: Path, cmd: CreateProject) -> CommandResult:
    slug = slugify(cmd.name)
    root = projects_root / slug
    if root.exists():
        raise PathError("name_conflict", f"A project named {slug!r} already exists")
    scaffold_project(root)
    return CommandResult(project_id=slug)


def _rename_project(projects_root: Path, cmd: RenameProject) -> CommandResult:
    old = projects_root / validate_project_id(cmd.project)
    if not old.is_dir():
        raise PathError("not_found", f"No project named {cmd.project!r}")
    slug = slugify(cmd.name)
    new = projects_root / slug
    if new.exists() and new != old:
        raise PathError("name_conflict", f"A project named {slug!r} already exists")
    os.replace(old, new)
    return CommandResult(project_id=slug)


def _delete_project(projects_root: Path, cmd: DeleteProject) -> CommandResult:
    root = projects_root / validate_project_id(cmd.project)
    if not root.is_dir():
        raise PathError("not_found", f"No project named {cmd.project!r}")
    shutil.rmtree(root)
    return CommandResult(project_id=cmd.project)


PROJECT_HANDLERS[CreateProject] = _create_project
PROJECT_HANDLERS[RenameProject] = _rename_project
PROJECT_HANDLERS[DeleteProject] = _delete_project


class ImportedFile(BaseModel):
    name: str
    content: bytes


class ImportFiles(Command):
    project: str
    files: list[ImportedFile]
    position: Position


class WriteFile(Command):
    project: str
    path: str
    text: str
    base_sha: str | None = None
    """The sha256 of the bytes the editor loaded (`GET /file`'s `sha`), for
    the stale-save guard (SPEC §4, §12). `None` keeps today's behavior — the
    Assistant's and the runtime's writes never send it (D8a)."""


class DeleteFile(Command):
    project: str
    path: str


class AppendFile(Command):
    project: str
    path: str
    text: str


class AppendAssistantLog(Command):
    project: str
    text: str


class RecordAssistantTurn(Command):
    project: str
    record: TurnRecord


def _unique_name(folder: Path, name: str) -> str:
    """files/report.md, then report-1.md, report-2.md … on collision."""
    candidate = Path(name)
    stem, suffix = candidate.stem, candidate.suffix
    attempt, result = 0, name
    while (folder / result).exists():
        attempt += 1
        result = f"{stem}-{attempt}{suffix}"
    return result


def _import_files(tx: Tx, canvas: Canvas, cmd: ImportFiles) -> CommandResult:
    files_dir = tx.root / "files"
    changed: list[str] = []
    for offset, item in enumerate(cmd.files):
        validate_segment(item.name)
        name = _unique_name(files_dir, item.name)
        relpath = f"files/{name}"
        if not files_dir.is_dir():
            # Tx would recreate files/ on the way to the write. A scaffold
            # folder that vanished mid-request is reported, not repaired.
            raise PathError("not_found", f"{relpath!r}: the files/ folder is missing")
        tx.write_bytes(relpath, item.content)
        canvas.nodes.append(
            Node(
                id=new_id("n"),
                type="input",
                path=relpath,
                # Fan out so a multi-file drop does not stack nodes on one point.
                position=Position(x=cmd.position.x, y=cmd.position.y + offset * 90),
            )
        )
        changed.append(relpath)
    return CommandResult(changed_paths=changed)


def _write_file(tx: Tx, cmd: WriteFile) -> CommandResult:
    assert_writable(tx.root, cmd.path)
    target = resolve_in_project(tx.root, cmd.path)
    # Checked here, not left to the filesystem: the errno differs by platform
    # (EISDIR on Linux, EACCES on Windows), so relying on it makes the API
    # answer this question differently depending on where the server runs.
    if target.is_dir():
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    if cmd.base_sha is not None:
        # The stale-save guard (D8a): checked here, under the project lock,
        # so a write racing a disk edit or another save cannot slip between
        # this check and the write below. A vanished file has no sha to match.
        current_sha = sha256(target.read_bytes()) if target.is_file() else None
        if current_sha != cmd.base_sha:
            raise PathError(
                "write_conflict",
                f"{cmd.path!r} changed on disk since it was loaded",
                detail=json.dumps({"path": cmd.path, "current_sha": current_sha}),
            )
    created = not target.exists()
    tx.write_text(cmd.path, cmd.text)
    return CommandResult(
        changed_paths=[cmd.path], canvas_changed=created or shapes_the_canvas(cmd.path)
    )


def _delete_file(tx: Tx, cmd: DeleteFile) -> CommandResult:
    assert_writable(tx.root, cmd.path)
    target = resolve_in_project(tx.root, cmd.path)
    if not target.is_file():
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    tx.unlink(cmd.path)
    return CommandResult(changed_paths=[cmd.path], canvas_changed=True)


def _append_file(tx: Tx, cmd: "AppendFile") -> CommandResult:
    assert_writable(tx.root, cmd.path)
    target = resolve_in_project(tx.root, cmd.path)
    if target.is_dir():
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    created = not target.exists()
    # Tx.append_text writes the caller's own "\n" literally: a run.log
    # written in the container and read on a Windows host must be one file,
    # not one whose line endings depend on where the backend ran.
    tx.append_text(cmd.path, cmd.text)
    return CommandResult(changed_paths=[cmd.path], canvas_changed=created)


def _append_assistant_log(tx: Tx, cmd: "AppendAssistantLog") -> CommandResult:
    """The Assistant's loop trail. assistant/ is store-owned, so this does
    not go through assert_writable — it is one of the two commands that may
    write there, the way _write_run_state writes run.json."""
    relpath = f"{ASSISTANT_DIR}/{ASSISTANT_LOG}"
    tx.append_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


def _record_assistant_turn(tx: Tx, cmd: "RecordAssistantTurn") -> CommandResult:
    """One turn's line: a JSONL line for the app, always — a `running` line
    at the turn's start and its terminal line when it lands, the same
    turn_id, last line wins (the `read_run` rule applied to turns). The
    Markdown section is the turn's finished ACCOUNT, so it is written only
    once, when the record reaches a terminal status; the section number is
    the count of distinct turns already told that way, plus one — a running
    line contributes nothing to the count and gets no section of its own."""
    folder = resolve_in_project(tx.root, ASSISTANT_DIR)
    jsonl = folder / TRANSCRIPT_JSONL
    changed = [f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}"]
    if cmd.record.status != "running":
        terminal_ids: set[str] = set()
        if jsonl.is_file():
            for line in jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    parsed = TurnRecord.model_validate_json(line)
                except ValidationError:
                    continue
                if parsed.status != "running":
                    terminal_ids.add(parsed.turn_id)
        number = len(terminal_ids) + 1
        md = folder / TRANSCRIPT_MD
        header = "" if md.is_file() else f"# Assistant transcript — {cmd.project}\n\n"
        tx.append_text(f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}", header + turn_section(cmd.record, number) + "\n")
        changed.append(f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}")
    tx.append_text(f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}", cmd.record.model_dump_json() + "\n")
    return CommandResult(changed_paths=changed, canvas_changed=False)


CANVAS_HANDLERS[ImportFiles] = _import_files

FILE_HANDLERS[WriteFile] = _write_file
FILE_HANDLERS[DeleteFile] = _delete_file
FILE_HANDLERS[AppendFile] = _append_file
FILE_HANDLERS[AppendAssistantLog] = _append_assistant_log
FILE_HANDLERS[RecordAssistantTurn] = _record_assistant_turn
