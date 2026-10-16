"""Reversing history entries (SPEC §7).

Two passes under the project lock. The dry run checks every op of every
entry against disk and canvas and collects conflicts — a file whose bytes
are no longer what the entry left (a run wrote it, a disk edit, a bigger
file than the cap), a folder that is no longer empty, a node whose path
moved on. Nothing is touched until the dry run is clean (or `force` skips
the conflicting ops). The apply pass then plays the ops backwards through
the same Tx every handler uses, so the revert is itself an ordinary entry.

A hand edit of `canvas.json` with parsed deltas is reverted through them;
only an unparsable or uncaptured one falls back to the whole-file blob
(BUG-022): a later `write_canvas` re-serializes the file, so its bytes are
never what the entry left, while the graph the deltas describe still is.
One with no deltas whose earlier graph is the graph the revert sees — a
whitespace or key-order edit — has nothing to reverse, so it is skipped and
named in `skipped` instead of being held to its bytes (BUG-026).
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ValidationError

from wocai.store import confined
from wocai.store.canvas import Canvas, Edge, Node, endpoint_exists
from wocai.store.history import BlobStore, CanvasOp, HistoryEntry, canvas_diff, sha256
from wocai.store.paths import (
    CANVAS_FILE,
    PathError,
    assert_writable,
    refuse_unusable,
    resolve_in_project,
)
from wocai.store.transcript import ASSISTANT_DIR
from wocai.store.tx import Tx


class Conflict(BaseModel):
    target: str  # a path or a node/edge id
    why: str
    by: str | None = None
    """Who changed it: the later entry that touched it, or a sentence saying
    the change is not in the history."""


class _View:
    """Disk as the reversed ops so far would leave it, without touching it.

    The dry run walks the ops in the order the apply pass will, so a check
    must see the effect of every op before it: a folder emptied by the
    unlinks ahead of it, a stage folder that a reversed rename puts back
    under its old number. Two records do that — which logical paths the
    walk has created or removed, and where a logical path currently sits
    on disk after the moves the walk has already reversed (a reorder moves
    every stage through a temp name, so a chain of them is ordinary).
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.state: dict[str, bool] = {}  # logical path -> exists, for paths the walk touched
        self.moves: list[tuple[str, str]] = []  # (logical, on disk) for reversed moves

    def on_disk(self, logical: str) -> str:
        """The project-relative path where `logical` sits now, checked."""
        actual = logical
        for src, dst in reversed(self.moves):
            if actual == src:
                actual = dst
            elif actual.startswith(src + "/"):
                actual = dst + actual[len(src) :]
        resolve_in_project(self.root, actual)
        return actual

    def exists(self, logical: str) -> bool:
        if logical in self.state:
            return self.state[logical]
        return confined.exists(self.root, self.on_disk(logical))

    def is_dir(self, logical: str) -> bool:
        return confined.is_dir(self.root, self.on_disk(logical))

    def sha(self, logical: str) -> str | None:
        """The content's sha; None when no file is there. A link is never
        read (security C1): it is `LINK`, which matches no recorded sha, so
        the check reports the path as changed."""
        if self.state.get(logical) is False:
            return None
        actual = self.on_disk(logical)
        what = confined.kind(self.root, actual)
        if what == "link":
            return LINK
        return sha256(confined.read_bytes(self.root, actual)) if what == "file" else None

    def children_left(self, folder: str) -> list[str]:
        actual = self.on_disk(folder)
        if not confined.is_dir(self.root, actual):
            return []
        names = [name for name, _ in confined.listdir(self.root, actual)]
        refuse_unusable([f"{actual}/{name}" for name in names])
        return [name for name in names if self.exists(f"{folder}/{name}")]

    def refuse_unusable_in(self, logical: str) -> None:
        """A folder the apply pass will move must hold no name the app
        cannot use: `Tx.move` would refuse it after the moves before it had
        changed the disk (SPEC §12). Raised, not a conflict: Force cannot
        skip it."""
        actual = self.on_disk(logical)
        if confined.is_dir(self.root, actual):
            refuse_unusable([rel for rel, _ in confined.walk(self.root, actual)])

    def move(self, src: str, dst: str) -> None:
        """Reverse of a recorded move: what is at `src` will sit at `dst`."""
        self.moves.append((dst, src))
        self.state[src] = False
        self.state[dst] = True


def _later_toucher(entries_after: list[HistoryEntry], path: str) -> str | None:
    """The newest later entry that touched `path` or something under it."""
    for later in reversed(entries_after):
        if any(_touches(p, path) for p in later.paths) or any(
            _touches(op.path, path) for op in later.files
        ):
            return f"{later.author.kind} {later.author.id} ({later.summary})"
    return None


def _touches(candidate: str, path: str) -> bool:
    return candidate == path or candidate.startswith(path + "/")


UNRECORDED = "a change on disk the history has not recorded yet"
LINK = "a symbolic link"
"""What `_View.sha` reports for a link: not a sha, so it matches no op."""


def _changed_by(entries_after: list[HistoryEntry], path: str, current: str | None) -> str:
    """Who left `path` with the content it has now.

    The newest later entry that wrote the path is named if its write
    produced what is on disk, or if it was not captured (a run's write
    carries no hash, so it cannot be ruled out). An undo that put the file
    back to the expected content is not what changed it. If no later write
    accounts for the content, the change happened outside the log — the
    watcher has not caught up with it yet, or is not running."""
    for later in reversed(entries_after):
        writes = [op for op in later.files if op.op == "write" and op.path == path]
        if writes:
            last = writes[-1]
            uncaptured = last.after is None and not last.captured
            if uncaptured or last.after == current:
                return f"{later.author.kind} {later.author.id} ({later.summary})"
            break
    return UNRECORDED


def dry_run(
    root: Path,
    canvas: Canvas,
    entries: list[HistoryEntry],
    later: list[HistoryEntry],
    blobs: BlobStore,
) -> list[Conflict]:
    """`later` = entries newer than the oldest one being reverted, for naming
    who changed a conflicting path. Order of checks mirrors the apply pass.

    A conflict is something `force` can skip. A missing blob is not: the
    entry promised content the store no longer holds (pruned, or a folder
    copied without history/blobs), so it raises `history_unavailable` here,
    before anything is applied."""
    conflicts: list[Conflict] = []
    seen_paths: set[str] = set()
    view = _View(root)
    sim = canvas.model_copy(deep=True)  # the canvas as the apply pass will see it, op by op
    for entry in reversed(entries):
        graph_edit = any(op.path == CANVAS_FILE for op in entry.files) and bool(entry.canvas)
        for op in reversed(entry.files):
            _assert_revertable(root, op)
            if op.op == "write":
                # Before anything else, for every op: the apply pass reads
                # the blob of an older op on an already-checked path too.
                if op.before is not None and op.captured and not blobs.has(op.before):
                    raise PathError(
                        "history_unavailable",
                        f"The earlier content of {op.path} is no longer in this project's history",
                    )
                if op.path == CANVAS_FILE:
                    if graph_edit:
                        # The entry's canvas ops carry this change node by
                        # node (BUG-022); the file's bytes are not compared.
                        seen_paths.add(op.path)
                        continue
                    if op.before is None:
                        conflicts.append(
                            Conflict(target=op.path, why="the canvas file cannot be removed by an undo")
                        )
                        continue
                    restored = _canvas_from_blob(blobs, op.before)
                    if _formatting_only(entry, restored, sim):
                        seen_paths.add(op.path)
                        continue
                if op.path in seen_paths:
                    # A newer op on this path was already checked; the older
                    # one still decides whether the path exists once both
                    # are reversed (a create under an edit leaves nothing).
                    view.state[op.path] = op.before is not None
                    if op.path == CANVAS_FILE:
                        _set_graph(sim, restored)  # as the apply pass will
                    continue
                seen_paths.add(op.path)
                if not op.captured and op.before is not None:
                    conflicts.append(
                        Conflict(
                            target=op.path,
                            why="its earlier content was not kept (above the history cap)",
                        )
                    )
                    continue
                now = view.sha(op.path)
                if now != op.after:
                    conflicts.append(
                        Conflict(target=op.path, why="changed since", by=_changed_by(later, op.path, now))
                    )
                    continue
                view.state[op.path] = op.before is not None
                if op.path == CANVAS_FILE:
                    # The whole-file fallback: the apply pass puts this graph
                    # back, so every check after this one must see it too.
                    _set_graph(sim, restored)
            elif op.op == "dir" and op.after == "1":
                left = view.children_left(op.path)
                if left and op.path == ASSISTANT_DIR:
                    # The first memory write created assistant/, and a turn
                    # has since put the transcript there: files the user
                    # cannot delete, so naming them as a conflict would ask
                    # the impossible. The memory file still goes; the apply
                    # pass leaves the folder and reports it in `skipped`.
                    continue
                if left:
                    inside = ", ".join(left[:3])
                    conflicts.append(
                        Conflict(
                            target=op.path,
                            why=f"holds {inside} — delete or move them first",
                            by=_later_toucher(later, op.path),
                        )
                    )
                    continue
                view.state[op.path] = False
            elif op.op == "dir":
                if view.exists(op.path) and not view.is_dir(op.path):
                    conflicts.append(Conflict(target=op.path, why="a file sits where the folder was"))
                    continue
                view.state[op.path] = True
            elif op.op == "move":
                if not view.exists(op.to or "") or view.exists(op.path):
                    conflicts.append(Conflict(target=op.path, why=f"was expected at {op.to}"))
                    continue
                view.refuse_unusable_in(op.to or "")
                view.move(op.to or "", op.path)
        for op in entry.canvas:
            if op.kind == "node":
                current = sim.node(op.id)
                if op.after is None:  # undo of a removal: re-add
                    if current is not None or any(n.path == op.before["path"] for n in sim.nodes):
                        conflicts.append(
                            Conflict(target=op.id, why="a node with that id or path exists again")
                        )
                        continue
                elif op.before is not None:  # undo of a change
                    if current is None:
                        conflicts.append(Conflict(target=op.id, why="the node is gone"))
                        continue
                    if (op.before.get("path"), op.before.get("parent")) != (
                        op.after.get("path"),
                        op.after.get("parent"),
                    ) and (current.path, current.parent) != (
                        op.after.get("path"),
                        op.after.get("parent"),
                    ):
                        conflicts.append(
                            Conflict(
                                target=op.id,
                                why="the node moved on since",
                                by=_later_toucher(later, current.path),
                            )
                        )
                        continue
            elif op.after is None and op.before is not None:
                if not endpoint_exists(sim, op.before["source"]) or not endpoint_exists(
                    sim, op.before["target"]
                ):
                    conflicts.append(
                        Conflict(target=op.id, why="an endpoint of that connection is gone")
                    )
                    continue
            _reverse_canvas_op(sim, op)
    return conflicts


def _assert_revertable(root: Path, op) -> None:
    """The log is untrusted input (security H1): an op's path is confined
    by `resolve_in_project` but must also never name a store-owned file —
    a crafted line with a blob and `path="assistant/transcript.md"` would
    otherwise make an ordinary Undo write into the store's own records.
    canvas.json is the one owned path an entry may carry: the revert never
    writes its bytes through Tx, `apply` writes the restored graph.

    One more, TASK-048: a `dir` op on exactly `assistant` — the folder the
    first write of assistant/memory.md creates when no turn has run yet.
    Reversing it is an rmdir of an empty folder or a mkdir, harmless even
    from a crafted line; a write op there, or any deeper path, is still
    refused through assert_writable."""
    if op.op == "dir" and op.path == ASSISTANT_DIR:
        return
    for path in (op.path, op.to):
        if path is None or path == CANVAS_FILE:
            continue
        try:
            assert_writable(root, path)
        except PathError as exc:
            if exc.code != "store_owned":
                raise
            raise PathError(
                "history_unavailable",
                f"{path} is managed by the project store and cannot be reverted",
            ) from exc


def _canvas_from_blob(blobs: BlobStore, sha: str) -> Canvas:
    try:
        return Canvas.model_validate_json(blobs.get(sha))
    except ValidationError as exc:
        raise PathError(
            "history_unavailable",
            f"The earlier {CANVAS_FILE} in this project's history is not a valid canvas",
        ) from exc


def _formatting_only(entry: HistoryEntry, before: Canvas, current: Canvas) -> bool:
    """A canvas.json write with no canvas ops whose earlier graph is the
    graph the revert sees: the edit changed how the file reads, not a node
    or an edge, so reversing it changes nothing (BUG-026). Both passes ask
    at the same point of the walk, on the same graph, so they agree. An
    unrecorded graph change since makes the graphs differ, and the byte
    check then names it.

    "The same graph" is `canvas_diff`'s: nodes and edges by id, so an edit
    that only reordered the nodes or edges arrays counts as formatting too.
    Their order draws nothing and means nothing — it is file layout, like
    whitespace — so the undo skips it rather than put the old order back."""
    return not entry.canvas and not canvas_diff(before, current)


def _set_graph(canvas: Canvas, restored: Canvas) -> None:
    canvas.version = restored.version
    canvas.nodes = restored.nodes
    canvas.edges = restored.edges


def apply_reverse(
    tx: Tx, canvas: Canvas, entries: list[HistoryEntry], skip: set[str]
) -> list[str]:
    """Returns what it had to leave in place: a `dir` reverse whose folder
    holds something at apply time (a skipped file under force), and
    canvas.json for a formatting-only edit (`_formatting_only`). Writes only
    through `tx`; the canvas is changed in memory and `apply` writes it."""
    left: list[str] = []
    for entry in reversed(entries):
        graph_edit = any(op.path == CANVAS_FILE for op in entry.files) and bool(entry.canvas)
        for op in reversed(entry.files):
            if op.path in skip:
                continue
            if op.op == "write":
                if op.path == CANVAS_FILE and graph_edit:
                    continue  # reverted through the entry's canvas ops (BUG-022)
                if op.before is None:
                    if confined.is_file(tx.root, op.path):
                        tx.unlink(op.path)
                elif op.path == CANVAS_FILE:
                    # canvas.json is written by `apply` from the in-memory
                    # canvas after this returns, so a byte write here would
                    # be overwritten. Restore the graph itself: `write_canvas`
                    # serializes it and `canvas_diff` records what came back.
                    restored = _canvas_from_blob(tx.blobs, op.before)
                    if _formatting_only(entry, restored, canvas):
                        left.append(op.path)
                        continue
                    _set_graph(canvas, restored)
                else:
                    tx.write_bytes(op.path, tx.blobs.get(op.before))
            elif op.op == "dir":
                resolve_in_project(tx.root, op.path)
                if op.after == "1" and confined.is_dir(tx.root, op.path):
                    if confined.listdir(tx.root, op.path):
                        left.append(op.path)
                    else:
                        tx.rmdir(op.path)  # emptied by the ops before it — the dry run checked
                elif op.after == "0" and not confined.exists(tx.root, op.path):
                    tx.mkdir(op.path)
            elif op.op == "move":
                tx.move(op.to or "", op.path)
        # Ops within one entry name distinct ids, so forward order is as
        # correct as reverse and keeps re-added nodes in their old order.
        for op in entry.canvas:
            if op.id not in skip:
                _reverse_canvas_op(canvas, op)
    return left


def _reverse_canvas_op(canvas: Canvas, op: CanvasOp) -> None:
    """A changed item goes back in its own place; a removed one is appended,
    a re-added one dropped. The order in canvas.json is not churned by an
    undo — the file is one a human reads and diffs."""
    if op.kind == "node":
        canvas.nodes = _restore(canvas.nodes, op.id, Node(**op.before) if op.before is not None else None)
    else:
        canvas.edges = _restore(canvas.edges, op.id, Edge(**op.before) if op.before is not None else None)


def _restore(items: list, item_id: str, before) -> list:
    if before is None:
        return [item for item in items if item.id != item_id]
    if any(item.id == item_id for item in items):
        return [before if item.id == item_id else item for item in items]
    return [*items, before]


def revert(tx: Tx, canvas: Canvas, cmd) -> "CommandResult":
    from wocai.store.commands import CommandResult

    conflicts = dry_run(tx.root, canvas, cmd.entries, cmd.later, tx.blobs)
    skip: set[str] = set()
    if conflicts:
        if not cmd.force:
            raise PathError(
                "history_conflict",
                f"{len(conflicts)} change(s) since would be lost or cannot be reversed: "
                + "; ".join(
                    f"{c.target} — {c.why}" + (f" (by {c.by})" if c.by else "")
                    for c in conflicts[:5]
                ),
                detail=json.dumps([c.model_dump() for c in conflicts]),
            )
        skip = {c.target for c in conflicts}
    left = apply_reverse(tx, canvas, cmd.entries, skip)
    # Files only: a folder or a reorder's temp name is not something a
    # file.changed frame can honestly name.
    written = {op.path for e in cmd.entries for op in e.files if op.op == "write"}
    return CommandResult(
        changed_paths=sorted(written - skip - set(left)),
        canvas_changed=True,
        skipped=sorted(skip | set(left)),
    )
