from __future__ import annotations

import asyncio
import codecs
import errno
import functools
import hashlib
import logging
import os
import re
import secrets
import shutil
import stat
import threading
import zipfile
from collections import defaultdict
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Awaitable, BinaryIO, Callable, Iterator, Literal, NamedTuple, TypeVar

from pydantic import BaseModel, ValidationError

from wocai.store import confined
from wocai.store.canvas import (
    Canvas,
    Edge,
    EndpointType,
    Node,
    output_id,
    read_canvas,
    write_canvas,
)
from wocai.store.commands import (
    CANVAS_HANDLERS,
    FILE_HANDLERS,
    PROJECT_HANDLERS,
    AgentSettings,
    AppendAssistantLog,
    AppendFile,
    Author,
    Command,
    CommandResult,
    CopyRunFiles,
    CreateProject,
    CreateRunFolder,
    DeleteEnvironmentLog,
    DeleteProject,
    DeleteRun,
    ImportedFile,
    ImportFiles,
    ImportProject,
    OutputEntry,
    RecordAssistantTurn,
    ReconcileDiskChange,
    RenameProject,
    Revert,
    RevertGuard,
    WriteEnvironmentLog,
    WriteRunState,
    read_agent_settings,
)
from wocai.store.commands.environment import LOG_NAME
from wocai.store.commands.files import ImportCaps, import_os_errors
from wocai.store.config import Defaults
from wocai.store.export import ExportArea, ExportSnapshot, plan_export, write_export
from wocai.store.history import (
    UNDOABLE_KINDS,
    BlobStore,
    CanvasOp,
    Cursor,
    FileOp,
    HistoryEntry,
    HistoryIndex,
    LogFile,
    build_entry,
    canvas_diff,
    entry_view,
    sha256,
    undone_ids,
)
from wocai.store.keyscan import KeyScanner
from wocai.store.layout import ENV_IN, ENV_LOGS, ENV_TXT, WORKFLOW_DIR, parse_stage_folder
from wocai.store.mirror import Mirror, is_temp_path
from wocai.store.outputs import StaleNote, output_run, stale_note
from wocai.store.paths import (
    CANVAS_FILE,
    SCOPE_ROOTS,
    STAGING_DIR,
    PathError,
    assert_import_source,
    assert_import_target,
    is_store_owned,
    is_too_long,
    is_usable_relpath,
    normalize_relpath,
    resolve_in_project,
    validate_project_id,
    validate_segment,
)
from wocai.store.project_import import (
    ZIP_READ_ERRORS,
    ImportCancelled,
    ImportedAgent,
    ImportPlan,
    ImportResult,
    plan_import,
    stage_import,
)
from wocai.store.runstate import (
    RUN_STATE_FILE,
    RUNTIME_OWNED,
    SCRIPT_STREAM_FILES,
    RunState,
    StageState,
    declared_paths,
    plain_path,
    read_run_state,
    run_dir,
    runs_dir,
    stage_position,
)
from wocai.store.transcript import ASSISTANT_DIR, TRANSCRIPT_JSONL, TurnRecord, parse_turn_line
from wocai.store.tx import Tx
from wocai.store.zip_directory import read_zip_directory
from wocai.worker.schema import PINS_HEADER, SyncMode

ChangeListener = Callable[[str, dict], Awaitable[None]]

log = logging.getLogger(__name__)

TRANSCRIPT = f"{ASSISTANT_DIR}/{TRANSCRIPT_JSONL}"

DEFAULT_EXPORTS_ROOT = Path("/tmp/wocai-exports")
"""The export area: in the app container, never a shared volume (L2)."""
EXPORT_ENTRY_OVERHEAD_BYTES = 4096
EXPORT_SPACE_MARGIN_BYTES = 64 * 1024 * 1024

# Commands whose writes are the trail itself. Logging them would be a log of
# the log (CR-004 delta 1).
TRAIL_COMMANDS = frozenset({WriteRunState, AppendAssistantLog, RecordAssistantTurn})
# Records of a run or of a sync: logged so the panel shows "run started", never
# captured, never undoable (SPEC §7.1; DeleteRun per CR-002 delta G; the
# environment logs per Phase 8C).
NEVER_UNDOABLE = frozenset(
    {CreateRunFolder, CopyRunFiles, DeleteRun, WriteEnvironmentLog, DeleteEnvironmentLog}
)


def _is_trail_append(cmd: Command) -> bool:
    """An append onto a RUNTIME_OWNED name inside a run folder. The name
    alone is not enough: a user's files/run.log is an ordinary edit."""
    return (
        isinstance(cmd, AppendFile)
        and PurePosixPath(cmd.path).name in RUNTIME_OWNED
        and _points_into_a_run(cmd.path)
    )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_T = TypeVar("_T")


async def _run_to_end(future: asyncio.Future[_T]) -> tuple[asyncio.Future[_T], bool]:
    """Wait for `future` (a handler in a worker thread, from
    `run_in_executor`) to its end, also when the task that awaits it is
    cancelled (P3). A thread cannot be stopped, and the project lock must
    stay held while it writes. So a cancel does not go to `future`:
    `asyncio.wait` does not cancel what it waits for, and the loop waits
    again after each cancel. `future` is a bare future, not a task, so a
    cancel of every task (a shutdown) cannot reach it either. Gives the
    done future (its result or its error) and whether a cancel came; the
    caller then raises CancelledError again."""
    cancelled = False
    while not future.done():
        try:
            await asyncio.wait((future,))
        except asyncio.CancelledError:
            cancelled = True
    return future, cancelled


def _handle_in_thread(handler, tx: Tx, cmd: Command, mirror: Mirror) -> CommandResult:
    """An `in_thread` handler, then the mirror's update for its writes, in
    the same worker thread and under the same lock. The mirror reads and
    hashes each surface file the handler wrote: for a Save a copy of
    100 MiB that must not stop the event loop either (security Low-4)."""
    result = handler(tx, cmd)
    mirror.update_from_ops(tx.ops)
    return result


def _fresh_revert(index: HistoryIndex, cmd: Revert) -> Revert:
    """The revert as the lock sees the log: refused with history_out_of_date
    when the log moved after its entries were picked, else with `later`
    built from the log now.

    The log moved when an entry with `seq >= cmd.seen_seq` is undoable (its
    author is in UNDOABLE_KINDS) or is a revert: then the pick, the `expect`
    check and the route's guard looked at an older state (a copy held the
    lock, and commands queued in front of the revert ran). A run's records
    (a copy, a run folder, run files) do not move the undo cursor and do
    not clear redo (`history.derive`), so they do not make a revert stale;
    they go into `later`. A picked entry that the prune removed is stale
    too."""
    moved = any(
        e.seq >= cmd.seen_seq and (e.author.kind in UNDOABLE_KINDS or e.undo_of)
        for e in index.entries
    )
    if moved or any(e.id not in index.by_id for e in cmd.entries):
        raise PathError(
            "history_out_of_date", "History moved since this button was drawn — look again"
        )
    oldest = min(cmd.entries, key=lambda e: e.seq)
    chosen = {e.id for e in cmd.entries}
    later = [e for e in index.entries if e.seq > oldest.seq and e.id not in chosen]
    return cmd.model_copy(update={"later": later})


def _failure_text(exc: BaseException, root: Path) -> str:
    """What a partial entry records of the error (BUG-014). No absolute
    path reaches the log (security Mn1): an OSError is rendered from its
    `strerror`, and the file it names by its project-relative path — or
    not at all when it lies outside the project."""
    if not isinstance(exc, OSError):
        return f"{type(exc).__name__}: {exc}"
    text = f"{type(exc).__name__}: {exc.strerror or exc}"
    named = []
    for filename in (exc.filename, exc.filename2):
        if not filename:
            continue
        try:
            named.append(Path(str(filename)).resolve().relative_to(root.resolve()).as_posix())
        except ValueError:
            continue
    return f"{text} ({', '.join(named)})" if named else text


def _canvas_ops_for_disk_edit(root: Path, blobs: BlobStore, ops: list[FileOp]) -> list[CanvasOp]:
    """CR-004 delta 9, made real (BUG-022): a hand-edited canvas.json that
    parses is recorded with node/edge deltas, so its undo goes node by node
    like any canvas command instead of by whole-file bytes — which a later
    write_canvas would otherwise always have changed."""
    op = next((o for o in ops if o.op == "write" and o.path == CANVAS_FILE), None)
    if op is None or op.before is None or not op.captured or op.after is None:
        return []
    try:
        before = Canvas.model_validate_json(blobs.get(op.before))
        after = read_canvas(root)
    except (PathError, ValidationError, OSError):
        return []
    return canvas_diff(before, after)


class ProjectStatus(BaseModel):
    """What a project is doing (R14), for the picker and the switcher:
    the newest run of the project, a live run first; `idle` with no run."""

    kind: Literal["running", "failed", "finished", "cancelled", "interrupted", "idle"]
    run_kind: Literal["agent", "script", "stage"] | None = None
    agent: str | None = None
    stage: str | None = None
    """The stage folder the line names, e.g. "20-extract": the running
    stage, or the one the run failed, was cancelled or was interrupted at."""
    stage_index: int | None = None
    """1-based position of `stage` in the workflow: among the run's stages,
    or, for a stage run, as its record gives it (P10)."""
    stage_count: int | None = None
    started_at: str | None = None
    ended_at: str | None = None
    assistant_working: bool = False
    """An Assistant turn is live in the project."""


class ProjectSummary(BaseModel):
    id: str
    changed_at: str | None
    """The newest of: the last history entry's time, a run's start, resume
    or end. None for a project with no entry and no run."""
    status: ProjectStatus


def _current_stage(state: RunState) -> tuple[int, StageState] | None:
    """The stage a status line names: the first one that did not finish —
    running, failed, cancelled or interrupted — else the first pending one."""
    for index, stage in enumerate(state.stages):
        if stage.status in ("running", "failed", "cancelled", "interrupted"):
            return index, stage
    for index, stage in enumerate(state.stages):
        if stage.status == "pending":
            return index, stage
    return None


def _project_status(runs: list[RunState], assistant_working: bool) -> ProjectStatus:
    """`runs` are as read (`_as_read`): a run is `running` or `pending` only
    when it is live, so a live run wins over a newer one that ended."""
    if not runs:
        return ProjectStatus(kind="idle", assistant_working=assistant_working)
    live = [run for run in runs if run.status in ("running", "pending")]
    run = max(live or runs, key=lambda item: (item.created_at, item.run_id))
    kind = "running" if run.status == "pending" else run.status
    current = None if kind == "finished" else _current_stage(run)
    # P10: a stage run gives the position of its one stage in the workflow.
    position, count = stage_position(run, current[0] if current else 0)
    return ProjectStatus(
        kind=kind,
        run_kind=run.kind,
        agent=run.agent,
        stage=current[1].folder if current else None,
        stage_index=position if current else None,
        stage_count=count or None,
        started_at=(run.resumed_at or run.created_at) if kind == "running" else run.created_at,
        ended_at=run.finished_at,
        assistant_working=assistant_working,
    )


class NodeView(Node):
    """A node plus everything derived from disk. Never persisted.

    `output` is a view type only: one NodeView per entry of an agent's
    output template, id `out:<agent node id>:<name>`, `parent` the agent
    node, no position, `path` the `agent.json` that declares it. Its file
    is `resolved_path`, the file of that name in the newest successful run
    that made it (`outputs.output_run`), and its status is `ok` (that run
    holds the file) or `placeholder` (no such run, or it has no file of
    that name). An Output is never `missing` (SPEC §2, §12)."""

    type: EndpointType
    label: str
    status: Literal["ok", "missing", "placeholder"]
    description: str | None = None
    """Outputs only: the template entry's one-line description."""
    resolved_path: str | None = None
    """Outputs only: the run file the Output shows. None while it is a
    placeholder."""
    stale: StaleNote | None = None
    """Outputs with status `ok` only: why the file is stale (design §7), or
    None. Derived on each read, never stored."""
    template_error: str | None = None
    """Agents only: why the output template could not be read — agent.json
    is gone or does not parse or validate. The agent then shows no Outputs,
    and this says why instead of an empty template saying nothing."""


class EdgeView(Edge):
    """An edge plus whether both of its ends exist. A chain edge whose
    Output left the template is `missing` — shown broken until the user
    deletes it, never repaired (SPEC §12)."""

    status: Literal["ok", "missing"]


class CanvasView(BaseModel):
    nodes: list[NodeView]
    edges: list[EdgeView]


class ProjectView(BaseModel):
    id: str
    canvas: CanvasView
    not_on_canvas: list[str]
    """Files under files/ that no node shows — the Files panel's "Not on
    canvas" mark and filter (SPEC §4)."""
    not_on_canvas_hidden: int
    """Files the "Not on canvas" list leaves out because the app cannot use
    their names (SPEC §12): not UTF-8, or a character Windows does not
    allow. Rename them in VS Code."""
    not_declared: list[str]
    """Files of each agent's latest run of each kind that neither the output
    template nor a stage declared — the "Not declared" mark (SPEC §4)."""
    not_declared_hidden: int
    """Files the "Not declared" list leaves out because the app cannot use
    their names (SPEC §12)."""


class FileContent(BaseModel):
    path: str
    text: str | None
    binary: bool
    sha: str
    """sha256 hex of the file's raw bytes — the stale-save guard's `base_sha`
    (D8a, SPEC §4, §12)."""


INDEX_MAX_ENTRIES = 5_000
"""The most paths one `file_index` gives (the `@` list, the search)."""
LISTING_SCAN_FACTOR = 4
"""A listing looks at `LISTING_SCAN_FACTOR * INDEX_MAX_ENTRIES` names of a
folder at most, the names it hides included (a folder of a million hidden
names must not cost a million steps)."""
RANGE_MAX_BYTES = 262_144
"""The most bytes one `read_range` gives: the Console's first load, a
thumbnail's head, each next read of a log."""
RANGE_MIN_BYTES = 4
"""The fewest bytes one `read_range` asks for: four bytes hold one whole
UTF-8 character, so each read moves on."""


class ListingEntry(BaseModel):
    name: str
    path: str
    kind: Literal["file", "dir"]
    size: int | None
    """Files only, in bytes."""
    modified_at: str
    """ISO 8601, UTC, to the microsecond: the thumbnail URL's `v` (R10), so
    each write gives a new value."""
    items: int | None
    """Folders only: how many entries the listing of that folder gives."""


class FolderListing(BaseModel):
    path: str
    entries: list[ListingEntry]
    hidden: int
    """Names in this folder the app cannot use (SPEC §12): not UTF-8, or a
    character Windows does not allow. They are not listed; rename them in
    VS Code. Store-owned names and temp names are hidden by design and not
    counted. Counted over the names the scan examined."""
    truncated: bool
    """Not every entry of the folder was examined, or not every one is
    given: the folder holds more entries than INDEX_MAX_ENTRIES, or more
    names than the scan looks at (hidden names count too). `entries` has
    the first ones the scan found. False: every entry was examined and the
    listing is complete."""


class FileIndex(BaseModel):
    root: str
    paths: list[str]
    """Files only, project-relative, sorted."""
    truncated: bool


class FileRange(BaseModel):
    path: str
    offset: int
    """Where `text` starts in the file, in bytes."""
    size: int
    """The file's size now. Smaller than the caller's last `end`: the file
    became shorter, so read it again from the start."""
    text: str
    """UTF-8, from a whole character to a whole character. A byte that is
    not UTF-8 is U+FFFD."""
    end: int
    """Where the next read starts: `offset` plus the bytes `text` used."""


_CONTINUATION = range(0x80, 0xC0)
"""The bytes that continue a UTF-8 character and never start one."""


def _iso(ns: int) -> str:
    """`ns` since the epoch as ISO 8601 UTC to the microsecond, cut and not
    rounded. Integer arithmetic: a float holds 53 bits, fewer than a present
    time in nanoseconds needs."""
    seconds, rest = divmod(ns, 1_000_000_000)
    moment = datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=rest // 1000)
    return moment.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _shown(relpath: str) -> bool:
    """A name the Files panel shows: one the app can use
    (`is_usable_relpath`), not store-owned, not a temp name. A name that
    is not usable is left out, so one odd name never fails the folder."""
    return is_usable_relpath(relpath) and not is_store_owned(relpath) and not is_temp_path(relpath)


def _scoped(relpath: str) -> str:
    """`relpath`, normalized, when it is in one of the two scopes."""
    path = normalize_relpath(relpath).as_posix()
    parts = PurePosixPath(path).parts
    if not parts or parts[0] not in SCOPE_ROOTS:
        raise PathError(
            "invalid_name",
            f"{relpath!r} is outside the Inputs and Workflow scopes: files/, agents/ and environment/",
        )
    return path


def _decode_whole(data: bytes) -> tuple[str, int]:
    """`data` as UTF-8 up to the last whole character, and the count of
    bytes that text used. An incomplete character at the end is left for
    the next read; a byte that is not UTF-8 becomes U+FFFD."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    text = decoder.decode(data, final=False)
    pending, _ = decoder.getstate()
    return text, len(data) - len(pending)


class EnvLogInfo(BaseModel):
    name: str
    """`20260927-101500-sync.log`."""
    path: str
    """`environment/logs/<name>`."""
    mode: SyncMode
    ok: bool


class EnvironmentFiles(BaseModel):
    """The project's environment as its files say (Phase 8C). The hashes are
    sha256 hex of the raw bytes, as `FileContent.sha`."""

    in_sha256: str | None
    """None: there is no requirements.in."""
    txt_sha256: str | None
    txt_in_sha256: str | None
    """The hash that requirements.txt's header names, or None."""
    logs: list[EnvLogInfo]
    """Newest first."""


_LOG_FIRST_LINE = re.compile(r"^# wocai: (sync|update|install) (ok|failed)(?:\s|$)")
_PINS_HEAD = re.compile(re.escape(PINS_HEADER.encode("utf-8")) + rb"([0-9a-f]{64})\n")
"""The pins header as the worker checks it (`worker.env._current_pins`):
the exact bytes at the start of the file, LF only, nothing after the hash."""
_PINS_HEAD_LEN = len(PINS_HEADER.encode("utf-8")) + 65
_FIRST_LINE_CAP = 4096
"""The most bytes read of a log's first line."""
_HASH_BLOCK = 64 * 1024


class _FileFacts(NamedTuple):
    """What one streamed read of a file gives: the sha256 hex of its raw
    bytes, its first `_PINS_HEAD_LEN` bytes, and whether all of it decodes
    as UTF-8."""

    sha: str
    head: bytes
    utf8: bool


def _file_facts(root: Path, relpath: str) -> _FileFacts | None:
    """One pass in blocks, so a file of any size is never held whole in
    memory. None when the file is not a regular file — also when it goes
    away, or becomes a link, between the check and the read (a Sync that
    writes the pins, a user who deletes them): the same answer as a file
    that was never there."""
    if not confined.is_file(root, relpath):
        return None
    digest = hashlib.sha256()
    decoder = codecs.getincrementaldecoder("utf-8")()
    head = b""
    utf8 = True
    try:
        with confined.open_file(root, relpath) as handle:
            while block := handle.read(_HASH_BLOCK):
                digest.update(block)
                if len(head) < _PINS_HEAD_LEN:
                    head += block[: _PINS_HEAD_LEN - len(head)]
                if utf8:
                    try:
                        decoder.decode(block)
                    except UnicodeDecodeError:
                        utf8 = False
        if utf8:
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        utf8 = False
    except (FileNotFoundError, NotADirectoryError, PathError):
        return None
    return _FileFacts(sha=digest.hexdigest(), head=head, utf8=utf8)


def _first_line(root: Path, relpath: str) -> str:
    """The first line of a file, without its line ending. At most
    `_FIRST_LINE_CAP` bytes are read; bytes that do not decode are replaced."""
    with confined.open_file(root, relpath) as handle:
        head = handle.readline(_FIRST_LINE_CAP)
    return head.decode("utf-8", errors="replace").rstrip("\r\n")


def _read_capped(root: Path, relpath: str, caps: ImportCaps) -> bytes:
    """A regular file of another project, read in blocks against the
    import's caps (R9). `confined` refuses a link at any component and
    anything that is not a regular file."""
    chunks: list[bytes] = []
    with confined.open_file(root, relpath) as handle:
        while block := handle.read(_HASH_BLOCK):
            caps.add(relpath, len(block))
            chunks.append(block)
    return b"".join(chunks)


def _env_log_info(root: Path, name: str) -> EnvLogInfo | None:
    """None for a name that is not a log name. A log whose first line does
    not parse, or names another mode than its name, is `ok=False`."""
    match = LOG_NAME.match(name)
    if match is None:
        return None
    mode = match.group(2)
    relpath = f"{ENV_LOGS}/{name}"
    try:
        line = _LOG_FIRST_LINE.match(_first_line(root, relpath))
    except (OSError, PathError):
        line = None
    ok = line is not None and line.group(1) == mode and line.group(2) == "ok"
    return EnvLogInfo(name=name, path=relpath, mode=mode, ok=ok)


class FolderNames(NamedTuple):
    """`list_dir`'s answer."""

    paths: list[str]
    skipped: int
    """Names left out because the app cannot use them (`is_usable_relpath`)."""


def hidden_note(count: int) -> str:
    """How many names a list leaves out because the app cannot use them
    (SPEC §12): the one wording of a tool result, the stage context and the
    run report."""
    if count == 1:
        return "1 name hidden: the app cannot use it; rename it in VS Code"
    return f"{count} names hidden: the app cannot use them; rename them in VS Code"


class FolderWalk(NamedTuple):
    """`walk_dir`'s answer."""

    paths: list[str]
    truncated: bool
    """The walk stopped at `max_entries`."""
    skipped: int
    """Names left out because the app cannot use them, over what the walk
    examined."""


class ScriptMade(NamedTuple):
    """`list_script_made`'s answer."""

    names: list[str]
    truncated: bool
    hidden: int
    """Names in the run folder the app cannot use, left out of `names`."""


def _usable(paths: list[str]) -> tuple[list[str], int]:
    """`paths` less the ones the app cannot use, sorted, and how many were
    left out."""
    usable = sorted(path for path in paths if is_usable_relpath(path))
    return usable, len(paths) - len(usable)


def _env_log_order(log: EnvLogInfo) -> tuple[str, int]:
    """Date and time, then the `-<n>` counter of logs of one second."""
    match = LOG_NAME.match(log.name)
    counter = match.group(1) if match is not None else None
    return log.name[:15], int(counter[1:]) if counter else 0


def _status_for(root: Path, node: Node) -> str:
    """Derive a stored node's status from disk.

    A Stage node's `path` points at the stage *folder* (rename and reorder
    operate on that folder and must not change what it points at), but SPEC
    §2 says a stage IS its `rules.md` (+ optional scripts) — so a stage whose
    folder survives with `rules.md` gone is broken, not "ok" (BUG-002).

    A link on the way is "missing": the store does not follow links, so
    it cannot show what the node stands for.
    """
    try:
        if node.type == "stage":
            return "ok" if confined.is_file(root, f"{node.path}/rules.md") else "missing"
        return "ok" if confined.kind(root, node.path) in ("file", "dir") else "missing"
    except PathError:
        return "missing"


def _points_into_a_run(path: str) -> bool:
    """True for `agents/<a>/runs/<run-id>/<file…>`: a file of one run."""
    parts = PurePosixPath(path).parts
    return len(parts) > 4 and parts[0] == "agents" and parts[2] == "runs"


class _IndexedRun(NamedTuple):
    """One run folder in the run index: its run.json's stamp when it was
    read or written (None: there was no run.json), and its state — None
    when that file was missing or did not parse."""

    stamp: tuple[int, int] | None
    state: RunState | None


def _stamp(root: Path, state_file: str) -> tuple[int, int] | None:
    """(mtime in ns, size) of a run.json, or None when it is gone or is not
    a regular file. The size catches a same-tick rewrite on a coarse clock."""
    try:
        found = confined.lstat(root, state_file)
    except PathError:
        return None
    if found is None or confined.kind(root, state_file) != "file":
        return None
    return found.st_mtime_ns, found.st_size


def _read_indexed(root: Path, agent: str, run_id: str) -> _IndexedRun:
    # Stamp first: a write landing between the stat and the read leaves an
    # older stamp, so the next read looks again rather than missing it.
    stamp = _stamp(root, f"{run_dir(agent, run_id)}/{RUN_STATE_FILE}")
    return _IndexedRun(stamp=stamp, state=read_run_state(root, agent, run_id))


_TAIL_BLOCK = 64 * 1024
"""Bytes `_lines_from_end` reads at a time."""


def _lines_from_end(handle: BinaryIO) -> Iterator[bytes]:
    """A JSONL file's lines, last first, read in blocks from the end and
    split on LF alone, as `parse_turn_line` asks. Bytes, so a block edge
    inside a multi-byte character is joined before anything decodes it."""
    position = handle.seek(0, 2)
    tail = b""
    while position > 0:
        step = min(_TAIL_BLOCK, position)
        position -= step
        handle.seek(position)
        lines = (handle.read(step) + tail).split(b"\n")
        tail = lines.pop(0)  # may start mid-line; the next block completes it
        yield from reversed(lines)
    yield tail


def _turn_as_read(record: TurnRecord, live: set[str] | None) -> TurnRecord:
    """A record still `running` whose id is not in `live` reads back as
    `interrupted` (the `read_run` rule, CR-002 delta H, applied to turns) —
    derived here and never written back."""
    if record.status == "running" and record.turn_id not in (live or set()):
        return record.model_copy(
            update={
                "status": "interrupted",
                "reason": "The backend stopped while this turn was in progress",
            }
        )
    return record


def _run_index_agents(paths: list[str]) -> set[str]:
    """Agents whose run index a write to `paths` makes stale: the agent
    folder itself, its runs/ folder, a run folder, or a run.json. A run's
    other files (its log, its report, what the agent wrote) change nothing
    the index holds."""
    agents: set[str] = set()
    for path in paths:
        parts = PurePosixPath(path).parts
        if len(parts) < 2 or parts[0] != "agents":
            continue
        if len(parts) == 2 or (
            parts[2] == "runs" and (len(parts) <= 4 or parts[4:] == (RUN_STATE_FILE,))
        ):
            agents.add(parts[1])
    return agents


def _agent_slug(node: Node) -> str | None:
    """The folder name of an agent node (`agents/<slug>`), else None."""
    parts = PurePosixPath(node.path).parts
    if node.type != "agent" or len(parts) != 2 or parts[0] != "agents":
        return None
    return parts[1]


def _as_read(state: RunState, live_key: str, live: set[str] | None) -> RunState:
    """A run's state as it is reported: `running` corrected to `interrupted`
    when no task is actually running it (CR-002 delta H). Derived here and
    never written back.

    `live_key` is the `agent/run-id` form `RunManager.live_run_ids` returns
    (BUG-028) — a bare run id is unique only within its agent, so comparing
    the bare id against a project-wide `live` set could match a different
    agent's run that happens to share the same id.
    """
    if state.status in ("running", "pending") and live_key not in (live or set()):
        return state.model_copy(
            update={
                "status": "interrupted",
                "reason": state.reason or "The backend stopped while this run was in progress",
                "stages": [
                    s.model_copy(update={"status": "interrupted"}) if s.status == "running" else s
                    for s in state.stages
                ],
            }
        )
    return state


def _folders(root: Path, relpath: str) -> list[str]:
    """The names of the real folders directly in `relpath`, less a name the
    app cannot use (`is_usable_relpath`): an agent folder or a run folder
    named "a:b" or not in UTF-8 is not an agent or a run, and must not fail
    the project's view."""
    return [
        name
        for name, what in confined.listdir(root, relpath)
        if what == "dir" and is_usable_relpath(f"{relpath}/{name}")
    ]


def _latest_run_ids(root: Path, agent: str, runs: dict[str, RunState]) -> list[str]:
    """The newest run folder of each of the three kinds (agent, stage,
    script), oldest first; `runs` is the agent's run index, which gives each
    run's kind.

    A folder whose run.json is not written yet (or does not parse) has no
    kind. When it is the newest folder of all, it is a run that is starting,
    and it takes the place of the agent run: `not_declared` lists what it
    has made so far. Any other such folder is not shown. Run ids are
    `YYYYMMDD-HHMMSS`, so lexical order is chronological order.
    """
    runs_root = runs_dir(agent)
    if not confined.is_dir(root, runs_root):
        return []
    names = sorted(_folders(root, runs_root))
    newest: dict[str, str] = {}
    for name in names:
        state = runs.get(name)
        if state is not None:
            newest[state.kind] = name
    if names and names[-1] not in runs:
        newest["agent"] = names[-1]
    return sorted(newest.values())


class ProjectStore:
    """The only component that touches disk. The seam for a future database backend."""

    def __init__(
        self,
        projects_root: Path,
        on_change: ChangeListener | None = None,
        defaults: Defaults | None = None,
        exports_root: Path = DEFAULT_EXPORTS_ROOT,
    ) -> None:
        self.projects_root = projects_root
        self.on_change = on_change
        self.defaults = defaults or Defaults()
        self.exports = ExportArea(exports_root)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._history_index: dict[str, HistoryIndex] = {}
        self._mirrors: dict[str, Mirror] = {}
        self._importing = False
        """A project import runs (one at a time, L3). Set and cleared on
        the event loop only; a cancelled import keeps it until its thread
        has ended."""
        self._runs: dict[tuple[str, str], dict[str, _IndexedRun]] = {}
        """The run index (D3a): per (project, agent), every run folder's
        run.json as last read or written, by folder name, with the file's
        stamp at that moment. A cache of files, never a source of truth —
        dropping it changes nothing but speed."""

    def project_root(self, project_id: str) -> Path:
        root = self.projects_root / validate_project_id(project_id)
        if not confined.folder_exists(root):
            raise PathError("project_not_found", f"No project named {project_id!r}")
        return root

    def project_ids(self) -> list[str]:
        """The real folders of the projects root that hold a canvas.json,
        sorted. A link in the projects root is not a project, and neither is
        a name that starts with a dot (the import's staging folder)."""
        if not self.projects_root.is_dir():
            return []
        return [
            entry.name
            for entry in sorted(self.projects_root.iterdir(), key=lambda p: p.name)
            if not entry.name.startswith(".")
            and confined.folder_exists(entry)
            and confined.is_file(entry, CANVAS_FILE)
        ]

    def list_projects(
        self, live_runs: set[str], live_turn_projects: set[str]
    ) -> list[ProjectSummary]:
        """Every project with its status (R14). The caller gives the live
        sets — the store does not import the run manager or the Assistant:
        `live_runs` as `project/agent/run-id` (`RunManager.held_run_keys`),
        `live_turn_projects` the projects with a live Assistant turn. A
        project that goes away during the listing is left out, and so is a
        project whose history or run index cannot be read: one broken
        project must not make the list unusable."""
        found: list[ProjectSummary] = []
        for project_id in self.project_ids():
            try:
                found.append(self.project_summary(project_id, live_runs, live_turn_projects))
            except PathError:
                continue
            except OSError:
                log.warning("project %s left out of the list: its files cannot be read", project_id, exc_info=True)
        return found

    def project_summary(
        self, project_id: str, live_runs: set[str], live_turn_projects: set[str]
    ) -> ProjectSummary:
        """One project's status and the time it last changed (R14). Reads
        the run index and the history index; writes nothing."""
        self.project_root(project_id)
        prefix = f"{project_id}/"
        live = {key[len(prefix):] for key in live_runs if key.startswith(prefix)}
        runs = self.list_runs(project_id, live=live)
        newest = self.history_newest_at(project_id)
        stamps = [newest] if newest else []
        for run in runs:
            stamps += [at for at in (run.created_at, run.resumed_at, run.finished_at) if at]
        return ProjectSummary(
            id=project_id,
            changed_at=max(stamps) if stamps else None,
            status=_project_status(runs, project_id in live_turn_projects),
        )

    def get_project(self, project_id: str) -> ProjectView:
        root = self.project_root(project_id)
        canvas = read_canvas(root)
        templates: dict[str, list[OutputEntry]] = {}
        template_errors: dict[str, str] = {}
        for slug in self._agent_slugs(root):
            try:
                templates[slug] = self._template(root, slug)
            except PathError as exc:
                templates[slug] = []
                template_errors[slug] = exc.message
        # Refreshed once per agent here, then handed down: every Output
        # and `not_declared` ask the same question of it, and each refresh
        # stats every run.json the agent has.
        runs = {slug: self._run_index(project_id, root, slug) for slug in templates}
        nodes: list[NodeView] = []
        for node in canvas.nodes:
            view = self._node_view(root, node)
            nodes.append(view)
            slug = _agent_slug(node)
            if slug is not None:
                view.template_error = template_errors.get(slug)
                nodes += [
                    self._output_view(root, node, slug, entry, runs.get(slug, {}))
                    for entry in templates.get(slug, [])
                ]
        ids = {node.id for node in nodes}
        not_on_canvas, not_on_canvas_hidden = self._not_on_canvas(root, canvas)
        not_declared, not_declared_hidden = self._not_declared(root, canvas, templates, runs, nodes)
        return ProjectView(
            id=project_id,
            canvas=CanvasView(
                nodes=nodes,
                edges=[
                    EdgeView(
                        **edge.model_dump(),
                        status="ok" if edge.source in ids and edge.target in ids else "missing",
                    )
                    for edge in canvas.edges
                ],
            ),
            not_on_canvas=not_on_canvas,
            not_on_canvas_hidden=not_on_canvas_hidden,
            not_declared=not_declared,
            not_declared_hidden=not_declared_hidden,
        )

    def _node_view(self, root: Path, node: Node) -> NodeView:
        return NodeView(
            **node.model_dump(),
            label=PurePosixPath(node.path).name,
            status=_status_for(root, node),
        )

    def _template(self, root: Path, slug: str) -> list[OutputEntry]:
        """The agent's output template. Raises a PathError whose message is
        the one line the agent node shows (`template_error`) when agent.json
        is gone or does not parse — the canvas shows that agent with no
        Outputs and says why, rather than failing whole or saying nothing."""
        if not confined.is_file(root, f"agents/{slug}/agent.json"):
            raise PathError("not_found", f"agents/{slug}/agent.json is missing")
        try:
            return read_agent_settings(root, slug).outputs
        except PathError as exc:
            raise PathError(
                exc.code, f"{exc.message}: {exc.detail}" if exc.detail else exc.message
            ) from exc

    def _output_view(
        self, root: Path, agent: Node, slug: str, entry: OutputEntry, runs: dict[str, RunState]
    ) -> NodeView:
        """SPEC §2, design §5: an entry shows the file of the newest
        successful agent run, or of a newer successful stage run whose stage
        made it — a script run is never an answer of the workflow (Phase
        8C). One existence check per Output — `runs`, the agent's run index,
        answers which run that is, and whether the file is stale (§7)."""
        status, resolved, stale = "placeholder", None, None
        run_id = output_run(runs, slug, entry.name)
        if run_id is not None:
            candidate = f"{run_dir(slug, run_id)}/{entry.name}"
            if self._is_file(root, candidate):
                status, resolved = "ok", candidate
                stale = stale_note(runs, slug, run_id, entry.name)
        return NodeView(
            id=output_id(agent.id, entry.name),
            type="output",
            path=f"agents/{slug}/agent.json",
            parent=agent.id,
            label=entry.name,
            status=status,
            description=entry.description,
            resolved_path=resolved,
            stale=stale,
        )

    @staticmethod
    def _is_file(root: Path, relpath: str) -> bool:
        try:
            resolve_in_project(root, relpath)
            return confined.is_file(root, relpath)
        except PathError:
            return False

    def _not_on_canvas(self, root: Path, canvas: Canvas) -> tuple[list[str], int]:
        """Files under files/ that no node shows (SPEC §4, "Not on canvas"):
        a file the user copied in by hand, a folder dropped in whole, a
        file whose node was removed. A temp name is not listed. A name the
        app cannot use is not listed either, and is counted (SPEC §12)."""
        if not confined.is_dir(root, "files"):
            return [], 0
        shown = {node.path for node in canvas.nodes}
        return _usable(
            [
                path
                for path in confined.walk_files(root, "files")
                if path not in shown and not is_temp_path(path)
            ]
        )

    def _not_declared(
        self,
        root: Path,
        canvas: Canvas,
        templates: dict[str, list[OutputEntry]],
        runs: dict[str, dict[str, RunState]],
        views: list[NodeView],
    ) -> tuple[list[str], int]:
        """Files of a run that nothing on the canvas shows (SPEC §4, "Not
        declared"; D5): what the latest run of each agent produced that is
        neither a name of the output template nor declared by a stage
        (`finish_stage`) — both of those are shown already, on an Output
        and on a stage row — minus the runtime's own records and minus
        whatever an Output resolves to. Without it, what a run left
        undeclared would sit on disk invisible in the app, which is "the
        canvas never lies" failing in the quiet direction.

        Only the LATEST run of each kind per agent, deliberately: the newest
        agent run, the newest stage run and the newest script run (Phase 8C,
        Pass 8), so one kind does not hide what the run of another kind
        before it left. The files that a stage run copied in are declared
        paths of their stages (`declared_paths`), so a copy is never listed.
        A declared path is compared in its plain form (`plain_path`). Every
        run of every agent would grow without bound and bury today's work
        under last week's, and older runs are reachable from the Runs panel.
        A script run's stdout.txt and stderr.txt are the runtime's record of
        the script and stay out, as RUNTIME_OWNED does. A temp name is not
        listed. A name the app cannot use is not listed either, and is
        counted (SPEC §12).
        """
        found: list[str] = []
        for slug, template in templates.items():
            agent_runs = runs.get(slug, {})
            names = {entry.name for entry in template}
            for latest in _latest_run_ids(root, slug, agent_runs):
                state = agent_runs.get(latest)
                declared = {plain_path(p) for p in declared_paths(state)} if state else set()
                hidden = RUNTIME_OWNED | (
                    SCRIPT_STREAM_FILES if state is not None and state.kind == "script" else set()
                )
                folder = run_dir(slug, latest)
                found += [
                    f"{folder}/{name}"
                    for name, what in confined.listdir(root, folder)
                    if what == "file"
                    and name not in hidden
                    and name not in names
                    and f"{folder}/{name}" not in declared
                ]
        shown = {node.path for node in canvas.nodes} | {
            view.resolved_path for view in views if view.resolved_path is not None
        }
        return _usable([path for path in found if path not in shown and not is_temp_path(path)])

    # -- the run index (D3a) -------------------------------------------

    def _run_index(self, project_id: str, root: Path, agent: str) -> dict[str, RunState]:
        """Built on first use from the agent's run folders. A folder whose
        run.json is missing or does not parse is not a run the index can
        name — it is returned by nobody — but it stays indexed.

        The watcher reports a run folder coming or going, never a file
        changing under runs/ (SPEC §7.5), so a run.json edited by hand would
        keep its old state here until a restart (BUG-031). Each call
        therefore compares every indexed run.json's stamp with the one kept
        and re-reads the entries that moved on — a stat per run, no parse.
        Keeping the folders with no readable run.json is what lets a later
        write be seen: a run.json written back after a delete, the first
        run.json of a run whose folder came first, a fix to a broken one.
        A call costs a stat per run folder, so a caller that asks many
        questions of one agent calls this once (`get_project`)."""
        key = (project_id, agent)
        index = self._runs.get(key)
        if index is None:
            index = {}
            runs_root = runs_dir(agent)
            if confined.is_dir(root, runs_root):
                for name in _folders(root, runs_root):
                    index[name] = _read_indexed(root, agent, name)
            self._runs[key] = index
        else:
            for run_id, known in list(index.items()):
                state_file = f"{run_dir(agent, run_id)}/{RUN_STATE_FILE}"
                if _stamp(root, state_file) != known.stamp:
                    index[run_id] = _read_indexed(root, agent, run_id)
        return {run_id: known.state for run_id, known in index.items() if known.state is not None}

    def _drop_runs(self, project_id: str, agents: set[str] | None = None) -> None:
        """Forget the run index of these agents (every agent when None)."""
        for key in [k for k in self._runs if k[0] == project_id]:
            if agents is None or key[1] in agents:
                del self._runs[key]

    def _update_run_index(
        self, project_id: str, cmd: Command, result: CommandResult, tx: Tx
    ) -> None:
        """Keep the index in step with a write `apply` just made: a run's
        state and a deleted run are applied in place; any other write that
        touches an agent folder, its runs/, a run folder or a run.json — a
        rename, an undo, the watcher seeing a run folder come or go — drops
        the index of the agents it names, to be rebuilt from disk on next
        use."""
        if isinstance(cmd, WriteRunState):
            index = self._runs.get((project_id, cmd.agent))
            if index is not None:
                state_file = f"{run_dir(cmd.agent, cmd.run_id)}/{RUN_STATE_FILE}"
                index[cmd.run_id] = _IndexedRun(
                    stamp=_stamp(tx.root, state_file), state=cmd.state.model_copy(deep=True)
                )
            return
        if isinstance(cmd, DeleteRun):
            index = self._runs.get((project_id, cmd.agent))
            if index is not None:
                index.pop(cmd.run_id, None)
            return
        paths = [op.path for op in tx.ops] + [op.to for op in tx.ops if op.to] + result.refreshed
        agents = _run_index_agents(paths)
        if agents:
            self._drop_runs(project_id, agents)

    def read_file(
        self, project_id: str, relpath: str, *, max_bytes: int | None = None
    ) -> FileContent:
        """`max_bytes` refuses a larger file before a byte of it is read: the
        agent and Assistant read tools pass it, since the whole file is held
        in memory, decoded, on the event loop (security M-1).

        The size and the bytes come from one descriptor that `confined`
        opened without following a link (security C1)."""
        root = self.project_root(project_id)
        resolve_in_project(root, relpath)
        if confined.kind(root, relpath) not in ("file", "link"):
            raise PathError("not_found", f"{relpath!r} is not a file in this project")
        with confined.open_file(root, relpath) as handle:
            size = os.fstat(handle.fileno()).st_size
            if max_bytes is not None and size > max_bytes:
                raise PathError(
                    "file_too_large",
                    f"{relpath} is {size} bytes, more than the {max_bytes} bytes read_file "
                    "can open. Process it with a script instead.",
                )
            raw = handle.read()
        sha = sha256(raw)
        try:
            return FileContent(path=relpath, text=raw.decode("utf-8"), binary=False, sha=sha)
        except UnicodeDecodeError:
            return FileContent(path=relpath, text=None, binary=True, sha=sha)

    def read_bytes(self, project_id: str, relpath: str, *, max_bytes: int) -> bytes:
        """The raw-file route's one read (`GET /raw`, D8a): confined like
        every other read, never `open()` in the API layer.

        `max_bytes` bounds the read so a hostile or merely huge file is never
        pulled fully into memory before its size is judged.
        `fstat` is the cheap gate that catches the ordinary case; the read
        itself is then capped at `max_bytes + 1` bytes from the same handle,
        so a file that grows between the stat and the read (or any other way
        the stat could lie) is still caught rather than trusted past the
        limit. `confined` opened the handle without following a link.
        """
        root = self.project_root(project_id)
        resolve_in_project(root, relpath)
        if confined.kind(root, relpath) not in ("file", "link"):
            raise PathError("not_found", f"{relpath!r} is not a file in this project")
        oversize = PathError(
            "file_too_large", f"{relpath!r} is larger than the {max_bytes} byte limit"
        )
        with confined.open_file(root, relpath) as handle:
            if os.fstat(handle.fileno()).st_size > max_bytes:
                raise oversize
            data = handle.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise oversize
        return data

    # -- runs and agent settings --------------------------------------

    def read_run(
        self, project_id: str, agent: str, run_id: str, live: set[str] | None = None
    ) -> RunState:
        """One run's state, with `running` corrected to `interrupted` when no
        task is actually running it (CR-002 delta H).

        `live` holds `agent/run-id` strings (`RunManager.live_run_ids`,
        BUG-028) — never bare run ids, which are unique only within an agent.

        Derived on read and NEVER written back. A read that repairs state is a
        canvas that lies about when it was repaired; the run folder is the
        record, and this is only how it is reported.
        """
        root = self.project_root(project_id)
        validate_segment(agent)
        validate_segment(run_id)
        state_file = f"{run_dir(agent, run_id)}/{RUN_STATE_FILE}"
        resolve_in_project(root, state_file)
        if not confined.is_file(root, state_file):
            raise PathError("not_found", f"No run {run_id!r} for agent {agent!r}")
        state = read_run_state(root, agent, run_id)
        if state is None:
            raise PathError("not_found", f"{run_id}/{RUN_STATE_FILE} is not valid run state")
        return _as_read(state, f"{agent}/{run_id}", live)

    def list_runs(
        self, project_id: str, agent: str | None = None, live: set[str] | None = None
    ) -> list[RunState]:
        """Newest first, from the run index. A run folder with no run.json is
        skipped, not invented: it means a run was created and the backend
        died before its first write.

        `live` holds `agent/run-id` strings (see `read_run`, BUG-028).
        """
        root = self.project_root(project_id)
        if agent is not None:
            validate_segment(agent)
        agents = [agent] if agent else self._agent_slugs(root)
        found = [
            _as_read(state, f"{slug}/{run_id}", live)
            for slug in agents
            for run_id, state in self._run_index(project_id, root, slug).items()
        ]
        return sorted(found, key=lambda run: (run.created_at, run.run_id), reverse=True)

    def list_turns(
        self, project_id: str, live: set[str] | None = None
    ) -> list[TurnRecord]:
        """Every Assistant turn, oldest first by first appearance. A line
        that does not parse is skipped, not repaired — the file is the
        record. The last line for a turn_id wins (a `running` record
        superseded by its terminal line); a record still `running` whose id
        is not in `live` is returned as `interrupted` (the `read_run` rule,
        CR-002 delta H, applied to turns) — derived here and never written
        back."""
        root = self.project_root(project_id)
        if not confined.is_file(root, TRANSCRIPT):
            return []
        order: list[str] = []
        by_id: dict[str, TurnRecord] = {}
        for line in confined.read_bytes(root, TRANSCRIPT).split(b"\n"):
            parsed = parse_turn_line(line)
            if parsed is None:
                continue
            if parsed.turn_id not in by_id:
                order.append(parsed.turn_id)
            by_id[parsed.turn_id] = parsed
        return [_turn_as_read(by_id[turn_id], live) for turn_id in order]

    def list_turns_page(
        self,
        project_id: str,
        *,
        before: str | None = None,
        limit: int = 50,
        live: set[str] | None = None,
    ) -> tuple[list[TurnRecord], bool]:
        """`list_turns` paged from the end: the `limit` turns just older than
        `before` (the newest when None), oldest first, and whether older
        turns remain. Reads transcript.jsonl backwards in blocks and stops
        once the page and one turn past it are known, so opening the chat
        on a long transcript does not parse the whole file.

        The same answer as slicing `list_turns`, because a turn's lines sit
        together in the file: `turn_in_progress` allows one turn per project
        at a time, so meeting a new turn_id reading backwards means every
        turn met so far is whole. A line for a turn already met, further
        back, is an earlier line of it: the turn moves older, as `list_turns`
        orders by first appearance. Only a hand edit of this store-owned
        file could split a turn across a stop point."""
        root = self.project_root(project_id)
        order: list[str] = []  # newest first, by first appearance so far
        by_id: dict[str, TurnRecord] = {}  # the newest line wins
        if confined.is_file(root, TRANSCRIPT):
            with confined.open_file(root, TRANSCRIPT) as handle:
                for line in _lines_from_end(handle):
                    parsed = parse_turn_line(line)
                    if parsed is None:
                        continue
                    if parsed.turn_id in by_id:
                        order.remove(parsed.turn_id)
                        order.append(parsed.turn_id)
                        continue
                    by_id[parsed.turn_id] = parsed
                    order.append(parsed.turn_id)
                    if before is None or before in by_id:
                        start = 0 if before is None else order.index(before) + 1
                        if len(order) - start > max(limit, 0):
                            break
        if before is not None and before not in by_id:
            raise PathError("not_found", f"No turn {before!r} in this project")
        older = order[order.index(before) + 1 :] if before is not None else order
        page = older[:limit] if limit > 0 else []
        turns = [_turn_as_read(by_id[turn_id], live) for turn_id in reversed(page)]
        return turns, len(older) > len(page)

    def agent_settings(self, project_id: str, agent: str) -> AgentSettings:
        return read_agent_settings(self.project_root(project_id), agent)

    def agents_using_model(self, label: str) -> list[str]:
        """`<project>/<agent>` for every agent referencing this model label.

        Read-only, across every project: SPEC §8 says deleting a model in use
        prompts for a replacement, and it cannot prompt without knowing who. A
        project whose agent.json is unreadable is skipped rather than crashing
        the delete — one broken project must not make the registry unusable.
        """
        using: list[str] = []
        for project_id in self.project_ids():
            root = self.projects_root / project_id
            for slug in self._agent_slugs(root):
                try:
                    if self.agent_settings(project_id, slug).model == label:
                        using.append(f"{project_id}/{slug}")
                except PathError:
                    continue
        return sorted(using)

    def stage_folders(self, project_id: str, agent: str) -> list[str]:
        """Stage folder names in execution order.

        Order comes from the folder number prefix on disk, never from
        canvas.json's array order — the numbers ARE the order (SPEC §2), and a
        reorder renames folders rather than rewriting the canvas.
        """
        root = self.project_root(project_id)
        validate_segment(agent)
        workflow = f"agents/{agent}/{WORKFLOW_DIR}"
        if not confined.is_dir(root, workflow):
            raise PathError("not_found", f"Agent {agent!r} has no workflow")
        return [
            name
            for _, name in sorted(
                (parse_stage_folder(entry)[0], entry)
                for entry, what in confined.listdir(root, workflow)
                if what == "dir"
            )
        ]

    def list_dir(self, project_id: str, relpath: str) -> FolderNames:
        """Project-relative paths of a folder's direct children, folders marked
        with a trailing slash. Not recursive: a listing the agent asked for
        should be one it can read, and a workspace after ten iterations is not.
        A name the app cannot use is left out and counted in `skipped`.
        """
        root = self.project_root(project_id)
        resolve_in_project(root, relpath)
        if not confined.is_dir(root, relpath):
            raise PathError("not_found", f"{relpath!r} is not a folder in this project")
        # From the normalized path, not the caller's string: `agents/a/` and
        # `.` would otherwise yield `agents/a//x` and `./x`.
        normalized = normalize_relpath(relpath).as_posix()
        prefix = "" if normalized == "." else f"{normalized}/"
        paths: list[str] = []
        skipped = 0
        for name, what in confined.listdir(root, relpath):
            if is_usable_relpath(f"{prefix}{name}"):
                paths.append(f"{prefix}{name}" + ("/" if what == "dir" else ""))
            else:
                skipped += 1
        return FolderNames(paths=sorted(paths), skipped=skipped)

    def walk_dir(self, project_id: str, relpath: str, *, max_entries: int) -> FolderWalk:
        """A folder's contents breadth first, each level sorted and marked as
        `list_dir` marks it, at most `max_entries`; the flag says whether the
        walk stopped there. A folder reached through a symlink is listed by
        its own name and never entered, so names from another scope never
        come back (security L-4). For a stage context's run-folder list.
        A link is listed without the folder mark: the store does not look
        through it to see what it points at. A name the app cannot use is
        left out, counted in `skipped` and, for a folder, not entered."""
        root = self.project_root(project_id)
        resolve_in_project(root, relpath)
        if not confined.is_dir(root, relpath):
            raise PathError("not_found", f"{relpath!r} is not a folder in this project")
        listed: list[str] = []
        skipped = 0
        pending = [normalize_relpath(relpath).as_posix()]
        while pending:
            prefix = pending.pop(0)
            try:
                children = confined.listdir(root, prefix)
            except (PathError, FileNotFoundError, NotADirectoryError):
                continue  # became a link or went away since it was listed
            for name, what in children:
                if not is_usable_relpath(f"{prefix}/{name}"):
                    skipped += 1
                    continue
                if len(listed) == max_entries:
                    return FolderWalk(listed, True, skipped)
                listed.append(f"{prefix}/{name}" + ("/" if what == "dir" else ""))
                if what == "dir":
                    pending.append(f"{prefix}/{name}")
        return FolderWalk(listed, False, skipped)

    def list_folder(self, project_id: str, relpath: str) -> FolderListing:
        """One folder of the Files panel (SPEC §4, R13): its direct
        children, files and folders only, in the Inputs and Workflow scopes.
        A link is not listed and never entered; a store-owned name and a
        temp name are not listed. A folder's `items` counts what its own
        listing gives. At most INDEX_MAX_ENTRIES entries, and a folder's
        `items` stops at the same number; the scan of a folder stops after
        LISTING_SCAN_FACTOR times that many names, hidden ones included.
        `truncated` says the folder holds more than the listing gives."""
        root = self.project_root(project_id)
        folder = _scoped(relpath)
        resolve_in_project(root, folder)
        if not confined.is_dir(root, folder):
            raise PathError("not_found", f"{folder!r} is not a folder in this project")

        def listed(parent: str) -> Callable[[str, confined.Kind], bool]:
            return lambda name, what: what in ("file", "dir") and _shown(f"{parent}/{name}")

        hidden = 0

        def kept(name: str, what: confined.Kind) -> bool:
            nonlocal hidden
            if what in ("file", "dir") and not is_usable_relpath(f"{folder}/{name}"):
                hidden += 1
                return False
            return listed(folder)(name, what)

        entries: list[ListingEntry] = []
        examine = LISTING_SCAN_FACTOR * INDEX_MAX_ENTRIES
        found_all, truncated = confined.scan_capped(
            root, folder, limit=INDEX_MAX_ENTRIES, examine=examine, keep=kept
        )
        for name, what, found in found_all:
            path = f"{folder}/{name}"
            items = None
            if what == "dir":
                try:
                    items = confined.count_capped(
                        root, path, limit=INDEX_MAX_ENTRIES, examine=examine, keep=listed(path)
                    )
                except (PathError, FileNotFoundError, NotADirectoryError):
                    continue  # it became a link or went away after the scan
            entries.append(
                ListingEntry(
                    name=name,
                    path=path,
                    kind=what,
                    size=found.st_size if what == "file" else None,
                    modified_at=_iso(found.st_mtime_ns),
                    items=items,
                )
            )
        return FolderListing(path=folder, entries=entries, hidden=hidden, truncated=truncated)

    def file_index(self, project_id: str, root: str) -> FileIndex:
        """Every file below one scope root (the `@` list, the Files panel's
        search), project-relative and sorted, at most INDEX_MAX_ENTRIES. A
        link is never entered; store-owned and temp names are left out."""
        if root not in SCOPE_ROOTS:
            raise PathError(
                "invalid_name", f"{root!r} is not an index root: use files, agents or environment"
            )
        project = self.project_root(project_id)
        if not confined.is_dir(project, root):
            raise PathError("not_found", f"{root}/ is not a folder in this project")
        paths, truncated = confined.walk_files_capped(
            project, root, limit=INDEX_MAX_ENTRIES, skip=lambda rel: not _shown(rel)
        )
        return FileIndex(root=root, paths=paths, truncated=truncated)

    def read_range(
        self, project_id: str, relpath: str, offset: int, length: int = RANGE_MAX_BYTES
    ) -> FileRange:
        """A part of a file as text (the Console, R8; a thumbnail's head,
        R10). `offset` below 0 reads the last -offset bytes (at most the
        cap); `length` is from RANGE_MIN_BYTES to RANGE_MAX_BYTES. The text
        starts and ends on whole UTF-8 characters, and `end` says where the
        next read starts. A store-owned path is refused; `confined` follows
        no link and opens only a regular file."""
        if length < RANGE_MIN_BYTES:
            # The route refuses it too (422); this keeps a negative length
            # away from `read`, which would then read the whole file.
            raise PathError(
                "invalid_name",
                f"A range read needs a length of at least {RANGE_MIN_BYTES} bytes, not {length}",
            )
        root = self.project_root(project_id)
        path = normalize_relpath(relpath).as_posix()
        if is_store_owned(path):
            raise PathError(
                "store_owned", f"{path!r} is managed by the project store and is not read here"
            )
        resolve_in_project(root, path)
        # Exactly the bytes asked for. A character cut at the end of the
        # window is left out: the text is shorter and `end` says where the
        # next read starts. Four bytes hold one whole character, so `end`
        # moves past `offset` unless the file ends inside a character.
        want = min(length, RANGE_MAX_BYTES)
        with confined.open_file(root, path) as handle:
            size = os.fstat(handle.fileno()).st_size
            start = max(0, size - min(-offset, want)) if offset < 0 else min(offset, size)
            handle.seek(start)
            data = handle.read(want)
        skip = 0
        if start > 0:
            while skip < min(3, len(data)) and data[skip] in _CONTINUATION:
                skip += 1
        text, used = _decode_whole(data[skip:])
        return FileRange(
            path=path, offset=start + skip, size=size, text=text, end=start + skip + used
        )

    def list_script_made(
        self, project_id: str, agent: str, run_id: str, *, max_entries: int
    ) -> ScriptMade:
        """The files a script run made: the names of the regular files
        directly in its run folder, less the runtime's records (run.json,
        run-report.md, run.log, stdout.txt, stderr.txt) — what the
        `not_declared` counts. At most `max_entries`, sorted; the flag
        says there are more. A name the app cannot use is left out and
        counted in `hidden` (SPEC §12), over the names the scan examined."""
        validate_segment(agent)
        validate_segment(run_id)
        root = self.project_root(project_id)
        folder = run_dir(agent, run_id)
        resolve_in_project(root, folder)
        if not confined.is_dir(root, folder):
            raise PathError("not_found", f"No run {run_id!r} for agent {agent!r}")
        records = RUNTIME_OWNED | SCRIPT_STREAM_FILES
        hidden = 0

        def skip(name: str) -> bool:
            nonlocal hidden
            if not is_usable_relpath(f"{folder}/{name}"):
                hidden += 1
                return True
            return name in records

        names, truncated = confined.files_capped(root, folder, skip=skip, limit=max_entries)
        return ScriptMade(names, truncated, hidden)

    def file_exists(self, project_id: str, relpath: str) -> bool:
        root = self.project_root(project_id)
        resolve_in_project(root, relpath)
        return confined.is_file(root, relpath)

    def regular_file_sizes(self, project_id: str, relpaths: list[str]) -> dict[str, int | None]:
        """The size of each path that is a regular file, else None: a
        missing path, a link at any component, a folder or a special file.
        Nothing is followed (`confined.lstat`). A path over the system's
        length limit, or over `MAX_RELPATH_BYTES`, is None too: no file can
        be there. The stage-run planner reads its sources with this before a
        start (Pass 8). A name the app cannot use raises, as everywhere."""
        root = self.project_root(project_id)
        sizes: dict[str, int | None] = {}
        for relpath in relpaths:
            if is_too_long(relpath):
                sizes[relpath] = None
                continue
            normalize_relpath(relpath)
            try:
                found = confined.lstat(root, relpath)
            except PathError:
                found = None  # a link at a folder of the path
            except OSError as exc:
                if exc.errno != errno.ENAMETOOLONG:
                    raise
                found = None
            sizes[relpath] = (
                found.st_size if found is not None and stat.S_ISREG(found.st_mode) else None
            )
        return sizes

    async def import_from_project(
        self, target: str, source: str, paths: list[str], into: str, author: Author
    ) -> CommandResult:
        """Copy files of another project into `into` of `target` (SPEC §4
        Import, R9): one `ImportFiles`, one entry. The files land flat: each
        keeps its name only. Every source path is checked by name
        (`assert_import_source`, `resolve_in_project`) and read through
        `confined`, which follows no link at any component: a link in the
        source project — out of it, into the target or inside it — is
        refused (RF2). All sources are read, against the caps, before the
        one write, so a refusal writes nothing."""
        validate_project_id(target)
        validate_project_id(source)
        if source == target:
            raise PathError(
                "import_source",
                "A project cannot import from itself. Rename the file to move it in the project.",
            )
        assert_import_target(normalize_relpath(into).as_posix())
        self.project_root(target)
        source_root = self.project_root(source)
        if not paths:
            raise PathError("invalid_name", "An import names at least one file")
        caps = ImportCaps()
        files: list[ImportedFile] = []
        for relpath in paths:
            path = normalize_relpath(relpath).as_posix()
            assert_import_source(path)
            resolve_in_project(source_root, path)
            caps.next_file(path)
            files.append(
                ImportedFile(path=PurePosixPath(path).name, content=_read_capped(source_root, path, caps))
            )
        return await self.apply(
            ImportFiles(project=target, into=into, files=files, source=source), author
        )

    async def export_snapshot(
        self, project_id: str, scanner: KeyScanner, *, app_version: str
    ) -> ExportSnapshot:
        """Write the export zip of a project into the export area (SPEC §3,
        Pass 5) and give its file name and facts. The zip is one moment of
        the project: it is written under the project lock, so no command of
        the app changes the project during it. Raises export_refused (a key,
        a user-info URL, a content an import would refuse) or
        export_no_space; then no export file stays."""
        async with self._hold((project_id,)):
            # The _hold rule (I2): nothing below suspends. The walk, the
            # free-space check, the reads, the key scan and the zip write
            # are synchronous, so no other command waits at this lock and
            # no undo or redo works from a stale read.
            root = self.project_root(project_id)
            plan = plan_export(root, project_id)
            needed = (
                plan.content_bytes
                + EXPORT_ENTRY_OVERHEAD_BYTES * len(plan.entries)
                + EXPORT_SPACE_MARGIN_BYTES
            )
            if self.exports.free_bytes() < needed:
                raise PathError(
                    "export_no_space",
                    "There is not enough free space for the export file. "
                    "Free space in the app container, then export.",
                )
            name, out = self.exports.create()
            try:
                with out:
                    facts = write_export(
                        root, project_id, plan, out, scanner, app_version=app_version, now=_now()
                    )
            except BaseException:
                self.exports.remove(name)
                raise
        return ExportSnapshot(name, facts)

    # -- the project import (Pass 5) ------------------------------------

    async def import_project(self, upload: BinaryIO, author: Author) -> ImportResult:
        """Import the export in `upload` as a new project (SPEC §3, Pass 5).
        One import at a time. A thread reads the zip and writes a staging
        folder that no lock covers (it is private to this import); then one
        `ImportProject` through `apply` moves it to a new id in one step
        (L1). The import writes no history entry and starts no Sync (H1).

        A cancel (a dropped upload, a closed client) cannot stop a thread:
        it sets `cancelled`, which the thread checks at each block, and the
        import stays "running" until the thread has ended and its staging
        folder is gone."""
        if self._importing:
            raise PathError(
                "import_busy", "Another project import is running. Import this file when it has ended."
            )
        self._importing = True
        cancelled = threading.Event()
        name: str | None = None
        handed_off = moved = False
        work = asyncio.ensure_future(asyncio.to_thread(self._stage, upload, cancelled))
        try:
            try:
                name, identity, plan = await asyncio.shield(work)
            except asyncio.CancelledError:
                cancelled.set()
                work.add_done_callback(self._end_cancelled_import)
                handed_off = True
                raise
            result = await self.apply(
                ImportProject(staging=name, staging_identity=identity, name=plan.manifest.project),
                author,
            )
            moved = True
        finally:
            if not handed_off:
                try:
                    if name is not None and not moved:
                        # Up to 5,000 files: never on the event loop.
                        await asyncio.shield(asyncio.to_thread(self._remove_staging, name))
                finally:
                    self._importing = False
        assert result.project_id is not None
        return ImportResult(
            project_id=result.project_id,
            agents=[
                ImportedAgent(agent=agent, model=model) for agent, model in sorted(plan.agents.items())
            ],
        )

    def _end_cancelled_import(self, work: asyncio.Future) -> None:
        """The done callback of a cancelled import's thread. When the thread
        made its staging folder with no error (on an error it removes its
        own), a second thread removes the folder, and the import ends when
        that removal has ended. Else the import ends now."""
        try:
            if not work.cancelled() and work.exception() is None:
                name = work.result()[0]
                removal = asyncio.ensure_future(asyncio.to_thread(self._remove_staging, name))
                removal.add_done_callback(self._end_import)
                return
        except BaseException:
            self._importing = False
            raise
        self._importing = False

    def _end_import(self, removal: asyncio.Future) -> None:
        self._importing = False
        if not removal.cancelled() and removal.exception() is not None:
            log.error("the removal of a staging folder failed", exc_info=removal.exception())

    def _stage(
        self, upload: BinaryIO, cancelled: threading.Event
    ) -> tuple[str, tuple[int, int], ImportPlan]:
        """In a thread: check the zip directory (M1) before `ZipFile()`,
        plan the import, then write the staging folder. Takes no lock and
        touches no state of the store. Removes its own staging folder on
        any error. Gives the staging folder's name, its `(st_dev, st_ino)`
        and the plan."""
        read_zip_directory(upload)
        try:
            zf = zipfile.ZipFile(upload)
        except (*ZIP_READ_ERRORS, zipfile.LargeZipFile) as exc:
            raise PathError(
                "import_refused", "This file is not a zip that the app can read. Nothing was imported."
            ) from exc
        with zf:
            plan = plan_import(zf)
            if cancelled.is_set():
                raise ImportCancelled()
            with import_os_errors(STAGING_DIR):
                name, staging, identity = self._new_staging()
            try:
                stage_import(
                    staging,
                    zf,
                    plan,
                    mirror_cap=self.defaults.history_mirror_cap_bytes,
                    cancelled=cancelled,
                )
            except BaseException:
                self._remove_staging(name)
                raise
        return name, identity, plan

    def _new_staging(self) -> tuple[str, Path, tuple[int, int]]:
        """A new staging folder, `.wocai-staging/<128-bit hex>/` in the
        projects root (H2): an exclusive `mkdir`, 0755. A project id never
        starts with a dot, so neither the watcher nor the API nor the picker
        takes it as a project. Gives its name, its path and its
        `(st_dev, st_ino)`, which the final move checks."""
        with suppress(FileExistsError):
            confined.make_folder(self.projects_root, STAGING_DIR)
        if not confined.folder_exists(self.projects_root / STAGING_DIR):
            raise PathError(
                "path_outside_project", f"{STAGING_DIR} is not a folder. Remove it in VS Code."
            )
        name = secrets.token_hex(16)
        # `make_folder` opens .wocai-staging with O_NOFOLLOW: a link put
        # there after the check above is refused.
        made = confined.make_folder(self.projects_root, f"{STAGING_DIR}/{name}")
        return name, self.projects_root / STAGING_DIR / name, (made.st_dev, made.st_ino)

    @contextmanager
    def _staging_fd(self) -> Iterator[int | None]:
        """A descriptor of `.wocai-staging`, opened O_NOFOLLOW; None when
        there is none, or when a link or a file is at its name (never
        followed)."""
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        root_fd = os.open(self.projects_root, flags)
        fd: int | None
        try:
            fd = os.open(STAGING_DIR, flags, dir_fd=root_fd)
        except OSError:  # missing, a link (ELOOP) or a file (ENOTDIR)
            fd = None
        finally:
            os.close(root_fd)
        try:
            yield fd
        finally:
            if fd is not None:
                os.close(fd)

    def _remove_staging(self, name: str) -> None:
        """Remove one staging folder; a missing one is fine. shutil's
        descriptor-based walk never follows a link. It runs in a `finally`
        or after an error, so a failed removal is logged, not raised: the
        error of the import is what the caller must see, and the startup
        sweep removes what stays."""
        try:
            with self._staging_fd() as fd:
                if fd is None:
                    return
                with suppress(FileNotFoundError):
                    shutil.rmtree(name, dir_fd=fd)
        except OSError:
            log.exception("could not remove the staging folder %s of an import", name)

    def sweep_staging(self) -> int:
        """At startup: remove what a crash left in `.wocai-staging` (every
        name in it), and give how many names went. A link there is removed
        as a link, never followed. A name that it cannot remove is logged
        and stays; the sweep goes on. It never raises an OSError: it runs at
        startup. Does nothing while an import runs."""
        if self._importing:
            return 0
        removed = 0
        try:
            with self._staging_fd() as fd:
                if fd is None:
                    return 0
                with os.scandir(fd) as entries:
                    found = [(entry.name, entry.is_dir(follow_symlinks=False)) for entry in entries]
                for name, is_folder in found:
                    try:
                        if is_folder:
                            shutil.rmtree(name, dir_fd=fd)
                        else:
                            os.unlink(name, dir_fd=fd)
                    except FileNotFoundError:
                        continue
                    except OSError:
                        # A script can make a folder that the app cannot
                        # empty (mode 0555): the app must start all the same.
                        log.exception("the sweep could not remove %s/%r", STAGING_DIR, name)
                        continue
                    removed += 1
        except OSError:
            log.exception("the sweep of %s failed", STAGING_DIR)
        return removed

    # -- the environment (Phase 8C) -------------------------------------

    def read_environment(self, project_id: str) -> EnvironmentFiles:
        """What the environment's files say: the hash of requirements.in, of
        requirements.txt and of the requirements.in its header names, and
        the sync logs. Only reads; whether the pins are current, and whether
        the worker's venv matches them, the caller decides."""
        root = self.project_root(project_id)
        requirements = _file_facts(root, ENV_IN)
        in_sha = requirements.sha if requirements is not None else None
        pins = _file_facts(root, ENV_TXT)
        txt_sha = txt_in_sha = None
        if pins is not None:
            txt_sha = pins.sha
            # The worker's rule: pins that are not UTF-8 name no requirements.in.
            named = _PINS_HEAD.match(pins.head) if pins.utf8 else None
            txt_in_sha = named.group(1).decode("ascii") if named is not None else None
        logs: list[EnvLogInfo] = []
        if confined.is_dir(root, ENV_LOGS):
            for name, what in confined.listdir(root, ENV_LOGS):
                usable = what == "file" and is_usable_relpath(f"{ENV_LOGS}/{name}")
                info = _env_log_info(root, name) if usable else None
                if info is not None:
                    logs.append(info)
        logs.sort(key=_env_log_order, reverse=True)
        return EnvironmentFiles(
            in_sha256=in_sha, txt_sha256=txt_sha, txt_in_sha256=txt_in_sha, logs=logs
        )

    # -- history --------------------------------------------------------

    def history(self, project_id: str) -> HistoryIndex:
        root = self.project_root(project_id)
        index = self._history_index.get(project_id)
        if index is None:
            index = self._history_index[project_id] = HistoryIndex(root)
        return index

    def history_newest_at(self, project_id: str) -> str | None:
        """The time of the project's newest history entry, or None with no
        entry. A project whose history is not loaded gives it from the end of
        the log file: the list of projects must not parse every log to say
        when each project changed. A log whose last lines give no entry is
        read whole by the loader, which skips what it cannot parse."""
        index = self._history_index.get(project_id)
        if index is None:
            at = LogFile(self.project_root(project_id)).newest_at()
            if at is not None:
                return at
            index = self.history(project_id)
        return index.entries[-1].at if index.entries else None

    def history_status(self, project_id: str) -> Cursor:
        return self.history(project_id).cursor()

    def mirror(self, project_id: str) -> Mirror:
        """The project's last-known disk state (history/mirror.json), loaded
        once and kept in step with every write `apply` makes."""
        m = self._mirrors.get(project_id)
        if m is None:
            m = self._mirrors[project_id] = Mirror(
                self.project_root(project_id),
                self.history(project_id).blobs,
                self.defaults.history_mirror_cap_bytes,
            )
            m.load()
        return m

    async def scan_mirror(self, project_id: str) -> tuple[list[str], bool]:
        """The watcher's startup scan of one project: the surface paths
        that differ from the mirror, and whether this is the first scan
        (no mirror yet, or one that did not parse). Under the project lock:
        an `in_thread` command changes the mirror in its worker thread, so
        every reader of the mirror holds the lock (security Low-B)."""
        async with self._hold((project_id,)):
            mirror = self.mirror(project_id)
            first_scan = mirror.unreadable or (not mirror.state and not mirror.exists())
            return mirror.scan(), first_scan

    def forget_history(self, project_id: str) -> None:
        """After a rename or delete: the index, the mirror and the run index
        belong to a folder that moved."""
        self._history_index.pop(project_id, None)
        self._mirrors.pop(project_id, None)
        self._drop_runs(project_id)

    def _history_blob_cap(self) -> int:
        return self.defaults.history_blob_cap_bytes

    async def undo(
        self,
        project_id: str,
        author: Author,
        *,
        expect: str | None = None,
        force: bool = False,
        guard: RevertGuard | None = None,
    ) -> tuple[HistoryEntry, ProjectView]:
        cursor = self.history_status(project_id)
        if cursor.undo is None:
            raise PathError("nothing_to_undo", "Nothing to undo")
        if expect is not None and cursor.undo.id != expect:
            raise PathError(
                "history_out_of_date", "History moved since this button was drawn — look again"
            )
        return await self._revert(
            project_id, author, [cursor.undo], force=force, redo=False, guard=guard
        )

    async def redo(
        self,
        project_id: str,
        author: Author,
        *,
        expect: str | None = None,
        force: bool = False,
        guard: RevertGuard | None = None,
    ) -> tuple[HistoryEntry, ProjectView]:
        cursor = self.history_status(project_id)
        if cursor.redo is None:
            raise PathError("nothing_to_redo", "Nothing to redo")
        if expect is not None and cursor.redo.id != expect:
            raise PathError(
                "history_out_of_date", "History moved since this button was drawn — look again"
            )
        return await self._revert(
            project_id, author, [cursor.redo], force=force, redo=True, guard=guard
        )

    async def undo_range(
        self, project_id: str, author: Author, *, from_entry_id: str, force: bool = False
    ) -> tuple[HistoryEntry, ProjectView]:
        """Every live reversible entry from the head back to `from_entry_id`,
        as one revert — how an Assistant turn is undone as a block (CR-004
        delta 5). agent_run entries in the range are records and are skipped;
        their files are what the conflict check protects."""
        chosen = self._range_from(project_id, from_entry_id)
        return await self._revert(project_id, author, chosen, force=force, redo=False)

    def _range_from(self, project_id: str, from_entry_id: str) -> list[HistoryEntry]:
        index = self.history(project_id)
        if from_entry_id not in index.by_id:
            raise PathError("not_found", f"No history entry {from_entry_id!r}")
        undone = undone_ids(index.entries)
        start = next(i for i, e in enumerate(index.entries) if e.id == from_entry_id)
        chosen = [
            e
            for e in index.entries[start:]
            if not e.undo_of and e.reversible and e.id not in undone
        ]
        if not chosen:
            raise PathError("nothing_to_undo", "Nothing left to undo from that point")
        return chosen

    def turn_range(self, project_id: str, turn_id: str) -> list[HistoryEntry]:
        """What undoing `turn_id` reverts: every live reversible entry from
        the turn's first one to the head — the turn's own and whatever
        landed after them — so a guard can see every agent the revert
        touches, not only the turn's."""
        index = self.history(project_id)
        mine = [e for e in index.entries if e.author.kind == "assistant" and e.author.id == turn_id and not e.undo_of]
        undone = undone_ids(index.entries)
        if not any(e.reversible and e.id not in undone for e in mine):
            raise PathError("nothing_to_undo", f"Turn {turn_id} left nothing to undo")
        return self._range_from(project_id, mine[0].id)

    async def undo_turn(
        self,
        project_id: str,
        author: Author,
        *,
        turn_id: str,
        force: bool = False,
        guard: RevertGuard | None = None,
    ) -> tuple[HistoryEntry, ProjectView]:
        """CR-004 delta 5: the turn and everything undoable after it, as one revert."""
        chosen = self.turn_range(project_id, turn_id)
        return await self._revert(project_id, author, chosen, force=force, redo=False, guard=guard)

    async def reconcile_folder(
        self, project_id: str, relpath: str, author: Author
    ) -> CommandResult | None:
        """Bring one folder's files into history under `author`: every file
        under `relpath` on disk plus every mirrored file that was there. A
        run calls this on its own workspace before it lets go of its task,
        so a script's late write is the run's record — and the watcher's
        later event for it hashes equal to the mirror and is an echo.
        Returns None when nothing had changed."""
        result = await self.apply(ReconcileDiskChange(project=project_id, paths=[relpath]), author)
        return None if result.noop else result

    async def _revert(
        self,
        project_id: str,
        author: Author,
        entries: list[HistoryEntry],
        *,
        force: bool,
        redo: bool,
        guard: RevertGuard | None = None,
    ) -> tuple[HistoryEntry, ProjectView]:
        """One Revert over `entries`, newest first. Returns the entry `apply`
        just appended — the Revert itself — and the fresh project view.
        `seen_seq` lets `apply` see, under the lock, whether the log moved
        after `entries` were picked (`_fresh_revert`); `apply` then does the
        caller's `guard` again (`Revert.guard`)."""
        index = self.history(project_id)
        cmd = Revert(
            project=project_id,
            entries=entries,
            seen_seq=index.next_seq,
            force=force,
            redo=redo,
            guard=guard,
        )
        await self.apply(cmd, author)
        return index.entries[-1], self.get_project(project_id)

    def _agent_slugs(self, root: Path) -> list[str]:
        if not confined.is_dir(root, "agents"):
            return []
        return _folders(root, "agents")

    @asynccontextmanager
    async def _hold(self, project_ids: tuple[str, ...]):
        """Hold every lock the command needs, acquired in a stable order.

        One keyspace for lifecycle and canvas commands alike, so deleting a
        project cannot interleave with a canvas transaction on that same
        project. Sorting the ids makes deadlock impossible when a command
        touches two projects at once (RenameProject touches both ends).

        `apply` rests on one more thing: nothing suspends inside the lock
        (the handlers, the log append and the cursor are synchronous), and
        `_notify` does not suspend either (`hub.broadcast` is `put_nowait`).
        So from the cursor and `expect` reads `undo`/`redo` make before the
        lock, through the write, to the frame, no other command runs in
        between — which is what makes those reads and the `later` list
        safe, and keeps frames in the order of the entries. An `await` that
        yields inside `apply` would break that.

        The one exception is a command with `in_thread` (`CopyRunFiles`,
        P3, and `SaveCopy`): `apply` awaits its handler's thread inside the lock, for
        seconds. Then a queue forms at the lock, and the commands queued in
        front of a revert run between its reads and its handler. So the
        reads before the lock are no longer enough: `apply` checks a Revert
        again under the lock (`_fresh_revert`). It refuses the revert with
        history_out_of_date when an undoable entry or a revert came after
        the pick, and builds `later` from the log as the lock sees it. A
        run's records in between do not move the cursor and do not make a
        revert stale, so `apply` then does the route's guard again
        (`Revert.guard`): a turn, a sync or a run that started while the
        revert waited refuses it with the code of that guard. After the
        thread, nothing suspends up to the frame, so the frames stay in the
        order of the entries.
        """
        async with AsyncExitStack() as stack:
            for project_id in sorted(set(project_ids)):
                await stack.enter_async_context(self._locks[project_id])
            yield

    async def apply(self, cmd: Command, author: Author) -> CommandResult:
        """The one write path. Every mutation in the app arrives here."""
        project_handler = PROJECT_HANDLERS.get(type(cmd))
        canvas_handler = CANVAS_HANDLERS.get(type(cmd))
        file_handler = FILE_HANDLERS.get(type(cmd))
        if project_handler is None and canvas_handler is None and file_handler is None:
            raise PathError("not_found", f"No handler for {type(cmd).__name__}")

        partial: tuple[HistoryEntry, Cursor, set[str], CommandResult] | None = None
        cancelled = False
        try:
            async with self._hold(cmd.locked_projects()):
                if project_handler is not None:
                    result = project_handler(self.projects_root, cmd)
                    project_id = result.project_id or getattr(cmd, "project", None)
                    if isinstance(cmd, (RenameProject, DeleteProject)):
                        self.forget_history(cmd.project)
                    if isinstance(cmd, ImportProject) and project_id is not None:
                        # The import wrote the new folder's mirror itself
                        # (I1); nothing cached for this id may stand in for it.
                        self.forget_history(project_id)
                    if isinstance(cmd, CreateProject) and project_id is not None:
                        # The scaffold's canvas.json and requirements.in are the
                        # app's own writes: the mirror must know them, or the
                        # watcher's echo of them would read as a disk edit.
                        mirror = self.mirror(project_id)
                        mirror.refresh("canvas.json")
                        mirror.refresh(ENV_IN)
                        mirror.save()
                    entry = cursor = None
                    undone: set[str] = set()
                else:
                    project_id = cmd.project  # type: ignore[attr-defined]
                    root = self.project_root(project_id)
                    index = self.history(project_id)
                    if isinstance(cmd, Revert):
                        # Under the lock: the pick was made before it (I2),
                        # and the guard of the route too (a turn, a sync or
                        # a run can start while the revert waits behind a copy).
                        cmd = _fresh_revert(index, cmd)
                        if cmd.guard is not None:
                            cmd.guard(cmd.entries)
                    capture = author.kind in UNDOABLE_KINDS and type(cmd) not in NEVER_UNDOABLE
                    mirror = self.mirror(project_id)
                    tx = Tx(
                        root=root,
                        blobs=index.blobs,
                        capture=capture,
                        blob_cap=self._history_blob_cap(),
                        mirror=mirror,
                    )
                    canvas_ops = []
                    mirrored = False
                    try:
                        if file_handler is not None and type(cmd).in_thread:
                            # P3: a copy of up to 1 GiB must not stop the event
                            # loop. The handler runs in a worker thread, under the
                            # lock; a cancel waits for the thread (the lock is
                            # never released while it writes), the entry is
                            # recorded as usual, then CancelledError is raised.
                            # The mirror follows the writes in the same thread.
                            done, cancelled = await _run_to_end(
                                asyncio.get_running_loop().run_in_executor(
                                    None,
                                    functools.partial(_handle_in_thread, file_handler, tx, cmd, mirror),
                                )
                            )
                            result = done.result()
                            mirrored = True
                        elif file_handler is not None:
                            # Holds the project lock like any other command, but skips
                            # the read_canvas / write_canvas round trip: these commands
                            # write files and cannot change the graph.
                            result = file_handler(tx, cmd)
                        else:
                            before = read_canvas(root)
                            canvas = before.model_copy(deep=True)
                            result = canvas_handler(tx, canvas, cmd)
                            write_canvas(root, canvas)
                            canvas_ops = canvas_diff(before, canvas)
                            mirror.refresh("canvas.json")
                    except Exception as exc:  # noqa: BLE001 — re-raised below
                        # BUG-014 (CR-005 delta 11): the writes Tx made before
                        # the handler gave up are on disk. The log must not
                        # lag disk, so they become a partial entry — one Undo
                        # is the rollback. The original error still propagates.
                        # What it wrote may be a run folder: the run index is
                        # rebuilt from disk rather than trusted.
                        if tx.ops:
                            self._drop_runs(project_id)
                        partial = self._record_partial(index, mirror, tx, cmd, author, capture, exc)
                        if cancelled:
                            # The task was cancelled during the thread: it ends
                            # cancelled; the handler's error is the cause.
                            raise asyncio.CancelledError from exc
                        raise
                    self._update_run_index(project_id, cmd, result, tx)
                    # The mirror follows every surface path this command wrote,
                    # under the same lock, so the watcher's echo of the write
                    # hashes equal and is dropped. ReconcileDiskChange refreshed
                    # in its handler; a second read here could swallow an edit
                    # that landed in between.
                    if isinstance(cmd, ReconcileDiskChange):
                        canvas_ops = _canvas_ops_for_disk_edit(root, index.blobs, tx.ops)
                    elif not mirrored:
                        mirror.update_from_ops(tx.ops)
                    if mirror.dirty:
                        mirror.save()
                    entry = cursor = None
                    undone = set()
                    logged = (
                        type(cmd) not in TRAIL_COMMANDS
                        and not _is_trail_append(cmd)
                        and not result.noop
                        # A disk change under runs/ refreshes the canvas but is
                        # a run's record, not an edit: no op, no entry.
                        and not (isinstance(cmd, ReconcileDiskChange) and not tx.ops)
                    )
                    if logged:
                        # Inside the lock, after the write it describes: two commands
                        # on one project cannot log in the opposite order to their
                        # writes. Blob → disk → canvas → log line: a blob with no
                        # entry is garbage the pruner collects; an entry with no
                        # blob cannot happen.
                        entry = build_entry(
                            seq=index.next_seq,
                            at=_now(),
                            author=author,
                            cmd=cmd,
                            result=result,
                            file_ops=tx.ops,
                            canvas_ops=canvas_ops,
                            over_cap=tx.over_cap,
                            lost=tx.lost,
                            capture=capture,
                            never_undoable=type(cmd) in NEVER_UNDOABLE,
                            reason_override=(
                                "recorded by the first scan — no earlier content to restore"
                                if isinstance(cmd, ReconcileDiskChange) and cmd.first_scan
                                else None
                            ),
                            during_runs=getattr(cmd, "during_runs", None),
                        )
                        index.append(entry)
                        collected = index.prune(
                            max_entries=self.defaults.history_max_entries,
                            max_bytes=self.defaults.history_max_bytes,
                            keep_blobs=lambda: {m.sha for m in mirror.state.values()},
                            mirror_superseded=mirror.superseded_since_collect,
                        )
                        if collected:
                            mirror.superseded_since_collect = 0
                        # The cursor the frame carries must be the one this entry
                        # produced: computed here, under the lock, not after a
                        # second command may have moved it. The same for the
                        # undone set behind the entry's `state` (BUG-018).
                        cursor = index.cursor()
                        undone = undone_ids(index.entries)
        finally:
            if partial is not None:
                entry, cursor, undone, result = partial
                try:
                    await self._notify(project_id, cmd, author, result, entry, cursor, undone)
                except Exception:  # noqa: BLE001
                    # The handler's own error is what the caller must see;
                    # a listener that fails on top of it is logged, not raised.
                    log.exception("could not announce the partial entry for %s", type(cmd).__name__)
        if not result.noop:
            await self._notify(project_id, cmd, author, result, entry, cursor, undone)
        if cancelled:
            raise asyncio.CancelledError
        return result

    def _record_partial(
        self,
        index: HistoryIndex,
        mirror: Mirror,
        tx: Tx,
        cmd: Command,
        author: Author,
        capture: bool,
        exc: BaseException,
    ) -> tuple[HistoryEntry, Cursor, set[str], CommandResult] | None:
        """Inside the lock, on the exception path. Never raises: a second
        failure here is logged, and the handler's own error is what the
        caller must see. A trail command's writes are the trail itself and
        get no entry here either, as on the success path."""
        if not tx.ops or type(cmd) in TRAIL_COMMANDS or _is_trail_append(cmd):
            return None
        try:
            if not isinstance(cmd, ReconcileDiskChange):
                mirror.update_from_ops(tx.ops)
            if mirror.dirty:
                mirror.save()
            result = CommandResult(
                changed_paths=sorted({op.path for op in tx.ops if op.op == "write"})
            )
            entry = build_entry(
                seq=index.next_seq,
                at=_now(),
                author=author,
                cmd=cmd,
                result=result,
                file_ops=tx.ops,
                canvas_ops=[],
                over_cap=tx.over_cap,
                lost=tx.lost,
                capture=capture,
                never_undoable=type(cmd) in NEVER_UNDOABLE,
                failed=_failure_text(exc, tx.root),
                during_runs=getattr(cmd, "during_runs", None),
            )
            index.append(entry)
            return entry, index.cursor(), undone_ids(index.entries), result
        except Exception:  # noqa: BLE001
            log.exception("could not record the partial entry for %s", type(cmd).__name__)
            return None

    async def _notify(
        self,
        project_id: str | None,
        cmd: Command,
        author: Author,
        result: CommandResult,
        entry: HistoryEntry | None,
        cursor: Cursor | None,
        undone: set[str],
    ) -> None:
        """The entry and the cursor go out as `entry_view` — the one shape
        the client reads (BUG-018), with `state` from the `undone` set the
        lock computed beside them."""
        if self.on_change is None or project_id is None:
            return
        await self.on_change(
            project_id,
            {
                "command": type(cmd).__name__,
                "author": author.model_dump(),
                "changed_paths": result.changed_paths + result.refreshed,
                "canvas_changed": result.canvas_changed,
                "entry": entry_view(entry, undone) if entry else None,
                "cursor": (
                    {
                        "undo": entry_view(cursor.undo, undone) if cursor.undo else None,
                        "redo": entry_view(cursor.redo, undone) if cursor.redo else None,
                    }
                    if cursor
                    else None
                ),
            },
        )
