"""The history log (SPEC §7): what changed, who, when, and how to reverse it.

Shapes, the two files under history/ and the in-memory index. No handler
imports this for anything but the shapes; `apply` is the one writer of
entries, and `tx.py` is the one writer of blobs.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Callable, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from wocai.store import confined
from wocai.store.author import Author
from wocai.store.canvas import Canvas, Edge, Node, new_id
from wocai.store.paths import PathError, normalize_relpath, relpath_for_model
from wocai.store.sizes import files_text

HISTORY_DIR = "history"
LOG_FILE = "log.jsonl"
BLOBS_DIR = "blobs"

MAX_LOG_LINE = 1_048_576
"""A log line above this is dropped without being parsed or kept in memory:
`LogFile.read` streams the file in bounded chunks, because history/ is a
folder a human can edit, and a 1 GB line is a memory attack, not a record."""

NEWEST_FIRST_WINDOW = 65_536
"""The first read of `LogFile.newest_at` from the end of the log: an entry
line is a few hundred bytes, so this one read finds the last entry of an
ordinary log. A longer last line doubles the window."""

UNDOABLE_KINDS = frozenset({"user", "assistant", "disk_edit"})
"""SPEC §7.1: undoability follows the author. A run's writes are records."""

MIRROR_COLLECT_EVERY = 200
"""Superseded mirror copies tolerated in history/blobs/ before a collect."""

_SHA = re.compile(r"^[0-9a-f]{64}$")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FileOp(BaseModel):
    op: Literal["write", "dir", "move"]
    path: str
    to: str | None = None
    before: str | None = None
    after: str | None = None
    captured: bool = False

    @model_validator(mode="after")
    def _shape(self) -> FileOp:
        """history/ is a folder a human can edit, so the log is untrusted
        input: `before`/`after` are a blob id or None for a write, a 0/1
        flag for a dir, absent for a move. A line that says otherwise is
        dropped by `LogFile.read` rather than loaded — a blob id is used as
        a path, and `BlobStore.relpath` is the one gate that keeps it inside
        history/blobs/. Paths are project-relative or the line is dropped
        (BUG-019): a path from the log reaches `resolve_in_project`
        (confined) but must never be trusted further than that."""
        self.path = relpath_for_model(self.path)
        if self.to is not None:
            self.to = relpath_for_model(self.to)
        if self.op == "write":
            ok = all(v is None or _SHA.fullmatch(v) for v in (self.before, self.after))
        elif self.op == "dir":
            ok = self.before in ("0", "1") and self.after in ("0", "1")
        else:
            ok = self.before is None and self.after is None
        if not ok:
            raise ValueError(f"a {self.op} op cannot carry before={self.before!r} after={self.after!r}")
        return self


def blob_refs(entry: HistoryEntry) -> set[str]:
    """The blobs an entry's captured writes point at."""
    return {op.before for op in entry.files if op.op == "write" and op.before and op.captured}


class CanvasOp(BaseModel):
    kind: Literal["node", "edge"]
    id: str
    before: dict | None = None
    after: dict | None = None

    @model_validator(mode="after")
    def _shape(self) -> CanvasOp:
        """A node re-added on undo takes its `path`, `type` and `parent`
        from this line (BUG-019): both sides must be a valid Node or Edge
        dump. `Node.path` has its own validator, so a node's path is
        project-relative by the same check."""
        model = Node if self.kind == "node" else Edge
        for side in (self.before, self.after):
            if side is not None:
                model.model_validate(side)
        return self


class HistoryEntry(BaseModel):
    id: str
    seq: int
    at: str
    author: Author
    command: str
    summary: str
    paths: list[str] = Field(default_factory=list)
    files: list[FileOp] = Field(default_factory=list)
    canvas: list[CanvasOp] = Field(default_factory=list)
    reversible: bool = False
    reason: str | None = None
    undo_of: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    during_runs: list[str] = Field(default_factory=list)
    """Runs live in the project when a disk edit was recorded (CR-005 delta
    12): a script's write outside its workspace looks like an editor's. Each
    entry is `agent/run-id` (`RunManager.live_run_ids`, BUG-028) — a bare run
    id is unique only within its agent, so two agents live in the same second
    would otherwise be indistinguishable here."""
    failed: str | None = None
    """Set on a partial entry: the command raised after these writes (BUG-014)."""


class Cursor(BaseModel):
    undo: HistoryEntry | None = None
    redo: HistoryEntry | None = None


class BlobStore:
    """Content-addressed before-content under history/blobs/. Every read and
    write goes through `confined`: history/ is in the folder that scripts
    can write, so a link there must not take a blob out of the project."""

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root
        self.root = project_root / HISTORY_DIR / BLOBS_DIR

    def relpath(self, sha: str) -> str:
        """The one gate: every consumer of a blob id from the log or the
        mirror resolves it here, and nothing but a sha passes."""
        if not _SHA.fullmatch(sha):
            raise PathError("history_unavailable", "history references an invalid blob id")
        return f"{HISTORY_DIR}/{BLOBS_DIR}/{sha}"

    def has(self, sha: str) -> bool:
        return confined.is_file(self.project_root, self.relpath(sha))

    def size(self, sha: str) -> int:
        found = confined.lstat(self.project_root, self.relpath(sha))
        return found.st_size if found is not None else 0

    def put(self, data: bytes) -> str:
        sha = sha256(data)
        relpath = self.relpath(sha)
        if not confined.exists(self.project_root, relpath):
            confined.ensure_folder(self.project_root, f"{HISTORY_DIR}/{BLOBS_DIR}")
            confined.write_bytes(self.project_root, relpath, data)
        return sha

    def get(self, sha: str) -> bytes:
        return confined.read_bytes(self.project_root, self.relpath(sha))

    def _files(self) -> list[str]:
        folder = f"{HISTORY_DIR}/{BLOBS_DIR}"
        if not confined.is_dir(self.project_root, folder):
            return []
        return [name for name, what in confined.listdir(self.project_root, folder) if what == "file"]

    def total_bytes(self) -> int:
        folder = f"{HISTORY_DIR}/{BLOBS_DIR}"
        sizes = (confined.lstat(self.project_root, f"{folder}/{name}") for name in self._files())
        return sum(found.st_size for found in sizes if found is not None)

    def collect(self, keep: set[str]) -> int:
        """Delete every blob not named in `keep` (a not-in-use before-blob,
        or a superseded mirror copy). Returns the count removed. The one
        place under history/ that unlinks a blob file — `HistoryIndex.prune`
        calls this rather than touching `self.root` itself."""
        removed = 0
        for name in self._files():
            if name not in keep and not name.startswith("."):
                confined.unlink(self.project_root, f"{HISTORY_DIR}/{BLOBS_DIR}/{name}")
                removed += 1
        return removed


class LogFile:
    """history/log.jsonl: one entry per line, append-only. Pruning
    is the one rewrite, tmp + replace like canvas.json."""

    RELPATH = f"{HISTORY_DIR}/{LOG_FILE}"

    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root

    def read(self) -> list[HistoryEntry]:
        """A line that does not parse is skipped, not repaired — it is the
        record; a half-written last line after a crash shows as a seq gap.
        Read line by line with a bound: a line whose content (the newline
        not counted) is over `MAX_LOG_LINE` bytes is skipped in chunks and
        never held whole (security M1)."""
        if not confined.is_file(self.project_root, self.RELPATH):
            return []
        entries: list[HistoryEntry] = []
        with confined.open_file(self.project_root, self.RELPATH) as handle:
            while chunk := handle.readline(MAX_LOG_LINE + 1):
                if len(chunk.rstrip(b"\n")) > MAX_LOG_LINE:
                    # Oversized: drop the rest of the line without keeping it.
                    while chunk and not chunk.endswith(b"\n"):
                        chunk = handle.readline(MAX_LOG_LINE)
                    continue
                if not chunk.strip():
                    continue
                try:
                    entries.append(HistoryEntry.model_validate_json(chunk.decode("utf-8")))
                except (ValidationError, UnicodeDecodeError):
                    continue
        return entries

    def newest_at(self) -> str | None:
        """The time of the last entry, read from the end of the file: the last
        `NEWEST_FIRST_WINDOW` bytes first, then a window twice as large, up
        to `MAX_LOG_LINE` + 2 bytes (one line of the longest size and a
        newline at each side). An ordinary log costs one small read, and a
        file of any size costs bounded reads. None when the largest window
        holds no entry that parses (an empty log, a damaged tail): the
        caller then reads the whole log."""
        if not confined.is_file(self.project_root, self.RELPATH):
            return None
        largest = MAX_LOG_LINE + 2
        window = NEWEST_FIRST_WINDOW
        with confined.open_file(self.project_root, self.RELPATH) as handle:
            size = handle.seek(0, 2)
            while True:
                start = max(0, size - window)
                handle.seek(start)
                lines = handle.read(size - start).split(b"\n")
                if start > 0:
                    lines.pop(0)  # it starts before the window
                for line in reversed(lines):
                    try:
                        return HistoryEntry.model_validate_json(line.decode("utf-8")).at
                    except (ValidationError, UnicodeDecodeError):
                        continue
                if start == 0 or window >= largest:
                    return None
                window = min(2 * window, largest)

    def append(self, entry: HistoryEntry) -> None:
        confined.ensure_folder(self.project_root, HISTORY_DIR)
        confined.append_bytes(
            self.project_root, self.RELPATH, (entry.model_dump_json() + "\n").encode("utf-8")
        )

    def rewrite(self, entries: list[HistoryEntry]) -> None:
        confined.write_text(
            self.project_root, self.RELPATH, "".join(e.model_dump_json() + "\n" for e in entries)
        )


def derive(entries: list[HistoryEntry]) -> Cursor:
    """The cursor is a pure function of the log — no cursor file to disagree
    with it, and a restart rebuilds it from disk.

    An entry is "undone" when a later entry names it in `undo_of`, unless
    that later entry was itself reverted (a redo). Redo is invalidated by a
    later mutation from an undoable author; an agent_run entry does not
    invalidate it — a running agent must not empty the redo stack silently,
    and if it touched the same file the conflict check catches that."""
    by_id = {e.id: e for e in entries}
    undone = undone_ids(entries)
    next_undo = next(
        (e for e in reversed(entries) if not e.undo_of and e.reversible and e.id not in undone),
        None,
    )
    next_redo = None
    for index in range(len(entries) - 1, -1, -1):
        e = entries[index]
        if not e.undo_of or e.id in undone or _is_redo(e, by_id):
            # A plain mutation, an undo already redone, or a redo itself:
            # none is the next thing to redo. Keep walking back.
            continue
        newer_mutation = any(
            f.author.kind in UNDOABLE_KINDS and not f.undo_of for f in entries[index + 1 :]
        )
        next_redo = None if newer_mutation else e
        break
    return Cursor(undo=next_undo, redo=next_redo)


def undone_ids(entries: list[HistoryEntry]) -> set[str]:
    """Ids of the entries currently reverted: named in a later entry's
    `undo_of`, unless that later entry was itself reverted since."""
    by_id = {e.id: e for e in entries}
    undone: set[str] = set()
    for e in entries:
        for target_id in e.undo_of:
            undone.add(target_id)
            target = by_id.get(target_id)
            if target is not None:
                undone -= set(target.undo_of)
    return undone


def _is_redo(entry: HistoryEntry, by_id: dict[str, HistoryEntry]) -> bool:
    """A revert whose targets are themselves reverts. Redoing a redo makes
    no sense; the next redo is the newest undo not yet redone."""
    return any(
        bool(by_id[target_id].undo_of) for target_id in entry.undo_of if target_id in by_id
    )


class HistoryIndex:
    """One project's log in memory, loaded once from disk and appended to
    in step with the file. Rebuilt from the file when the store forgets it
    (a rename or delete of the project)."""

    def __init__(self, project_root: Path) -> None:
        self.log = LogFile(project_root)
        self.blobs = BlobStore(project_root)
        self.entries: list[HistoryEntry] = self.log.read()
        self.by_id: dict[str, HistoryEntry] = {e.id: e for e in self.entries}
        # Entry-referenced blob bytes, tracked incrementally so the prune
        # trigger (checked on essentially every `apply`) never stats every
        # blob under history/blobs/ — that set also holds the mirror's own
        # copies, which must never count toward the cap or drive a prune.
        self._counted_shas: set[str] = set().union(*(blob_refs(e) for e in self.entries))
        self._entry_bytes: int = self._bytes_of(self.entries)

    @property
    def next_seq(self) -> int:
        return (self.entries[-1].seq + 1) if self.entries else 1

    def append(self, entry: HistoryEntry) -> None:
        self.log.append(entry)
        self.entries.append(entry)
        self.by_id[entry.id] = entry
        for sha in blob_refs(entry) - self._counted_shas:
            self._counted_shas.add(sha)
            if self.blobs.has(sha):
                self._entry_bytes += self.blobs.size(sha)

    def cursor(self) -> Cursor:
        return derive(self.entries)

    def blob_bytes(self) -> int:
        """Every blob file on disk, mirror copies included. Diagnostics and
        tests only — the prune trigger uses `self._entry_bytes`, which is
        entry-referenced bytes alone."""
        return self.blobs.total_bytes()

    def prune(
        self,
        *,
        max_entries: int,
        max_bytes: int,
        keep_blobs: Callable[[], set[str]],
        mirror_superseded: int,
    ) -> bool:
        """Drop the oldest entries down to the caps, rewrite the log, then
        collect blobs no remaining entry and no mirror copy references.
        Hysteresis (10 %) so the rewrite is amortized. seq never changes.

        `keep_blobs` is asked for the mirror's shas only where a collect
        happens (BUG-015) — this runs on essentially every logged apply,
        and building that set costs O(mirrored files) each time.

        Both the trigger and the eviction loop work off entry-referenced
        bytes only (`self._entry_bytes`, and the refcounted running total
        below) — a blob the mirror alone still needs never counts toward the
        cap and never causes a prune by itself. The mirror's superseded
        copies (a file it re-read after an uncaptured write) are collected
        once `mirror_superseded` passes `MIRROR_COLLECT_EVERY`, without
        touching the entries. Returns whether blobs were collected, so the
        caller can reset that count."""
        if len(self.entries) <= max_entries * 1.1 and self._entry_bytes <= max_bytes * 1.1:
            if mirror_superseded <= MIRROR_COLLECT_EVERY:
                return False
            self.blobs.collect(self._counted_shas | keep_blobs())
            return True
        keep = self.entries[-max_entries:] if len(self.entries) > max_entries else list(self.entries)
        # A refcount per referenced sha, stat'd once each, so the eviction
        # loop below is O(1) per popped entry instead of re-summing on every
        # iteration (a captured `before` sha can be shared by several
        # entries — e.g. two writes with the same content — so a sha is only
        # dropped from the running total once nothing left in `keep` cites it).
        refcount: dict[str, int] = {}
        for e in keep:
            for sha in blob_refs(e):
                refcount[sha] = refcount.get(sha, 0) + 1
        sizes = {sha: self.blobs.size(sha) for sha in refcount if self.blobs.has(sha)}
        total = sum(sizes.values())
        while keep and total > max_bytes:
            popped = keep.pop(0)
            for sha in blob_refs(popped):
                if sha in refcount:
                    refcount[sha] -= 1
                    if refcount[sha] == 0:
                        total -= sizes.pop(sha, 0)
                        del refcount[sha]
        self.entries = keep
        self.by_id = {e.id: e for e in keep}
        self.log.rewrite(keep)
        referenced = set(refcount) | keep_blobs()
        self.blobs.collect(referenced)
        self._counted_shas = set(refcount)
        self._entry_bytes = total
        return True

    def _bytes_of(self, entries: list[HistoryEntry]) -> int:
        shas = set().union(*(blob_refs(e) for e in entries))
        return sum(self.blobs.size(s) for s in shas if self.blobs.has(s))


def canvas_diff(before: Canvas, after: Canvas) -> list[CanvasOp]:
    """Every node and edge whose dump differs, by id. Order: nodes then
    edges, removed/changed in `before` order, added in `after` order."""
    ops: list[CanvasOp] = []
    for kind, old_items, new_items in (
        ("node", before.nodes, after.nodes),
        ("edge", before.edges, after.edges),
    ):
        old = {item.id: item.model_dump() for item in old_items}
        new = {item.id: item.model_dump() for item in new_items}
        for item_id, dump in old.items():
            if item_id not in new:
                ops.append(CanvasOp(kind=kind, id=item_id, before=dump, after=None))
            elif new[item_id] != dump:
                ops.append(CanvasOp(kind=kind, id=item_id, before=dump, after=new[item_id]))
        for item_id, dump in new.items():
            if item_id not in old:
                ops.append(CanvasOp(kind=kind, id=item_id, before=None, after=dump))
    return ops


_SETTINGS_WORDS = {
    "append_output": "output template",
    "model": "model",
    "outputs": "output template",
    "time_limit_minutes": "time limit",
}

IMPORT_NAMES_SHOWN = 5
"""The most names an import's summary lists; the rest are counted."""


def _import_summary(cmd, result) -> str:
    """The summary `imported a, b into files/x`, plus ` from project <source>`. A dropped
    folder is named once, by its top name, as it was written."""
    into = normalize_relpath(cmd.into).as_posix()
    tops = list(
        dict.fromkeys(PurePosixPath(path).relative_to(into).parts[0] for path in result.changed_paths)
    )
    named = ", ".join(tops[:IMPORT_NAMES_SHOWN])
    if len(tops) > IMPORT_NAMES_SHOWN:
        named += f" and {len(tops) - IMPORT_NAMES_SHOWN} more"
    text = f"imported {named} into {into}"
    return f"{text} from project {cmd.source}" if cmd.source else text


def _settings_summary(cmd) -> str:
    """`changed <agent>'s model and output template`: each setting once, in
    name order. `append_output` and `outputs` are both the output template."""
    words = dict.fromkeys(
        _SETTINGS_WORDS[field] for field in sorted(cmd.model_fields_set & set(_SETTINGS_WORDS))
    )
    return f"changed {cmd.agent}'s " + (" and ".join(words) if words else "settings")


def describe(command_name: str, cmd, result) -> str:
    """The one-line summary the history panel shows. Kept in one table so
    the wording lives beside the panel that reads it and handlers stay thin."""
    g = lambda name, default="": getattr(cmd, name, default)  # noqa: E731
    table = {
        "CreateAgent": lambda: f"added agent '{g('name')}'",
        "RenameAgent": lambda: f"renamed agent '{g('agent')}' to '{g('name')}'",
        "DeleteAgent": lambda: f"deleted agent '{g('agent')}' and its files",
        "CreateStage": lambda: f"added stage '{g('name')}' to {g('agent')}",
        "RenameStage": lambda: f"renamed stage {g('folder')} of {g('agent')} to '{g('name')}'",
        "ReorderStages": lambda: f"reordered {g('agent')}'s stages",
        "DeleteStage": lambda: f"deleted stage {g('folder')} of {g('agent')}",
        "CreateScript": lambda: f"added script '{g('name')}' in {g('owner')}",
        "ImportFiles": lambda: _import_summary(cmd, result),
        "SaveCopy": lambda: (
            f"saved a copy of {normalize_relpath(g('path')).as_posix()} as {result.changed_paths[0]}"
        ),
        "WriteFile": lambda: f"wrote {g('path')}",
        "DeleteFile": lambda: f"deleted {g('path')}",
        "AppendFile": lambda: f"appended to {g('path')}",
        "CreateRunFolder": lambda: f"run {g('run_id')} of {g('agent')} started",
        "CreateRunsFolders": lambda: "made the runs folder of " + ", ".join(g("agents", [])),
        "UpdateAgentSettings": lambda: _settings_summary(cmd),
        "MoveNode": lambda: "moved a node",
        "RepointNode": lambda: f"re-pointed a node at {g('path')}",
        "RemoveNode": lambda: "removed a node" + (" and deleted its files" if g("delete_backing") else ""),
        "DeleteRun": lambda: f"deleted run {g('run_id')} of {g('agent')}",
        "CopyRunFiles": lambda: (
            f"copied {files_text(len(result.changed_paths))} of run {g('source_run')} "
            f"into run {g('run_id')} of {g('agent')}"
        ),
        "Connect": lambda: f"wired {g('source')} → {g('target')} ({g('type')})",
        "Disconnect": lambda: f"removed connection {g('edge')}",
        "PlaceFile": lambda: f"placed {g('path')} on the canvas",
        "PlaceStage": lambda: f"placed stage {g('folder')} of {g('agent')} on the canvas",
        "MoveFile": lambda: f"renamed {g('path')} to {g('to')}",
        "ReconcileDiskChange": lambda: "changed on disk: " + ", ".join(result.changed_paths),
        "Revert": lambda: ("redid " if g("redo") else "undid ") + f"{len(g('entries', []))} change(s)",
    }
    make = table.get(command_name)
    return make() if make else command_name


def build_entry(
    *,
    seq: int,
    at: str,
    author: Author,
    cmd,
    result,
    file_ops: list[FileOp],
    canvas_ops: list[CanvasOp],
    over_cap: list[str],
    lost: list[str],
    capture: bool,
    never_undoable: bool,
    reason_override: str | None = None,
    failed: str | None = None,
    during_runs: list[str] | None = None,
) -> HistoryEntry:
    """`reason_override` makes the entry not reversible for a reason the
    author and command alone cannot express — the watcher's first scan of a
    project, where every file is recorded as present but offering to delete
    a user's inputs as an "undo" would be a lie about what happened.
    `failed` marks a partial entry (BUG-014): the handler raised after
    `file_ops` were on disk, and the summary says so."""
    name = type(cmd).__name__
    summary = describe(name, cmd, result)
    if failed is not None:
        summary = f"{summary} — failed after writing {len(file_ops)} change(s): {failed}"
    reversible = (
        capture and not never_undoable and not over_cap and not lost and reason_override is None
    )
    if reason_override is not None:
        reason = reason_override
    elif never_undoable:
        reason = "a record of a run or a sync, not an edit"
    elif author.kind not in UNDOABLE_KINDS:
        reason = f"written by a run ({author.id})"
    elif over_cap:
        reason = f"{over_cap[0]} is above the history cap for one file"
    elif lost:
        reason = f"{lost[0]}: its earlier content is not in the history"
    else:
        reason = None
    return HistoryEntry(
        id=new_id("h"),
        seq=seq,
        at=at,
        author=author,
        command=name,
        summary=summary,
        paths=list(result.changed_paths),
        files=file_ops,
        canvas=canvas_ops,
        reversible=reversible,
        reason=reason,
        # A partial Revert did not revert its targets: it is a plain mutation
        # of what it managed to write, never a mark of "undone" on them.
        undo_of=[] if failed is not None else list(getattr(cmd, "undo_of", []) or []),
        skipped=list(getattr(result, "skipped", []) or []),
        during_runs=list(during_runs or []),
        failed=failed,
    )


def entry_view(entry: HistoryEntry, undone: set[str]) -> dict:
    """An entry as the panel shows it: `state` derived from the log, the
    before/after hashes dropped — they are the engine's, not the reader's.
    The one shape the client sees (BUG-018): `GET /history`, the
    `history.changed` frame and the revert responses all pass through here.

    Returns a plain dict, not an `EntryView` (below), because this also feeds
    the WebSocket frame `main.py` builds by hand — `EntryView` is that same
    shape, declared for the routes that return it (TASK-051 A3), and
    `EntryView.model_validate` reads back the dict this returns without loss.
    """
    view = entry.model_dump()
    view["state"] = "undone" if entry.id in undone else "live"
    for op in view["files"]:
        op.pop("before", None)
        op.pop("after", None)
    return view


class FileOpView(BaseModel):
    """A `FileOp` with the before/after blob hashes dropped — `entry_view`'s
    per-op shape, typed for the API schema."""

    op: Literal["write", "dir", "move"]
    path: str
    to: str | None = None
    captured: bool = False


class EntryView(BaseModel):
    """`entry_view`'s shape, typed for `GET /history`, the revert responses
    and the `schema.py` component for the `history.changed` WS frame (TASK-051
    A3). Never built directly — always `EntryView.model_validate(entry_view(...))`,
    so the two stay one shape by construction."""

    id: str
    seq: int
    at: str
    author: Author
    command: str
    summary: str
    paths: list[str]
    files: list[FileOpView]
    canvas: list[CanvasOp]
    reversible: bool
    reason: str | None
    undo_of: list[str]
    skipped: list[str]
    during_runs: list[str]
    failed: str | None
    state: Literal["undone", "live"]
