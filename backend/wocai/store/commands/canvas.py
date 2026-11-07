"""Generic node and edge mutations — the graph commands behind
`wocai/api/graph.py` (TASK-051 B1): moving, repointing and removing a node,
placing a file that has no node, and connecting or disconnecting an edge.

A derived Output (`out:<agent node id>:<name>`) is no node of canvas.json:
it is an entry of its agent's output template, so these commands refuse it
by name and point at the template instead."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Literal

from wocai.store import confined
from wocai.store.canvas import (
    Canvas,
    Edge,
    EdgeType,
    Node,
    Position,
    new_id,
    output_id,
    parse_output_id,
    validate_edge,
)
from wocai.store.commands.agents import (
    _repath_nodes,
    read_agent_settings,
    require_exact_path,
    require_free_agent,
)
from wocai.store.commands.base import (
    CANVAS_HANDLERS,
    Command,
    CommandResult,
    GuardedCommand,
    _drop_subtree,
    _require_node,
)
from wocai.store.layout import WORKFLOW_DIR, parse_stage_folder, workflow_relpath
from wocai.store.paths import (
    PathError,
    agent_folder,
    agent_of,
    assert_import_target,
    assert_writable,
    normalize_relpath,
    resolve_in_project,
)
from wocai.store.tx import Tx


class MoveNode(Command):
    project: str
    node: str
    position: Position


class RepointNode(Command):
    project: str
    node: str
    path: str


class RemoveNode(GuardedCommand):
    project: str
    node: str
    delete_backing: bool = False


class PlaceFile(Command):
    """A node for a file that exists with no node — a drag from the Files
    panel onto the canvas (CR-004 delta 13). The node type follows the
    location."""

    project: str
    path: str
    position: Position


class MoveFile(GuardedCommand):
    """Rename or move one file (R12). A node on the file follows it, in the
    same entry. A folder is not moved (Phase 9). `guard` is checked under the
    lock for the agent of each path that is in an agent's folder."""

    project: str
    path: str
    to: str


class Connect(Command):
    project: str
    source: str
    target: str
    type: EdgeType


class Disconnect(Command):
    project: str
    edge: str


def _refuse_output(node_id: str, action: str) -> None:
    if parse_output_id(node_id) is not None:
        raise PathError(
            "invalid_name",
            f"{node_id!r} is an Output of its agent's output template and cannot be "
            f"{action} on the canvas — edit the output template instead.",
        )


def _move_node(tx: Tx, canvas: Canvas, cmd: MoveNode) -> CommandResult:
    if parse_output_id(cmd.node) is not None:
        raise PathError(
            "invalid_name",
            f"{cmd.node!r} is an Output docked to its agent node and has no position "
            "of its own — move the agent instead.",
        )
    node = _require_node(canvas, cmd.node)
    if node.position is None:
        raise PathError(
            "invalid_name",
            f"{node.type} node {cmd.node!r} is a row inside its agent node and has no "
            "position of its own — move the agent instead.",
        )
    node.position = cmd.position
    return CommandResult(node_id=cmd.node)


def _assert_no_node_collision(canvas: Canvas, subject: Node, path: str) -> None:
    """Refuse repointing a node onto a path another node owns, or above one.
    Folded: NTFS holds one file for `files/a.md` and `files/A.MD`, also while
    the file is missing and no check of the disk sees the spelling.

    Equal or ancestor collisions turn an unrelated node into a wrecking ball:
    RemoveNode(delete_backing=True) on the repointed node would then delete —
    or orphan the canvas pointers into — a folder another node depends on.
    A descendant collision (the new path already lives inside another node's
    owned folder) stays legal: that file was always going to disappear if the
    owning node's folder is removed, so nothing new becomes deletable.

    An agent node owns what is under its folder: a node under the target is
    no collision for it, and another agent node on the target is. So an
    agent node off its folder can go back to it (BUG-053).
    """
    target = path.casefold()
    # A node already nested under THIS node's own CURRENT path (a stage's
    # attached script, say) predates the repoint and makes nothing newly
    # deletable — it was always going to disappear with this node's folder,
    # repoint or not. Without this exemption, a node that owns children could
    # never be re-pointed back to its own original path once that path had
    # briefly gone missing and been restored, breaking SPEC §12 reconcile for
    # exactly the nodes most likely to need it (Phase 1 exit test finding).
    own_prefix = f"{subject.path}/".casefold()
    for other in canvas.nodes:
        if other.id == subject.id:
            continue
        folded = other.path.casefold()
        if folded.startswith(own_prefix):
            continue
        if folded == target:
            raise PathError(
                "name_conflict",
                f"{path!r} is already the backing path of node {other.id!r}",
            )
        if folded.startswith(target + "/") and subject.type != "agent":
            raise PathError(
                "name_conflict",
                f"{path!r} is an ancestor of node {other.id!r}'s path "
                f"({other.path!r}); repointing here would make its folder deletable",
            )


def _assert_node_fits(root: Path, canvas: Canvas, node: Node, path: str) -> None:
    """An agent node stands on an agent folder, and a stage node on a stage
    folder of its parent agent: a node elsewhere has no stages and no runs,
    and its row in the agent node does not lead to its stage. An input or a
    script node stands on a file where PlaceFile can put that node, never on
    a folder: its delete would take the folder. The path may be missing,
    because repoint is the reconcile action (SPEC §12)."""
    if node.type in ("input", "script") and (
        _node_type_for(path) != node.type or confined.is_dir(root, path)
    ):
        raise PathError(
            "invalid_name",
            f"A {node.type} node cannot point at {path!r}. An input stands on a file under files/, "
            "a script on a .py file in an agent's workspace/ or in a stage's scripts/ folder.",
        )
    if node.type == "agent" and agent_folder(path) is None:
        raise PathError(
            "invalid_name", f"An agent node can point only at an agent folder (agents/<name>), not at {path!r}"
        )
    if node.type != "stage":
        return
    parent = canvas.node(node.parent) if node.parent is not None else None
    agent = agent_folder(parent.path) if parent is not None and parent.type == "agent" else None
    if agent is None:
        raise PathError(
            "invalid_name",
            f"Stage node {node.id!r} has no agent node on an agent folder. Point the agent node at its folder first.",
        )
    folder = PurePosixPath(path)
    if folder.parent.as_posix() != workflow_relpath(agent):
        raise PathError(
            "invalid_name",
            f"A stage node can point only at a stage folder of its agent "
            f"({workflow_relpath(agent)}/<number>-<name>), not at {path!r}",
        )
    parse_stage_folder(folder.name)


def _move_agent_node(canvas: Canvas, node: Node, path: str) -> None:
    """The agent node at `path`, and with it the nodes under its old path and
    its stage nodes, wherever they stand now. An old path that is no agent
    folder (a hand edit of canvas.json) takes nothing with it: other nodes
    can be under it that are not this agent's."""
    before = {other.id: other.path for other in canvas.nodes}
    if agent_folder(node.path) is not None:
        _repath_nodes(canvas, node.path, path)
    node.path = path
    workflow = workflow_relpath(PurePosixPath(path).name)
    for child in canvas.nodes:
        if child.type == "stage" and child.parent == node.id:
            child.path = f"{workflow}/{PurePosixPath(child.path).name}"
    # A raising handler discards these changes (`apply` writes the canvas after it).
    moved = [other for other in canvas.nodes if other.path != before[other.id]]
    moved_ids = {other.id for other in moved}
    taken = {other.path.casefold(): other.id for other in canvas.nodes if other.id not in moved_ids}
    for other in moved:
        if other.path.casefold() in taken:
            raise PathError(
                "name_conflict",
                f"{other.path!r} is already the backing path of node {taken[other.path.casefold()]!r}",
            )


def _repoint_node(tx: Tx, canvas: Canvas, cmd: RepointNode) -> CommandResult:
    _refuse_output(cmd.node, "re-pointed")
    path = normalize_relpath(cmd.path).as_posix()
    assert_writable(tx.root, path)
    resolve_in_project(tx.root, path)
    require_exact_path(tx.root, path)
    node = _require_node(canvas, cmd.node)
    _assert_node_fits(tx.root, canvas, node, path)
    _assert_no_node_collision(canvas, node, path)
    if node.type == "agent":
        _move_agent_node(canvas, node, path)
    else:
        node.path = path
    return CommandResult(node_id=cmd.node)


def _remove_node(tx: Tx, canvas: Canvas, cmd: RemoveNode) -> CommandResult:
    _refuse_output(cmd.node, "removed")
    node = _require_node(canvas, cmd.node)
    changed: list[str] = []
    if cmd.delete_backing:
        assert_writable(tx.root, node.path)
        resolve_in_project(tx.root, node.path)
        require_exact_path(tx.root, node.path)
        if node.path in (".", "agents"):
            # A hand edit of canvas.json: the repoint refuses these. A delete
            # here would take every agent, and no one agent's guard covers that.
            raise PathError("invalid_name", f"{node.path!r} holds every agent, and a node cannot delete it")
        agent = agent_of(node.path)
        if agent is not None and cmd.guard is not None:
            cmd.guard(agent)
        what = confined.kind(tx.root, node.path)
        if what == "dir" and node.type in ("input", "script"):
            # The file is gone and a folder has its name: its files are not this node's.
            raise PathError(
                "invalid_name",
                f"{node.path!r} is a folder now, and a {node.type} node stands on a file. "
                "Nothing was deleted. Remove the node without its file, or delete the folder.",
            )
        if what == "dir":
            tx.rmtree(node.path)
            changed.append(node.path)
        elif what in ("file", "link"):
            tx.unlink(node.path)
            changed.append(node.path)
    _drop_subtree(canvas, node.path)
    return CommandResult(changed_paths=changed)


def _node_type_for(path: str) -> Literal["input", "script"] | None:
    """The node a file at `path` may have: an Input for a file at any depth
    under files/ (BUG-017: the Files panel lists files/ recursively, so a
    folder dropped in whole must be placeable file by file), a Script for a
    .py in an agent's workspace or in a stage's scripts folder. None: the
    file has no node of its own."""
    parts = PurePosixPath(path).parts
    if not parts:
        return None
    if parts[0] == "files" and len(parts) >= 2:
        return "input"
    if parts[-1].endswith(".py") and (
        (len(parts) == 4 and parts[0] == "agents" and parts[2] == "workspace")
        or (len(parts) == 6 and parts[0] == "agents" and parts[2] == WORKFLOW_DIR and parts[4] == "scripts")
    ):
        return "script"
    return None


def _place_file(tx: Tx, canvas: Canvas, cmd: PlaceFile) -> CommandResult:
    path = normalize_relpath(cmd.path).as_posix()
    resolve_in_project(tx.root, path)
    if not confined.is_file(tx.root, path):
        raise PathError("not_found", f"{cmd.path!r} is not a file in this project")
    require_exact_path(tx.root, path)
    parts = PurePosixPath(path).parts
    if len(parts) >= 4 and parts[0] == "agents" and parts[2] == "runs":
        # SPEC §2, §12: what a run produced reaches the canvas through the
        # agent's output template, never as a node of its own.
        raise PathError(
            "invalid_name",
            f"{cmd.path!r} is a file of a run and has no node of its own — promote it "
            "to the agent's output template instead.",
        )
    node_type = _node_type_for(path)
    if node_type is None:
        raise PathError(
            "invalid_name",
            f"{cmd.path!r} has no node of its own. Only a file under files/, or a .py file "
            "in an agent's workspace/ or in a stage's scripts/ folder, can be on the canvas.",
        )
    # Folded: a node in another case stands on this same file.
    if any(node.path.casefold() == path.casefold() for node in canvas.nodes):
        raise PathError("name_conflict", f"{cmd.path!r} already has a node")
    node = Node(id=new_id("n"), type=node_type, path=path, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id)


def _assert_renamable(path: str) -> None:
    """A file may be renamed or moved only where files can be imported
    (files/, an agent's workspace/ or workflow/). A run's files are records;
    a stage's rules.md is the stage itself."""
    parts = PurePosixPath(path).parts
    if len(parts) >= 3 and parts[0] == "agents" and parts[2] == "runs":
        raise PathError(
            "invalid_name",
            f"{path!r} is in a run folder: a run's files are records. Delete the run as a whole instead.",
        )
    # Case-folded: on NTFS `RULES.md` is the stage's rules.md.
    if (
        len(parts) == 5
        and parts[0] == "agents"
        and parts[2] == WORKFLOW_DIR
        and parts[4].casefold() == "rules.md"
    ):
        raise PathError("invalid_name", f"{path!r} is the rules of a stage. Rename the stage instead.")
    try:
        assert_import_target(PurePosixPath(path).parent.as_posix())
    except PathError:
        raise PathError(
            "invalid_name",
            f"{path!r} is not in a folder where a file can be renamed: files/, "
            "an agent's workspace/ or its workflow/.",
        ) from None


def _move_file(tx: Tx, canvas: Canvas, cmd: MoveFile) -> CommandResult:
    path = normalize_relpath(cmd.path).as_posix()
    to = normalize_relpath(cmd.to).as_posix()
    for agent in filter(None, (agent_of(path), agent_of(to))):
        require_free_agent(tx.root, agent, cmd.guard)
    if path == to:
        raise PathError("invalid_name", f"{path!r} already has that name")
    _assert_renamable(path)
    _assert_renamable(to)
    assert_writable(tx.root, path)
    assert_writable(tx.root, to)
    require_exact_path(tx.root, path)
    require_exact_path(tx.root, to)
    what = confined.kind(tx.root, path)
    if what is None:
        raise PathError("not_found", f"{path!r} is not a file in this project")
    if what != "file":
        thing = "folder" if what == "dir" else "link"
        raise PathError("invalid_name", f"{path!r} is a {thing}; only a file can be renamed")
    if confined.exists(tx.root, to):
        raise PathError("name_conflict", f"{to!r} already exists")
    parent = PurePosixPath(to).parent.as_posix()
    if not confined.is_dir(tx.root, parent):
        raise PathError("not_found", f"{parent!r} is not a folder in this project")
    followers = [node for node in canvas.nodes if node.path == path]
    # A node whose file is missing still owns its path: `exists` does not see
    # it. Two nodes on one path would let RemoveNode(delete_backing=True) on
    # the stale one delete the file of the moved one.
    owner = next((node for node in canvas.nodes if node.path == to and node not in followers), None)
    if owner is not None:
        raise PathError("name_conflict", f"{to!r} is already the backing path of node {owner.id!r}")
    for node in followers:
        if node.type != _node_type_for(to):
            raise PathError(
                "invalid_name",
                f"{path!r} is shown by a {node.type} node, which cannot show {to!r}. Choose a "
                f"name where a {node.type} file can be, or remove the node first.",
            )
    tx.move(path, to)
    for node in followers:
        node.path = to
    return CommandResult(changed_paths=[path, to])


def _template_outputs(tx: Tx, canvas: Canvas, endpoint: str) -> frozenset[str]:
    """The derived Output ids of the agent a derived `endpoint` names, read
    from its output template; empty when `endpoint` is no Output id. An id
    whose name the template does not hold is refused here, by name."""
    parsed = parse_output_id(endpoint)
    if parsed is None:
        return frozenset()
    agent_id, name = parsed
    agent = canvas.node(agent_id)
    if agent is None or agent.type != "agent":
        raise PathError("not_found", f"Edge endpoint {endpoint!r}: no agent node {agent_id!r}")
    slug = PurePosixPath(agent.path).name
    names = [entry.name for entry in read_agent_settings(tx.root, slug).outputs]
    if name not in names:
        raise PathError(
            "not_found", f"{name!r} is not in the output template of agent {slug!r}"
        )
    return frozenset(output_id(agent_id, entry) for entry in names)


def _connect(tx: Tx, canvas: Canvas, cmd: Connect) -> CommandResult:
    outputs = _template_outputs(tx, canvas, cmd.source) | _template_outputs(tx, canvas, cmd.target)
    validate_edge(canvas, cmd.source, cmd.target, cmd.type, outputs)
    edge = Edge(id=new_id("e"), source=cmd.source, target=cmd.target, type=cmd.type)
    canvas.edges.append(edge)
    return CommandResult(edge_id=edge.id)


def _disconnect(tx: Tx, canvas: Canvas, cmd: Disconnect) -> CommandResult:
    remaining = [edge for edge in canvas.edges if edge.id != cmd.edge]
    if len(remaining) == len(canvas.edges):
        raise PathError("not_found", f"No edge {cmd.edge!r}")
    canvas.edges = remaining
    return CommandResult()


CANVAS_HANDLERS[MoveNode] = _move_node
CANVAS_HANDLERS[RepointNode] = _repoint_node
CANVAS_HANDLERS[RemoveNode] = _remove_node
CANVAS_HANDLERS[PlaceFile] = _place_file
CANVAS_HANDLERS[MoveFile] = _move_file
CANVAS_HANDLERS[Connect] = _connect
CANVAS_HANDLERS[Disconnect] = _disconnect
