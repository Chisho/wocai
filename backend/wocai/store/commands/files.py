"""Project lifecycle and plain file writes — the commands behind
`wocai/api/projects.py` and `wocai/api/files.py` (TASK-051 B1), plus the two
commands that write the Assistant's own trail (`assistant/`)."""

from __future__ import annotations

import errno
import itertools
import json
import os
import re
import shutil
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import ClassVar, Iterator

from pydantic import BaseModel, Field, field_validator

from wocai.store import confined
from wocai.store.canvas import Canvas, Node, Position, new_id
from wocai.store.commands.base import (
    CANVAS_HANDLERS,
    FILE_HANDLERS,
    PROJECT_HANDLERS,
    Command,
    CommandResult,
    ProjectGuard,
    shapes_the_canvas,
)
from wocai.store.history import sha256
from wocai.store.layout import WORKFLOW_DIR
from wocai.store.mirror import is_temp_path
from wocai.store.paths import (
    MAX_PROJECT_ID_LENGTH,
    MAX_SEGMENT_BYTES,
    MAX_SEGMENT_LENGTH,
    STAGING_DIR,
    PathError,
    assert_copy_source,
    assert_import_target,
    assert_writable,
    copy_source_refused,
    normalize_relpath,
    printable_cut,
    resolve_in_project,
    slug_was_cut,
    slugify,
    validate_project_id,
    validate_segment,
)
from wocai.store.scaffold import scaffold_project
from wocai.store.sizes import size_text
from wocai.store.transcript import (
    ASSISTANT_DIR,
    ASSISTANT_LOG,
    TRANSCRIPT_JSONL,
    TRANSCRIPT_MD,
    TURNS_DIR,
    TurnRecord,
    parse_turn_line,
    turn_section,
)
from wocai.store.tx import Tx


class CreateProject(Command):
    name: str

    def locked_projects(self) -> tuple[str, ...]:
        return (slugify(self.name),)


class RenameProject(Command):
    """`guard` is the caller's check that no run and no turn is live. The
    caller does it before the lock, and the handler does it again under the
    lock, with the exact id: a run can start while the command waits behind
    a copy (as for `GuardedCommand.guard`)."""

    project: str
    name: str
    guard: ProjectGuard | None = Field(default=None, exclude=True, repr=False)

    def locked_projects(self) -> tuple[str, ...]:
        # Both ends of the rename: another command must not be mid-transaction
        # on either the folder being moved or the name being moved onto.
        return (self.project, slugify(self.name))


class DeleteProject(Command):
    """`guard`: as for `RenameProject`."""

    project: str
    guard: ProjectGuard | None = Field(default=None, exclude=True, repr=False)


def require_project(projects_root: Path, project_id: str) -> Path:
    """The folder of `project_id`, which is the exact name of a real folder
    in the projects root. NTFS also opens `demo` for `DEMO` and for an 8.3
    name, but the live-run guards and the project lock compare the id as
    text, so another spelling would pass them. A link is not a project. When
    the folder has the name in another case, the message names the spelling
    on disk. For a new id (a new project, an import) this check does not apply."""
    validate_project_id(project_id)
    folders = confined.listdir(projects_root, ".") if confined.folder_exists(projects_root) else []
    if (project_id, "dir") in folders:
        return projects_root / project_id
    on_disk = next(
        (name for name, what in folders if what == "dir" and name.casefold() == project_id.casefold()),
        None,
    )
    if on_disk is None:
        raise PathError("project_not_found", f"No project named {project_id!r}")
    raise PathError(
        "project_not_found",
        f"No project named {project_id!r}. The folder on disk is {on_disk!r}: use that exact name.",
    )


def _project_exists(slug: str, name: str) -> PathError:
    cut = f" (a name is cut to {MAX_PROJECT_ID_LENGTH} characters)" if slug_was_cut(name) else ""
    return PathError("name_conflict", f"A project named {slug!r} already exists{cut}")


def _create_project(projects_root: Path, cmd: CreateProject) -> CommandResult:
    slug = slugify(cmd.name)
    root = projects_root / slug
    if os.path.lexists(root):
        raise _project_exists(slug, cmd.name)
    scaffold_project(root)
    return CommandResult(project_id=slug)


def _rename_project(projects_root: Path, cmd: RenameProject) -> CommandResult:
    old = require_project(projects_root, cmd.project)
    if cmd.guard is not None:
        cmd.guard()
    slug = slugify(cmd.name)
    new = projects_root / slug
    if os.path.lexists(new) and new != old:
        raise _project_exists(slug, cmd.name)
    # Names in the projects root the app owns: a rename moves the name and
    # never follows a link. Tried again while a file in the project is held
    # open (Windows refuses the move then).
    confined.replace_with_retry(old, new)
    return CommandResult(project_id=slug)


def _delete_project(projects_root: Path, cmd: DeleteProject) -> CommandResult:
    root = require_project(projects_root, cmd.project)
    if cmd.guard is not None:
        cmd.guard()
    # shutil.rmtree removes a link or a junction inside the tree as a link.
    shutil.rmtree(root)
    return CommandResult(project_id=cmd.project)


class ImportProject(Command):
    """The last step of a project import (Pass 5, L1): move one staging
    folder, which `ProjectStore.import_project` wrote and checked, to a new
    project id. The staging folder is a name the store made, never a path."""

    staging: str = Field(pattern=r"^[0-9a-f]{32}$")
    staging_identity: tuple[int, int]
    """`(st_dev, st_ino)` of the staging folder when the store made it: a
    folder that a script put at the same name is not moved."""
    name: str
    """The manifest's project name; the id comes from it through `slugify`."""

    def locked_projects(self) -> tuple[str, ...]:
        return (slugify(self.name),)


_NO_SPACE = frozenset({errno.ENOSPC, errno.EDQUOT})
_NO_WRITE = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})


def import_os_error(exc: OSError, where: str) -> PathError | None:
    """A disk error of a project import as a coded error, with `where` (a
    path) through `printable_cut`: no space (`import_no_space`), no
    permission or a name already there (`import_blocked`: the state of the
    projects folder stops the import, and the user corrects it). The app
    and its scripts are one user on one disk, so a script can cause each
    one. None for any other error: a fault of the system, raised as it is."""
    shown = printable_cut(where)
    if exc.errno in _NO_SPACE:
        return PathError(
            "import_no_space",
            f"There is not enough free space to write {shown}. "
            "Free space in the projects folder, then import again.",
        )
    if exc.errno in _NO_WRITE:
        return PathError(
            "import_blocked",
            f"The app cannot write {shown}: permission denied. Correct the permissions "
            f"of {STAGING_DIR} in the projects folder in VS Code, or remove it, then import again.",
        )
    if exc.errno == errno.EEXIST:
        return PathError(
            "import_blocked",
            f"{shown} was already there: another program writes in the staging folder "
            "of the import. Nothing was imported. Import the file again.",
        )
    return None


@contextmanager
def import_os_errors(where: str) -> Iterator[None]:
    """`import_os_error` for the disk calls in the block."""
    try:
        yield
    except OSError as exc:
        mapped = import_os_error(exc, where)
        if mapped is None:
            raise
        raise mapped from exc


def numbered_project_id(base: str, n: int) -> str:
    """`base-n`, cut so that it keeps the project id limit."""
    suffix = f"-{n}"
    return base[: MAX_PROJECT_ID_LENGTH - len(suffix)].rstrip("-") + suffix


def _staging_refused() -> PathError:
    return PathError(
        "path_outside_project", f"{STAGING_DIR} is not a folder. Remove it in VS Code."
    )


def _staging_gone() -> PathError:
    return PathError(
        "import_refused", "The staging folder of the import is gone. Import the file again."
    )


def _free_id(projects_root: Path, base: str) -> str:
    """The first of `base`, `base-2`, `base-3`, … with nothing at its name
    (a link or a file included)."""
    candidate, n = base, 1
    while os.path.lexists(projects_root / candidate):
        n += 1
        candidate = numbered_project_id(base, n)
    return validate_project_id(candidate)


def _move(staging: Path, target: Path, project_id: str) -> None:
    """The rename onto the new id, tried again while a file in the staging
    folder is held open. On Windows `os.rename` never replaces anything: a
    folder or a file at the id now (another program made it after
    `_free_id`) stays, and the import is refused."""
    try:
        confined.rename_with_retry(staging, target)
    except OSError as exc:
        if exc.errno in (errno.ENOTEMPTY, errno.EEXIST, errno.ENOTDIR, errno.EISDIR):
            raise PathError(
                "name_conflict",
                f"A project folder {printable_cut(project_id)} appeared while the import ran. "
                "Nothing was imported. Import the file again.",
            ) from exc
        mapped = import_os_error(exc, project_id)
        if mapped is None:
            raise
        raise mapped from exc


def _import_project(projects_root: Path, cmd: ImportProject) -> CommandResult:
    """Choose the id and move the staging folder onto it in one synchronous
    step (L1): no `await` between the choice and the rename. Only the base
    slug is locked (`locked_projects`); a numbered id is not. That is safe
    because this handler is synchronous: no other command of the app runs
    between the free-name check and the rename. A link or a junction at the
    projects root's `.wocai-staging` or at the staging folder refuses the
    import (`confined`), and so does a folder that is not the one the store
    made (`staging_identity`: another program swapped it). The check is by
    name, with no race guard (decision U8). The root is `apply`'s
    `projects_root`, and nothing else."""
    base = slugify(cmd.name)
    with import_os_errors(STAGING_DIR):
        what = confined.kind(projects_root, STAGING_DIR)
    if what is None:
        raise _staging_gone()
    if what != "dir":
        raise _staging_refused()
    staging = f"{STAGING_DIR}/{cmd.staging}"
    found = confined.lstat(projects_root, staging)
    if found is None:
        raise _staging_gone()
    if not confined.is_dir(projects_root, staging) or (found.st_dev, found.st_ino) != cmd.staging_identity:
        raise PathError(
            "import_blocked",
            "The staging folder of the import was replaced while the import ran: another "
            "program changed it. Nothing was imported. Import the file again.",
        )
    project_id = _free_id(projects_root, base)
    _move(projects_root / staging, projects_root / project_id, project_id)
    return CommandResult(project_id=project_id)


PROJECT_HANDLERS[CreateProject] = _create_project
PROJECT_HANDLERS[RenameProject] = _rename_project
PROJECT_HANDLERS[DeleteProject] = _delete_project
PROJECT_HANDLERS[ImportProject] = _import_project


IMPORT_FILE_MAX_BYTES = 104_857_600
"""One imported file: 100 MiB (R9)."""
IMPORT_TOTAL_MAX_BYTES = 268_435_456
"""All files of one import together: 256 MiB (R9)."""
IMPORT_MAX_FILES = 1_000
"""Files in one import (R9)."""


class ImportCaps:
    """Counts one import against the three caps while its bytes are read,
    so a file over a cap is refused before the rest of it is held in
    memory. The caps are read when they are checked, not when this class
    is made. `max_files`, `max_file_bytes` and `max_total_bytes` replace
    `IMPORT_MAX_FILES`, `IMPORT_FILE_MAX_BYTES` and `IMPORT_TOTAL_MAX_BYTES`
    (a project import has larger caps); None reads the constant at check
    time."""

    def __init__(
        self,
        *,
        max_files: int | None = None,
        max_file_bytes: int | None = None,
        max_total_bytes: int | None = None,
    ) -> None:
        self.count = 0
        self.total = 0
        self._current = 0
        self._max_files = max_files
        self._max_file_bytes = max_file_bytes
        self._max_total_bytes = max_total_bytes

    def next_file(self, name: str) -> None:
        self.count += 1
        self._current = 0
        most = IMPORT_MAX_FILES if self._max_files is None else self._max_files
        if self.count > most:
            raise PathError(
                "import_too_many",
                f"An import holds at most {most} files; {printable_cut(name)} is file {self.count}",
            )

    def add(self, name: str, size: int) -> None:
        self._current += size
        self.total += size
        one = IMPORT_FILE_MAX_BYTES if self._max_file_bytes is None else self._max_file_bytes
        if self._current > one:
            raise PathError(
                "import_too_large",
                f"{printable_cut(name)} is larger than {one} bytes, "
                "the limit for one imported file",
            )
        whole = IMPORT_TOTAL_MAX_BYTES if self._max_total_bytes is None else self._max_total_bytes
        if self.total > whole:
            raise PathError(
                "import_too_large",
                f"The import is larger than {whole} bytes, the limit for one import",
            )


class ImportedFile(BaseModel):
    path: str
    """Relative to the import's `into`: a name, or `folder/sub/name` for a
    file of a dropped folder. Each segment must pass `validate_segment`."""
    content: bytes


class ImportFiles(Command):
    """Files copied into one folder of the project (SPEC §4 Import, R9):
    from this computer, or from another project (`import_from_project`).
    One import is one entry, so one Undo removes the copies."""

    project: str
    into: str = "files"
    files: list[ImportedFile]
    place: Position | None = None
    """A drop on the canvas: one Input node per file, fanned out from this
    point. Only into files/."""
    source: str | None = None
    """The project the files came from, for the entry's summary."""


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


class WriteTurnPrompt(Command):
    """The prompt file of one Assistant turn, `assistant/turns/<turn id>.md`:
    the record of what Copilot was told (copilot-local design §8.3)."""

    project: str
    turn_id: str
    text: str


class WriteCopilotRecord(Command):
    """A record that Copilot wrote outside the project in sandbox mode (the
    session file, the policy files, the denials), copied when the attempt
    or the turn has ended: `<run>/<stage>/copilot-session[-n].md`,
    `<run>/<stage>/sandbox-*`, `assistant/turns/<turn id>-session.md` or
    `assistant/turns/<turn id>-sandbox-*`."""

    project: str
    path: str
    text: str


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{4}$", re.ASCII)
_STAMP_FORMAT = "%Y-%m-%d-%H%M"


def check_stamp(value: str) -> str:
    """The stamp of a copy's name (C26, Q1): the browser's local date and
    time as `YYYY-MM-DD-HHMM`. Only the form is checked: it must be a real
    date and time. The server never makes a stamp and never compares it
    with its own clock. ASCII digits only, and no line end after it."""
    message = "stamp must be the local date and time as YYYY-MM-DD-HHMM"
    if _STAMP.fullmatch(value) is None:
        raise ValueError(message)
    try:
        datetime.strptime(value, _STAMP_FORMAT)
    except ValueError:
        raise ValueError(message) from None
    return value


class SaveCopy(Command):
    """Save a copy (Pass 8, D8, C24): one file of the project, as it is on
    disk, copied into files/ as `<stem>-<stamp><suffix>`. A user edit: one
    entry that Undo removes. The source does not change. The copy runs in
    a worker thread (`in_thread`, security Low-4): a file of 100 MiB does
    not stop the event loop."""

    in_thread: ClassVar[bool] = True

    project: str
    path: str
    stamp: str

    @field_validator("stamp")
    @classmethod
    def _stamp(cls, value: str) -> str:
        return check_stamp(value)


def fit_name(stem: str, tail: str) -> str:
    """`stem + tail` within the name limit of SPEC §4, in characters and in
    UTF-8 bytes: the stem is cut, the tail stays whole. A tail that leaves
    no room keeps one character of the stem, and the name check then
    refuses the result. The one cut of an import's number and of a copy's
    stamp (C24)."""
    cut = stem[: max(1, MAX_SEGMENT_LENGTH - len(tail))]
    room = MAX_SEGMENT_BYTES - len(tail.encode("utf-8"))
    while len(cut) > 1 and len(cut.encode("utf-8")) > room:
        cut = cut[:-1]
    return f"{cut}{tail}"


def _numbered(stem: str, suffix: str, number: int) -> str:
    """`stem (number)suffix`, cut by `fit_name`."""
    return fit_name(stem, f" ({number}){suffix}")


def copy_name(name: str, stamp: str, number: int) -> str:
    """The name of try `number` of a copy of `name` (C24): `report.md` gives
    `report-<stamp>.md`, then `report-<stamp>-2.md` … The stem is cut by
    `fit_name`; the stamp, the number and the suffix stay whole."""
    candidate = PurePosixPath(name)
    number_part = f"-{number}" if number > 1 else ""
    return fit_name(candidate.stem, f"-{stamp}{number_part}{candidate.suffix}")


def unique_name(root: Path, folder: str, name: str, taken: set[str]) -> str:
    """`name`, or else `stem (2).ext`, `stem (3).ext` … — the first name that
    nothing in `folder` holds and `taken` (the names this import already
    chose) does not hold (R9). A link at a name counts as taken. A number
    shortens the stem so that the name keeps the segment limit. `taken` holds
    case-folded names, as NTFS holds "A.txt" and "a.txt" as one file; the
    result is added to it."""
    candidate = PurePosixPath(name)
    stem, suffix = candidate.stem, candidate.suffix
    result, number = name, 1
    while result.casefold() in taken or confined.exists(root, f"{folder}/{result}"):
        number += 1
        result = _numbered(stem, suffix, number)
    taken.add(result.casefold())
    return result


def _unique_folder_name(root: Path, folder: str, name: str, taken: set[str]) -> str:
    """A dropped folder's name: `name`, or `name (2)`, `name (3)` … — the
    number goes after the whole name, as a folder has no extension. The
    result is added to `taken` case-folded."""
    result, number = name, 1
    while result.casefold() in taken or confined.exists(root, f"{folder}/{result}"):
        number += 1
        result = _numbered(name, "", number)
    taken.add(result.casefold())
    return result


def _is_workflow_folder(parts: tuple[str, ...]) -> bool:
    return len(parts) == 3 and parts[0] == "agents" and parts[2] == WORKFLOW_DIR


def _import_files(tx: Tx, canvas: Canvas, cmd: ImportFiles) -> CommandResult:
    into = normalize_relpath(cmd.into).as_posix()
    assert_import_target(into)
    if not cmd.files:
        raise PathError("invalid_name", "An import names at least one file")
    asked = [normalize_relpath(item.path).parts for item in cmd.files]
    if any(not parts for parts in asked):
        raise PathError("invalid_name", "An imported file needs a name")
    into_parts = PurePosixPath(into).parts
    if cmd.place is not None and into_parts[0] != "files":
        raise PathError("import_target", f"A drop on the canvas imports into files/, not into {into!r}")
    if _is_workflow_folder(into_parts) and any(len(parts) > 1 for parts in asked):
        raise PathError(
            "import_target",
            f"A folder in {into}/ must be a numbered stage. Add a stage, then import into its folder.",
        )
    # A dropped folder's top name is new or gets a number, so a path in it
    # can be taken only by this same import: refused before any write. The
    # names are compared case-folded: NTFS holds "Data" and "data" as one
    # folder.
    nested = [parts for parts in asked if len(parts) > 1]
    folded = [tuple(part.casefold() for part in parts) for parts in nested]
    if len(set(folded)) != len(folded):
        twice = next(parts for parts, key in zip(nested, folded) if folded.count(key) > 1)
        raise PathError("name_conflict", f"{'/'.join((into, *twice))!r} is named twice in this import")
    caps = ImportCaps()
    for item in cmd.files:
        caps.next_file(item.path)
        caps.add(item.path, len(item.content))
    resolve_in_project(tx.root, into)
    if not confined.is_dir(tx.root, into):
        # Tx would make the folder on the way to the write. A folder that
        # vanished mid-request is reported, not repaired.
        raise PathError("not_found", f"{into}/{asked[0][0]}: the folder {into}/ is missing")
    # Every target name and path is chosen and checked here, before the first
    # write: a name that fails after earlier files were written would leave a
    # partial entry (security L3).
    folders: dict[str, str] = {}
    taken: set[str] = set()
    planned: list[tuple[ImportedFile, str, str]] = []
    for item, parts in zip(cmd.files, asked):
        if len(parts) == 1:
            top = unique_name(tx.root, into, parts[0], taken)
        else:
            # A dropped folder: only its top name gets a number, once for
            # all of its files.
            key = parts[0].casefold()
            if key not in folders:
                folders[key] = _unique_folder_name(tx.root, into, parts[0], taken)
            top = folders[key]
        relpath = "/".join((into, top, *parts[1:]))
        assert_writable(tx.root, relpath)
        planned.append((item, relpath, "/".join((into, *parts))))
    changed: list[str] = []
    renamed: dict[str, str] = {}
    for offset, (item, relpath, wanted) in enumerate(planned):
        tx.write_bytes(relpath, item.content)
        changed.append(relpath)
        if relpath != wanted:
            renamed[relpath] = wanted
        if cmd.place is not None:
            canvas.nodes.append(
                Node(
                    id=new_id("n"),
                    type="input",
                    path=relpath,
                    # Fan out so a drop of many files does not stack nodes on one point.
                    position=Position(x=cmd.place.x, y=cmd.place.y + offset * 90),
                )
            )
    return CommandResult(changed_paths=changed, renamed=renamed)


def _file_too_large(relpath: str, size: int) -> PathError:
    return PathError(
        "file_too_large",
        f"{relpath} is {size_text(size)}. A copy can be at most 100 MiB. Copy it in VS Code.",
    )


def _save_copy(tx: Tx, cmd: SaveCopy) -> CommandResult:
    """Under the project lock, in a worker thread: it touches only `tx` and
    `confined`. A name is taken when files/ holds it (case-folded, a link
    counts); each next try has a new number, so no try repeats an earlier
    one. A file that appears at a name after the listing is not replaced
    either: `Tx.copy_new` ends with a step that cannot replace a file, and
    goes on to the next name. The fstat and the streamed read both refuse a
    file over `IMPORT_FILE_MAX_BYTES`, also one that grows during the copy."""
    assert_copy_source(cmd.path)
    source = normalize_relpath(cmd.path).as_posix()
    if is_temp_path(source):
        raise copy_source_refused(source)
    resolve_in_project(tx.root, source)
    # A missing name, a folder or a FIFO: a plain not_found here. A link goes
    # on to `confined.open_file`, which refuses it with its own message.
    if confined.kind(tx.root, source) not in ("file", "link"):
        raise PathError("not_found", f"{source!r} is not a file in this project")
    if not confined.is_dir(tx.root, "files"):
        # As for an import: a folder that is gone is reported, not repaired.
        raise PathError("not_found", "The folder files/ is missing.")
    taken = {name.casefold() for name, _ in confined.listdir(tx.root, "files")}
    base = PurePosixPath(source).name

    def names() -> Iterator[str]:
        for number in itertools.count(1):
            name = copy_name(base, cmd.stamp, number)
            if name.casefold() not in taken:
                assert_writable(tx.root, f"files/{name}")
                yield name

    target = tx.copy_new(
        "files",
        names(),
        source,
        max_bytes=IMPORT_FILE_MAX_BYTES,
        too_large=lambda size: _file_too_large(source, size),
    )
    return CommandResult(changed_paths=[target], canvas_changed=True)


def _write_file(tx: Tx, cmd: WriteFile) -> CommandResult:
    assert_writable(tx.root, cmd.path)
    resolve_in_project(tx.root, cmd.path)
    what = confined.kind(tx.root, cmd.path)
    # Checked here, not left to the filesystem: the errno differs by platform
    # (EISDIR on Linux, EACCES on Windows), so relying on it makes the API
    # answer this question differently depending on where the server runs.
    if what == "dir":
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    if cmd.base_sha is not None:
        # The stale-save guard (D8a): checked here, under the project lock,
        # so a write racing a disk edit or another save cannot slip between
        # this check and the write below. A vanished file has no sha to match.
        current_sha = (
            sha256(confined.read_bytes(tx.root, cmd.path)) if what in ("file", "link") else None
        )
        if current_sha != cmd.base_sha:
            raise PathError(
                "write_conflict",
                f"{cmd.path!r} changed on disk since it was loaded",
                detail=json.dumps({"path": cmd.path, "current_sha": current_sha}),
            )
    created = what is None
    tx.write_text(cmd.path, cmd.text)
    return CommandResult(
        changed_paths=[cmd.path], canvas_changed=created or shapes_the_canvas(cmd.path)
    )


def _delete_file(tx: Tx, cmd: DeleteFile) -> CommandResult:
    assert_writable(tx.root, cmd.path)
    resolve_in_project(tx.root, cmd.path)
    if confined.kind(tx.root, cmd.path) not in ("file", "link"):
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    tx.unlink(cmd.path)
    return CommandResult(changed_paths=[cmd.path], canvas_changed=True)


def _append_file(tx: Tx, cmd: "AppendFile") -> CommandResult:
    assert_writable(tx.root, cmd.path)
    resolve_in_project(tx.root, cmd.path)
    what = confined.kind(tx.root, cmd.path)
    if what == "dir":
        raise PathError("name_conflict", f"{cmd.path!r} is a folder, not a file")
    created = what is None
    # Tx.append_text writes the caller's own "\n" literally: a run.log has
    # the same line endings on every machine, so an exported project reads
    # the same everywhere.
    tx.append_text(cmd.path, cmd.text)
    return CommandResult(changed_paths=[cmd.path], canvas_changed=created)


def _append_assistant_log(tx: Tx, cmd: "AppendAssistantLog") -> CommandResult:
    """The Assistant's loop trail. assistant/ is store-owned, so this does
    not go through assert_writable — it is one of the three commands that may
    write there, the way _write_run_state writes run.json."""
    relpath = f"{ASSISTANT_DIR}/{ASSISTANT_LOG}"
    tx.append_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


def turn_prompt_path(turn_id: str) -> str:
    """The project-relative path of a turn's prompt file. The turn id is one
    safe name (`validate_segment`)."""
    validate_segment(turn_id)
    return f"{ASSISTANT_DIR}/{TURNS_DIR}/{turn_id}.md"


def _write_turn_prompt(tx: Tx, cmd: "WriteTurnPrompt") -> CommandResult:
    """The third command that may write in the store-owned assistant/
    folder, beside the log and the transcript."""
    relpath = turn_prompt_path(cmd.turn_id)
    tx.write_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


_COPILOT_RECORD = re.compile(
    r"^(?:agents/[^/]+/runs/[^/]+/[^/]+/(?:copilot-session(?:-\d+)?\.md|sandbox-[^/]+)"
    r"|assistant/turns/[^/]+-(?:session\.md|sandbox-[^/]+))$"
)


def _write_copilot_record(tx: Tx, cmd: "WriteCopilotRecord") -> CommandResult:
    """One record of a sandboxed attempt or turn (SPEC §5, "The trail"; §6):
    only at the names of the records, also in the store-owned
    `assistant/turns/`. A trail: no history entry, never undoable."""
    relpath = normalize_relpath(cmd.path).as_posix()
    if _COPILOT_RECORD.fullmatch(relpath) is None:
        raise PathError("invalid_name", f"{relpath} is not the name of a record of Copilot")
    for segment in PurePosixPath(relpath).parts:
        validate_segment(segment)
    resolve_in_project(tx.root, relpath)
    tx.write_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath], canvas_changed=False)


def _record_assistant_turn(tx: Tx, cmd: "RecordAssistantTurn") -> CommandResult:
    """One turn's line: a JSONL line for the app, always — a `running` line
    at the turn's start and its terminal line when it lands, the same
    turn_id, last line wins (the `read_run` rule applied to turns). The
    Markdown section is the turn's finished ACCOUNT, so it is written only
    once, when the record reaches a terminal status; the section number is
    the count of distinct turns already told that way, plus one — a running
    line contributes nothing to the count and gets no section of its own."""
    jsonl = f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}"
    md = f"{ASSISTANT_DIR}/{TRANSCRIPT_MD}"
    changed = [jsonl]
    if cmd.record.status != "running":
        terminal_ids: set[str] = set()
        if confined.is_file(tx.root, jsonl):
            for line in confined.read_bytes(tx.root, jsonl).split(b"\n"):
                parsed = parse_turn_line(line)
                if parsed is not None and parsed.status != "running":
                    terminal_ids.add(parsed.turn_id)
        number = len(terminal_ids) + 1
        header = "" if confined.is_file(tx.root, md) else f"# Assistant transcript — {cmd.project}\n\n"
        tx.append_text(md, header + turn_section(cmd.record, number) + "\n")
        changed.append(md)
    tx.append_text(jsonl, cmd.record.model_dump_json() + "\n")
    return CommandResult(changed_paths=changed, canvas_changed=False)


CANVAS_HANDLERS[ImportFiles] = _import_files

FILE_HANDLERS[WriteFile] = _write_file
FILE_HANDLERS[SaveCopy] = _save_copy
FILE_HANDLERS[DeleteFile] = _delete_file
FILE_HANDLERS[AppendFile] = _append_file
FILE_HANDLERS[AppendAssistantLog] = _append_assistant_log
FILE_HANDLERS[RecordAssistantTurn] = _record_assistant_turn
FILE_HANDLERS[WriteTurnPrompt] = _write_turn_prompt
FILE_HANDLERS[WriteCopilotRecord] = _write_copilot_record
