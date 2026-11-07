"""The command/result contract, the dispatch tables and the handful of
helpers more than one domain module needs (TASK-051 B1).

Every domain module (`agents.py`, `canvas.py`, `files.py`, `runs.py`,
`disk.py`) imports `PROJECT_HANDLERS` / `CANVAS_HANDLERS` / `FILE_HANDLERS`
from here and registers its own commands into them at import time — the
package's `__init__` importing every module is what wires the tables up.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Callable, ClassVar

from pydantic import BaseModel, Field

from wocai.store.canvas import Canvas, Node, parse_output_id
from wocai.store.history import HistoryEntry
from wocai.store.paths import PathError
from wocai.store.revert import revert as _revert
from wocai.store.tx import Tx


RevertGuard = Callable[[list[HistoryEntry]], None]
"""A check of the entries that a revert takes; it raises PathError to refuse."""

AgentGuard = Callable[[str], None]
"""The caller's live-run check of one agent; it raises PathError to refuse."""

RunGuard = Callable[[str, str], None]
"""The caller's check that one run (agent, run id) is not held; it raises
PathError to refuse."""

ProjectGuard = Callable[[], None]
"""The caller's check that nothing works in one project (a run, a turn); it
raises PathError to refuse."""


class Command(BaseModel):
    """Base for every mutation. Subclasses are the only way to change disk state."""

    in_thread: ClassVar[bool] = False
    """True for a file command whose handler can take seconds (the copy of a
    stage run, 1 GiB at most). `apply` then runs the handler in a worker
    thread, under the project lock, so that the event loop goes on (P3)."""

    def locked_projects(self) -> tuple[str, ...]:
        """Project ids this command mutates.

        `apply` locks all of them, in a stable order, for the whole
        read -> mutate -> write transaction. Defaulting to the command's own
        `project` field means every canvas command added later is covered
        without having to remember this.
        """
        project = getattr(self, "project", None)
        return (project,) if project else ()


class GuardedCommand(Command):
    """A structural command on an agent's folders. `guard` is the caller's
    live-run check. The caller does it before the lock, and the handler does
    it again under the lock, with the exact name of the agent: a run can
    start while the command waits behind a copy (as for `Revert.guard`)."""

    guard: AgentGuard | None = Field(default=None, exclude=True, repr=False)


class CommandResult(BaseModel):
    changed_paths: list[str] = Field(default_factory=list)
    node_id: str | None = None
    edge_id: str | None = None
    """Connect's new edge; `node_id` stays None for it (BUG-013)."""
    project_id: str | None = None
    canvas_changed: bool = True
    """Whether this command can have changed what the canvas shows.

    True for every canvas command by definition. For a file command it is True
    only when a path was CREATED or REMOVED, or when the file is an agent's
    `agent.json` (`shapes_the_canvas`): a node's derived status
    (`_status_for`) turns on a file's existence, not its content, so
    overwriting or appending to any other file that already existed cannot
    change what any node reports. Appending a run.log line forty times a stage
    must not broadcast forty full project views.
    """
    noop: bool = False
    """The handler found nothing to do — no entry, no event (ReconcileDiskChange)."""
    refreshed: list[str] = Field(default_factory=list)
    """Paths that changed on disk but are no edit — a run folder's files the
    watcher saw appear or vanish. Broadcast as `file.changed` like
    `changed_paths`, never in the entry's paths or summary."""
    skipped: list[str] = Field(default_factory=list)
    """Paths and ids a Revert left alone: changed since (under force), a
    folder that still holds files, or canvas.json when the reverted edit
    changed its formatting only (BUG-026)."""
    renamed: dict[str, str] = Field(default_factory=dict)
    """An import's written path → the path it asked for, for each file whose
    name was taken (R9: `notes (2).md`). Keyed by the written path: two
    files of one import can ask for the same name (RF1)."""


# Handlers that act on the projects root and have no canvas of their own.
ProjectHandler = Callable[[Path, Command], CommandResult]
# Handlers that act inside one project. The store loads the canvas, hands it
# over for in-place mutation, and writes it back afterwards.
CanvasHandler = Callable[[Tx, Canvas, Command], CommandResult]
# Handlers that write files inside one project and never touch the canvas.
# They still take the project lock — a run appending to run.log must not
# interleave with a canvas transaction on that project — but they skip the
# read_canvas/write_canvas round trip that every canvas command pays for.
FileHandler = Callable[[Tx, Command], CommandResult]

PROJECT_HANDLERS: dict[type[Command], ProjectHandler] = {}
CANVAS_HANDLERS: dict[type[Command], CanvasHandler] = {}
FILE_HANDLERS: dict[type[Command], FileHandler] = {}


def shapes_the_canvas(relpath: str) -> bool:
    """An agent's `agent.json`: its content IS the agent's Outputs (the
    output template, SPEC §2), so an edit of it — through the API or on
    disk — changes what the canvas shows."""
    parts = PurePosixPath(relpath).parts
    return len(parts) == 3 and parts[0] == "agents" and parts[2] == "agent.json"


def _owner(endpoint: str) -> str:
    """The stored node an edge endpoint stands on: a derived Output's agent
    node, or the node itself."""
    parsed = parse_output_id(endpoint)
    return parsed[0] if parsed is not None else endpoint


def _drop_subtree(canvas: Canvas, prefix: str) -> None:
    """Remove every node at or beneath `prefix`, and every edge touching one
    — including a chain edge from an Output of a removed agent.

    Shared by `agents.py` (deleting an agent or a stage) and `canvas.py`
    (RemoveNode). Folded: NTFS finds a node in another case in that folder.
    """
    folded = prefix.casefold()
    doomed = {
        node.id
        for node in canvas.nodes
        if node.path.casefold() == folded or node.path.casefold().startswith(folded + "/")
    }
    canvas.nodes = [node for node in canvas.nodes if node.id not in doomed]
    canvas.edges = [
        edge
        for edge in canvas.edges
        if _owner(edge.source) not in doomed and _owner(edge.target) not in doomed
    ]


def _require_node(canvas: Canvas, node_id: str) -> Node:
    """Shared by `canvas.py` (MoveNode, RepointNode, RemoveNode)."""
    node = canvas.node(node_id)
    if node is None:
        raise PathError("not_found", f"No node {node_id!r}")
    return node


class Revert(Command):
    """Undo (or redo) the given entries, newest first, as one mutation.

    Built only by ProjectStore.undo/redo/undo_range, which pick the entries
    from the derived cursor and pass them in whole so the handler needs no
    access to the log. `seen_seq` is the log's next seq when they were
    picked: `apply` checks under the lock that no undoable entry and no
    revert came since (a copy can hold the lock for seconds, and commands
    queued in front of the revert run between its pick and its handler).
    `later` is every entry newer than the oldest one reverted, so a
    conflict can name who changed the path since; `apply` builds it under
    the lock. `redo` is only for the summary's wording — an undo of an undo
    entry IS a redo.

    `guard` is the caller's check of what else writes in the project (the
    route's `_guard`: a turn, a sync, a run). The route does it before the
    lock; `apply` does it again under the lock, after `_fresh_revert`, with
    the entries to revert. A run's records do not make a revert out of
    date, so a turn, a sync or a run that started while the revert waited
    behind a copy is seen only by this second check. It raises to refuse.
    """

    project: str
    entries: list[HistoryEntry]
    seen_seq: int
    later: list[HistoryEntry] = Field(default_factory=list)
    force: bool = False
    redo: bool = False
    guard: RevertGuard | None = Field(default=None, exclude=True, repr=False)

    @property
    def undo_of(self) -> list[str]:
        return [entry.id for entry in self.entries]


CANVAS_HANDLERS[Revert] = _revert
