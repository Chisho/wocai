"""Agents, stages, scripts and agent settings (`agent.json`, with its output
template) — the object commands behind `wocai/api/objects.py` and the
settings route (TASK-051 B1, TASK-052)."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from wocai.store import confined
from wocai.store.canvas import Canvas, Node, Position, new_id, output_id
from wocai.store.commands.base import (
    CANVAS_HANDLERS,
    AgentGuard,
    Command,
    CommandResult,
    GuardedCommand,
    _drop_subtree,
)
from wocai.store.config import CopilotModel
from wocai.store.layout import (
    WORKFLOW_DIR,
    insert_stage_number,
    next_stage_number,
    parse_stage_folder,
    renumber,
    stage_folder,
    workflow_relpath,
)
from wocai.store.paths import (
    PathError,
    assert_writable,
    is_usable_relpath,
    normalize_relpath,
    refuse_unusable,
    relpath_for_model,
    resolve_in_project,
    slugify,
    validate_segment,
)
from wocai.store.runstate import RUNTIME_OWNED
from wocai.store.scaffold import scaffold_agent, scaffold_stage
from wocai.store.tx import Tx

_RUNTIME_OWNED_FOLDED = frozenset(name.casefold() for name in RUNTIME_OWNED)


def require_agent(root: Path, agent: str) -> None:
    """`agent` is the exact name of a real agent folder. NTFS also opens
    `agents/extractor` for `Extractor` and for its 8.3 name `EXTRAC~1`, but a
    run is held under the exact name, and the nodes, the mirror and the
    history use it. Another spelling would pass the live-run guard and leave
    those behind, so this check comes before the guard. When the folder has
    the name in another case, the message names the spelling on disk."""
    validate_segment(agent)
    folders = confined.listdir(root, "agents") if confined.is_dir(root, "agents") else []
    if (agent, "dir") in folders:
        return
    on_disk = next((name for name, what in folders if what == "dir" and name.casefold() == agent.casefold()), None)
    if on_disk is None:
        raise PathError("not_found", f"No agent named {agent!r}")
    raise PathError(
        "not_found",
        f"No agent named {agent!r}. The folder on disk is {on_disk!r}: a rename outside the app "
        "made the two names differ. Rename the folder back to the exact name.",
    )


def require_free_agent(root: Path, agent: str, guard: AgentGuard | None) -> None:
    """The check of a structural handler, under the lock: the exact name,
    then the caller's live-run guard."""
    require_agent(root, agent)
    if guard is not None:
        guard(agent)


def require_exact_path(root: Path, relpath: str) -> None:
    """Each component of `relpath` that exists is in the listing of its
    parent folder, exactly. NTFS finds a file or a folder in any case and by
    its 8.3 name, but the live-run guards and the other nodes compare paths
    as text, so another spelling at any level would pass them. A name that
    nothing has passes: a node may point at a path that is missing."""
    parent = "."
    for part in normalize_relpath(relpath).parts:
        here = part if parent == "." else f"{parent}/{part}"
        if not confined.exists(root, here):
            return
        names = [name for name, _ in confined.listdir(root, parent)]
        if part not in names:
            on_disk = next((name for name in names if name.casefold() == part.casefold()), None)
            spelled = f": the name on disk is {on_disk!r}" if on_disk is not None else ""
            raise PathError("not_found", f"{here!r} is another spelling of a name on disk{spelled}")
        parent = here


def _repath_nodes(canvas: Canvas, old_prefix: str, new_prefix: str) -> None:
    """Move every node at or beneath `old_prefix` to sit beneath `new_prefix`."""
    for node in canvas.nodes:
        if node.path == old_prefix:
            node.path = new_prefix
        elif node.path.startswith(old_prefix + "/"):
            node.path = new_prefix + node.path[len(old_prefix) :]


def workflow_folders(root: Path, agent: str) -> tuple[list[str], list[str]]:
    """The real folders of the agent's workflow: the numbered stage folders
    in execution order, and the stray ones. A stray folder has no stage
    number, or a name that the app cannot use (SPEC §12): that name is no
    stage, and it cannot go into a JSON answer or a run's record."""
    validate_segment(agent)
    workflow = workflow_relpath(agent)
    if not confined.is_dir(root, workflow):
        raise PathError("not_found", f"Agent {agent!r} has no workflow")
    numbered: list[tuple[int, str]] = []
    stray: list[str] = []
    for name, what in confined.listdir(root, workflow):
        if what != "dir":
            continue
        try:
            if is_usable_relpath(f"{workflow}/{name}"):
                numbered.append((parse_stage_folder(name)[0], name))
            else:
                stray.append(name)
        except PathError:
            stray.append(name)
    return [name for _, name in sorted(numbered)], sorted(stray)


def _stage_folders(root: Path, agent: str) -> list[str]:
    """The names of the real folders in the agent's workflow folder."""
    stages, stray = workflow_folders(root, agent)
    return stages + stray


def _require_stage_folder(root: Path, agent: str, folder: str) -> None:
    """`folder` is the exact name of a numbered, real stage folder of `agent`.
    NTFS would find `10-EXTRACT` too, and the node of `10-extract` would then
    stay. A link or a junction is not listed as a folder."""
    validate_segment(folder)
    parse_stage_folder(folder)
    if folder not in _stage_folders(root, agent):
        raise PathError("not_found", f"No stage folder {folder!r}")


def _stage_numbers(root: Path, agent: str) -> list[int]:
    return sorted(parse_stage_folder(name)[0] for name in _stage_folders(root, agent))


def _apply_stage_order(tx: Tx, canvas: Canvas, agent: str, ordered: list[str]) -> None:
    """Renumber `ordered` folder names to 10, 20, 30 … in two collision-free passes.

    Every folder moves to a temp name first because a direct rename collides
    whenever a stage takes a number another stage currently holds.

    Both passes roll back on failure. A rename of a folder raises ordinary
    OSErrors on Windows — an editor or a virus scanner holding a handle inside a
    stage folder is enough — and without rollback a failure strands the entire
    workflow under meaningless .reorder-N names, with the mapping back to real
    names living only in this function's locals. The in-memory canvas needs no
    rollback: apply() writes canvas.json only after the handler returns, so a
    raising handler discards its canvas mutations along with the transaction.
    """
    targets = renumber([parse_stage_folder(name)[1] for name in ordered])
    prefix = workflow_relpath(agent)
    # Every stage before the first move: `Tx.move` checks only the folder it
    # moves, and a refusal of the second stage would leave the first under
    # its temp name (SPEC §12). The rollback below is for OSErrors only.
    folders = [f"{prefix}/{name}" for name in ordered]
    refuse_unusable(folders)
    for folder in folders:
        refuse_unusable([rel for rel, _ in confined.walk(tx.root, folder)])
    staged: list[tuple[str, str]] = []
    finished: list[tuple[str, str]] = []
    try:
        for index, name in enumerate(ordered):
            temp = f"{prefix}/.reorder-{index}"
            tx.move(f"{prefix}/{name}", temp)
            staged.append((name, temp))
        for (old_name, temp), new_name in zip(staged, targets):
            tx.move(temp, f"{prefix}/{new_name}")
            finished.append((f"{prefix}/{new_name}", old_name))
            _repath_nodes(canvas, f"{prefix}/{old_name}", f"{prefix}/{new_name}")
    except OSError:
        # Rollback only: the transaction is discarded, no op recorded — the
        # handler re-raises, so apply() writes no entry for these moves.
        for final_path, original_name in reversed(finished):
            confined.rename(tx.root, final_path, f"{prefix}/{original_name}")
        for original_name, temp in reversed(staged):
            if confined.exists(tx.root, temp):
                confined.rename(tx.root, temp, f"{prefix}/{original_name}")
        raise


class CreateAgent(Command):
    project: str
    name: str
    position: Position


class RenameAgent(GuardedCommand):
    project: str
    agent: str
    name: str


class DeleteAgent(GuardedCommand):
    project: str
    agent: str


def _create_agent(tx: Tx, canvas: Canvas, cmd: CreateAgent) -> CommandResult:
    slug = slugify(cmd.name)
    if confined.exists(tx.root, f"agents/{slug}"):
        raise PathError("name_conflict", f"An agent named {slug!r} already exists")
    scaffold_agent(tx, slug)
    agent = Node(id=new_id("n"), type="agent", path=f"agents/{slug}", position=cmd.position)
    canvas.nodes.append(agent)
    return CommandResult(
        node_id=agent.id,
        changed_paths=[f"agents/{slug}/soul.md", f"agents/{slug}/agent.json"],
    )


def _rename_agent(tx: Tx, canvas: Canvas, cmd: RenameAgent) -> CommandResult:
    require_free_agent(tx.root, cmd.agent, cmd.guard)
    slug = slugify(cmd.name)
    if slug != cmd.agent and confined.exists(tx.root, f"agents/{slug}"):
        raise PathError("name_conflict", f"An agent named {slug!r} already exists")
    tx.move(f"agents/{cmd.agent}", f"agents/{slug}")
    _repath_nodes(canvas, f"agents/{cmd.agent}", f"agents/{slug}")
    return CommandResult(changed_paths=[f"agents/{slug}"])


def _delete_agent(tx: Tx, canvas: Canvas, cmd: DeleteAgent) -> CommandResult:
    require_free_agent(tx.root, cmd.agent, cmd.guard)
    tx.rmtree(f"agents/{cmd.agent}")
    _drop_subtree(canvas, f"agents/{cmd.agent}")
    return CommandResult(changed_paths=[f"agents/{cmd.agent}"])


CANVAS_HANDLERS[CreateAgent] = _create_agent
CANVAS_HANDLERS[RenameAgent] = _rename_agent
CANVAS_HANDLERS[DeleteAgent] = _delete_agent


class CreateStage(GuardedCommand):
    project: str
    agent: str
    name: str
    after: int | None = None  # insert after this stage number
    at_front: bool = False    # insert before the first stage


class RenameStage(GuardedCommand):
    project: str
    agent: str
    folder: str
    name: str


class ReorderStages(GuardedCommand):
    project: str
    agent: str
    order: list[str]  # every current folder name, in the desired order


class DeleteStage(GuardedCommand):
    """`must_be_undoable` refuses a folder that undo could not restore,
    because a file in it is above the history cap: the Assistant's tool
    promises that undo restores the stage. The UI's delete does not ask this."""

    project: str
    agent: str
    folder: str
    must_be_undoable: bool = False


def _agent_node_id(canvas: Canvas, agent: str) -> str | None:
    """The agent's node on the canvas, or None when it has none — a folder
    copied in by hand, not placed yet."""
    return next(
        (n.id for n in canvas.nodes if n.type == "agent" and n.path == f"agents/{agent}"),
        None,
    )


def _create_stage(tx: Tx, canvas: Canvas, cmd: CreateStage) -> CommandResult:
    root = tx.root
    require_free_agent(root, cmd.agent, cmd.guard)
    slug = slugify(cmd.name)
    numbers = _stage_numbers(root, cmd.agent)
    # Before any write: a stage row needs its agent node to live in.
    parent = _agent_node_id(canvas, cmd.agent)
    if parent is None:
        raise PathError("not_found", f"Agent {cmd.agent!r} has no node on the canvas")

    if cmd.at_front:
        number = insert_stage_number(numbers, None)
    elif cmd.after is not None:
        number = insert_stage_number(numbers, cmd.after)
    else:
        number = next_stage_number(numbers)

    if number is None:
        # No gap left between the neighbours: reopen gaps, then place again.
        ordered = sorted(
            _stage_folders(root, cmd.agent),
            key=lambda name: parse_stage_folder(name)[0],
        )
        # Where the anchor sits in the CURRENT order, captured before renumbering.
        # _apply_stage_order moves every stage to (its index + 1) * 10, so the
        # anchor's new number follows from its POSITION, not from its old number.
        # Deriving it from the old number is only correct while nothing has been
        # inserted ahead of the anchor — otherwise the new stage lands *before*
        # the stage the caller asked to insert it after.
        anchor_rank = None if cmd.at_front else sorted(numbers).index(cmd.after) + 1
        _apply_stage_order(tx, canvas, cmd.agent, ordered)
        numbers = _stage_numbers(root, cmd.agent)
        if anchor_rank is None:
            number = insert_stage_number(numbers, None)
        else:
            number = insert_stage_number(numbers, anchor_rank * 10)
        if number is None:
            raise PathError("invalid_name", "Cannot place a stage even after renumbering")

    folder = stage_folder(number, slug)
    if confined.exists(root, f"{workflow_relpath(cmd.agent)}/{folder}"):
        raise PathError("name_conflict", f"Stage folder {folder!r} already exists")
    try:
        deliverables = [entry.name for entry in read_agent_settings(root, cmd.agent).outputs]
    except PathError:
        # An agent.json that does not read is reported where it is read;
        # the stub then says the template declares nothing yet.
        deliverables = []
    scaffold_stage(tx, cmd.agent, folder, slug, deliverables)
    node = Node(
        id=new_id("n"),
        type="stage",
        path=f"agents/{cmd.agent}/{WORKFLOW_DIR}/{folder}",
        parent=parent,
    )
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id, changed_paths=[f"{node.path}/rules.md"])


def _rename_stage(tx: Tx, canvas: Canvas, cmd: RenameStage) -> CommandResult:
    require_free_agent(tx.root, cmd.agent, cmd.guard)
    _require_stage_folder(tx.root, cmd.agent, cmd.folder)
    number, _ = parse_stage_folder(cmd.folder)
    prefix = workflow_relpath(cmd.agent)
    new_folder = stage_folder(number, slugify(cmd.name))
    if new_folder != cmd.folder and confined.exists(tx.root, f"{prefix}/{new_folder}"):
        raise PathError("name_conflict", f"Stage folder {new_folder!r} already exists")
    tx.move(f"{prefix}/{cmd.folder}", f"{prefix}/{new_folder}")
    _repath_nodes(canvas, f"{prefix}/{cmd.folder}", f"{prefix}/{new_folder}")
    return CommandResult(changed_paths=[f"{prefix}/{new_folder}"])


def _reorder_stages(tx: Tx, canvas: Canvas, cmd: ReorderStages) -> CommandResult:
    require_free_agent(tx.root, cmd.agent, cmd.guard)
    stages, stray = workflow_folders(tx.root, cmd.agent)
    if stray:
        names = ", ".join(repr(name) for name in stray)
        raise PathError(
            "invalid_name",
            f"The workflow of {cmd.agent!r} holds folders with no usable stage name ({names}), "
            "and they stop the order. Rename them like 30-name, or remove them.",
        )
    if sorted(cmd.order) != sorted(stages):
        raise PathError("invalid_name", "The order must list every stage exactly once")
    _apply_stage_order(tx, canvas, cmd.agent, cmd.order)
    return CommandResult(changed_paths=[f"agents/{cmd.agent}/workflow"])


def _refuse_above_cap(tx: Tx, folder: str) -> None:
    """Refuse `folder` when a file in it is above the history cap: the entry
    of its delete could not restore that file. By `lstat` size: no file is
    read."""
    above = []
    for rel, what in confined.walk(tx.root, folder):
        info = confined.lstat(tx.root, rel)
        if what == "file" and info is not None and info.st_size > tx.blob_cap:
            above.append(f"{rel} ({info.st_size:,} bytes)")
    if above:
        raise PathError(
            "history_unavailable",
            f"Nothing was deleted: undo could not restore {', '.join(above)}, because the history "
            f"keeps a file of at most {tx.blob_cap:,} bytes. The user can delete the folder by hand.",
        )


def _delete_stage(tx: Tx, canvas: Canvas, cmd: DeleteStage) -> CommandResult:
    require_free_agent(tx.root, cmd.agent, cmd.guard)
    _require_stage_folder(tx.root, cmd.agent, cmd.folder)
    if cmd.must_be_undoable:
        _refuse_above_cap(tx, f"agents/{cmd.agent}/workflow/{cmd.folder}")
    tx.rmtree(f"agents/{cmd.agent}/workflow/{cmd.folder}")
    _drop_subtree(canvas, f"agents/{cmd.agent}/workflow/{cmd.folder}")
    return CommandResult(changed_paths=[f"agents/{cmd.agent}/workflow/{cmd.folder}"])


class PlaceStage(Command):
    """A node for a stage folder that has none: a run executes the folder
    with or without a node (BUG-052). Only a node, as a row of its agent: no
    file changes, so a live run does not stop it, and undo removes it. A stage
    node of this agent in another case of the folder takes the exact name."""

    project: str
    agent: str
    folder: str


def _place_stage(tx: Tx, canvas: Canvas, cmd: PlaceStage) -> CommandResult:
    require_agent(tx.root, cmd.agent)
    _require_stage_folder(tx.root, cmd.agent, cmd.folder)
    parent = _agent_node_id(canvas, cmd.agent)
    if parent is None:
        raise PathError("not_found", f"Agent {cmd.agent!r} has no node on the canvas")
    path = f"{workflow_relpath(cmd.agent)}/{cmd.folder}"
    # Folded: NTFS finds this folder for a node of another case too, and two
    # nodes on one folder would let a delete of one leave the other behind.
    taken = [node for node in canvas.nodes if node.path.casefold() == path.casefold()]
    if len(taken) == 1 and taken[0].path != path and taken[0].type == "stage" and taken[0].parent == parent:
        # This agent's row of this folder, in another case: it takes the
        # exact name, and keeps its id and its edges.
        _repath_nodes(canvas, taken[0].path, path)
        return CommandResult(node_id=taken[0].id)
    if taken:
        raise PathError("name_conflict", f"{path!r} already has a node, {taken[0].id!r}")
    node = Node(id=new_id("n"), type="stage", path=path, parent=parent)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id)


CANVAS_HANDLERS[CreateStage] = _create_stage
CANVAS_HANDLERS[RenameStage] = _rename_stage
CANVAS_HANDLERS[ReorderStages] = _reorder_stages
CANVAS_HANDLERS[DeleteStage] = _delete_stage
CANVAS_HANDLERS[PlaceStage] = _place_stage


class CreateScript(Command):
    project: str
    owner: str  # project-relative folder the script lives in
    name: str
    position: Position


_SCRIPT_HOMES = (
    "a stage's scripts folder (agents/<agent>/workflow/<stage>/scripts) or an "
    "agent's workspace (agents/<agent>/workspace)"
)


SCRIPT_STUB = '''"""{name}."""


def main() -> None:
    raise NotImplementedError("Write what this script should do.")


if __name__ == "__main__":
    main()
'''


def _assert_script_home(owner: PurePosixPath) -> None:
    """BUG-008. A designed script must live where AgentScope.resolve_script
    lets an agent run it: a stage's scripts/ folder or the agent's workspace.
    A run folder is a record, not a place to design in, so it is not a home
    for a Script node even though an agent may run scripts there.

    In the handler, not the route: the UI's drop targets, the API and the
    Assistant's add_node all arrive here, and one rule in one place cannot
    drift.
    """
    parts = owner.parts
    in_workspace = len(parts) == 3 and parts[0] == "agents" and parts[2] == "workspace"
    in_stage_scripts = (
        len(parts) == 5
        and parts[0] == "agents"
        and parts[2] == WORKFLOW_DIR
        and parts[4] == "scripts"
    )
    if not (in_workspace or in_stage_scripts):
        raise PathError(
            "invalid_name",
            f"A script cannot live at {owner.as_posix()!r}. Put it in {_SCRIPT_HOMES} — "
            "the places an agent can run it from.",
        )


def _create_script(tx: Tx, canvas: Canvas, cmd: CreateScript) -> CommandResult:
    root = tx.root
    slug = slugify(cmd.name)
    home = normalize_relpath(cmd.owner)
    _assert_script_home(home)
    resolve_in_project(root, cmd.owner)
    require_agent(root, home.parts[1])
    if len(home.parts) == 5:
        _require_stage_folder(root, home.parts[1], home.parts[3])
    if not confined.is_dir(root, cmd.owner):
        raise PathError("not_found", f"{cmd.owner!r} is not a folder in this project")
    # Build the relpath from the normalized owner, never by string concatenation:
    # concatenation preserves whatever the caller sent, so owner "." produced the
    # registry path "./root.py" — an entry that neither _not_on_canvas's set comparison
    # nor _repath_nodes' prefix matching can ever match against a real disk path.
    relpath = (home / f"{slug}.py").as_posix()
    # _assert_script_home above only gates the NAME — it never touches disk.
    # This gates the RESOLVED location, so an owner like agents/x/workspace
    # that is a symlink into history/ or assistant/ is still refused, the
    # same way it would be for any other mutation handler. A hard link is
    # the known BUG-005 gap (resolve() cannot see through it) and is not
    # caught by either check.
    assert_writable(root, relpath)
    resolve_in_project(root, relpath)
    if confined.exists(root, relpath):
        raise PathError("name_conflict", f"{relpath!r} already exists")
    tx.write_text(relpath, SCRIPT_STUB.format(name=slug))
    node = Node(id=new_id("n"), type="script", path=relpath, position=cmd.position)
    canvas.nodes.append(node)
    return CommandResult(node_id=node.id, changed_paths=[relpath])


CANVAS_HANDLERS[CreateScript] = _create_script


class OutputEntry(BaseModel):
    """One entry of an agent's output template (SPEC §2): a file the agent
    delivers, named relative to its run folder."""

    name: str
    description: str = ""

    @field_validator("name")
    @classmethod
    def _run_relative(cls, value: str) -> str:
        name = relpath_for_model(value)
        if name == ".":
            raise ValueError("An output needs a file name")
        # Case-folded like the uniqueness check below (security M-2): on
        # NTFS `Run.json` is `run.json`.
        if name.casefold() in _RUNTIME_OWNED_FOLDED:
            raise ValueError(f"{name} is the runtime's own record, not something an agent delivers")
        return name


class AgentSettings(BaseModel):
    """`agent.json` (SPEC §2, §3). Null means "use the app default" — an
    explicit absence, not a zero, so raising an app default lifts every
    agent that never overrode it. `model` is the Copilot model of the
    agent's stages, free text (copilot-local design §8.2);
    `time_limit_minutes` the time limit of one stage attempt, bounded as
    `Defaults.stage_time_limit_minutes` is. `outputs` is the output
    template: the only source of the agent's Output nodes, in this order."""

    model: CopilotModel | None = None
    time_limit_minutes: int | None = Field(default=None, gt=0, le=600)
    outputs: list[OutputEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_names(self) -> AgentSettings:
        # Case-folded: on NTFS Report.md and report.md are one file.
        seen: set[str] = set()
        for entry in self.outputs:
            key = entry.name.casefold()
            if key in seen:
                raise ValueError(f"The output template names {entry.name!r} twice")
            seen.add(key)
        return self


def settings_text(settings: AgentSettings) -> str:
    """agent.json as the app writes it, and as the export writes it."""
    return settings.model_dump_json(indent=2) + "\n"


def _invalid_settings(code: str, agent: str, exc: ValidationError) -> PathError:
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    return PathError(
        code,
        f"agents/{agent}/agent.json is not valid settings",
        detail=f"{location}: {first['msg']}" if location else first["msg"],
    )


def read_agent_settings(root: Path, agent: str) -> AgentSettings:
    """`agent.json` as the store reads it everywhere. A file that does not
    parse is named, never replaced by defaults."""
    validate_segment(agent)
    relpath = f"agents/{agent}/agent.json"
    resolve_in_project(root, relpath)
    if not confined.is_file(root, relpath):
        raise PathError("not_found", f"No agent named {agent!r}")
    try:
        return AgentSettings.model_validate_json(confined.read_text(root, relpath))
    except ValidationError as exc:
        raise _invalid_settings("not_found", agent, exc) from exc
    except UnicodeDecodeError as exc:
        raise PathError(
            "not_found", f"agents/{agent}/agent.json is not valid settings", detail="not UTF-8 text"
        ) from exc


class UpdateAgentSettings(Command):
    """A partial edit of `agent.json`: only the fields the caller set
    (`model_fields_set`) are merged into the document on disk, under the
    project lock, so a model change never drops the output template and a
    template edit never drops the model.

    `append_output` is narrower still: one new entry, appended here, under
    the lock, to the template of the CURRENT document on disk rather than
    to a settings snapshot the caller read before acquiring it.

    A canvas command for one reason (SPEC §7 item 7): an Output removed from
    the template takes its chain edges with it, in the same entry. A disk
    edit of the template does not — those edges show broken instead."""

    project: str
    agent: str
    model: str | None = None
    time_limit_minutes: int | None = None
    outputs: list[OutputEntry] = Field(default_factory=list)
    append_output: OutputEntry | None = None
    """One entry added at the end of the output template (R11, the Files
    panel's Promote), merged here under the lock, so the rest of the
    template comes from the document on disk. Never sent with `outputs`."""


_SETTINGS_FIELDS = frozenset({"model", "time_limit_minutes", "outputs"})


def _update_agent_settings(tx: Tx, canvas: Canvas, cmd: "UpdateAgentSettings") -> CommandResult:
    require_agent(tx.root, cmd.agent)
    relpath = f"agents/{cmd.agent}/agent.json"
    current = read_agent_settings(tx.root, cmd.agent)
    changes = cmd.model_dump(include=set(cmd.model_fields_set & _SETTINGS_FIELDS))
    if cmd.append_output is not None:
        if "outputs" in cmd.model_fields_set:
            raise PathError(
                "invalid_name",
                "append_output cannot be combined with an outputs edit in the same command",
            )
        name = cmd.append_output.name
        if name.casefold() in {entry.name.casefold() for entry in current.outputs}:
            raise PathError(
                "name_conflict", f"{name!r} is already in the output template of agent {cmd.agent!r}"
            )
        changes["outputs"] = [*current.outputs, cmd.append_output]
    try:
        merged = AgentSettings.model_validate({**current.model_dump(), **changes})
    except ValidationError as exc:
        raise _invalid_settings("invalid_name", cmd.agent, exc) from exc
    tx.write_text(relpath, settings_text(merged))
    removed = {e.name for e in current.outputs} - {e.name for e in merged.outputs}
    agent_id = _agent_node_id(canvas, cmd.agent)
    if removed and agent_id is not None:
        gone = {output_id(agent_id, name) for name in removed}
        canvas.edges = [
            edge for edge in canvas.edges if edge.source not in gone and edge.target not in gone
        ]
    return CommandResult(changed_paths=[relpath])


CANVAS_HANDLERS[UpdateAgentSettings] = _update_agent_settings
