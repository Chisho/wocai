import os
from pathlib import Path

import pytest

from tests.junctions import make_junction, short_name
from wocai.store import confined
from wocai.store.canvas import Node, Position, output_id, read_canvas, write_canvas
from wocai.store.commands import (
    Author,
    Connect,
    CreateAgent,
    CreateProject,
    CreateScript,
    CreateStage,
    DeleteFile,
    DeleteProject,
    DeleteStage,
    Disconnect,
    ImportedFile,
    ImportFiles,
    MoveFile,
    MoveNode,
    PlaceFile,
    PlaceStage,
    RemoveNode,
    RenameProject,
    RenameStage,
    ReorderStages,
    RepointNode,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.history import sha256
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return store


async def test_importing_files_copies_them_and_creates_input_nodes(store):
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="a.txt", content=b"A"), ImportedFile(path="b.txt", content=b"B")],
            place=ORIGIN,
        ),
        USER,
    )
    root = store.project_root("demo")
    assert (root / "files" / "a.txt").read_bytes() == b"A"
    inputs = [n for n in read_canvas(root).nodes if n.type == "input"]
    assert sorted(n.path for n in inputs) == ["files/a.txt", "files/b.txt"]


async def test_imported_nodes_are_fanned_out_so_they_do_not_stack(store):
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="a.txt", content=b"A"), ImportedFile(path="b.txt", content=b"B")],
            place=Position(x=100, y=100),
        ),
        USER,
    )
    inputs = [n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input"]
    assert len({(n.position.x, n.position.y) for n in inputs}) == 2


async def test_a_name_collision_on_import_gets_a_numeric_suffix(store):
    for _ in range(2):
        await store.apply(
            ImportFiles(
                project="demo",
                files=[ImportedFile(path="dup.txt", content=b"x")],
                place=ORIGIN,
            ),
            USER,
        )
    names = sorted(p.name for p in (store.project_root("demo") / "files").iterdir())
    assert names == ["dup (2).txt", "dup.txt"]


async def test_importing_a_file_whose_name_escapes_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(
            ImportFiles(
                project="demo",
                files=[ImportedFile(path="../evil.txt", content=b"x")],
                place=ORIGIN,
            ),
            USER,
        )


async def test_writing_a_file_saves_it(store):
    await store.apply(
        WriteFile(project="demo", path="agents/extractor/soul.md", text="# rewritten"), USER
    )
    soul = store.project_root("demo") / "agents" / "extractor" / "soul.md"
    assert soul.read_text(encoding="utf-8") == "# rewritten"


async def test_writing_a_file_with_a_matching_base_sha_writes(store):
    soul = store.project_root("demo") / "agents" / "extractor" / "soul.md"
    matching = sha256(soul.read_bytes())
    await store.apply(
        WriteFile(
            project="demo", path="agents/extractor/soul.md", text="# rewritten", base_sha=matching
        ),
        USER,
    )
    assert soul.read_text(encoding="utf-8") == "# rewritten"


async def test_writing_a_file_with_a_stale_base_sha_is_refused_and_writes_nothing(store):
    soul = store.project_root("demo") / "agents" / "extractor" / "soul.md"
    original = soul.read_text(encoding="utf-8")
    entries_before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(
            WriteFile(
                project="demo",
                path="agents/extractor/soul.md",
                text="# rewritten",
                base_sha="not-the-real-sha",
            ),
            USER,
        )
    assert exc.value.code == "write_conflict"
    assert soul.read_text(encoding="utf-8") == original
    assert len(store.history("demo").entries) == entries_before


async def test_writing_a_missing_file_with_a_base_sha_is_refused(store):
    target = store.project_root("demo") / "files" / "ghost.md"
    assert not target.exists()
    entries_before = len(store.history("demo").entries)
    with pytest.raises(PathError) as exc:
        await store.apply(
            WriteFile(project="demo", path="files/ghost.md", text="x", base_sha="anything"),
            USER,
        )
    assert exc.value.code == "write_conflict"
    assert not target.exists()
    assert len(store.history("demo").entries) == entries_before


async def test_writing_canvas_json_directly_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="canvas.json", text="{}"), USER)
    assert exc.value.code == "store_owned"


async def test_writing_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="../evil.md", text="x"), USER)


async def test_deleting_a_file_removes_it(store):
    await store.apply(WriteFile(project="demo", path="files/tmp.md", text="x"), USER)
    await store.apply(DeleteFile(project="demo", path="files/tmp.md"), USER)
    assert not (store.project_root("demo") / "files" / "tmp.md").exists()


async def test_moving_a_node_updates_only_its_position(store):
    agent = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    await store.apply(
        MoveNode(project="demo", node=agent.id, position=Position(x=42, y=99)), USER
    )
    moved = read_canvas(store.project_root("demo")).node(agent.id)
    assert (moved.position.x, moved.position.y) == (42, 99)
    assert moved.path == agent.path


async def test_connecting_a_legal_edge_records_it(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    source = next(n for n in canvas.nodes if n.type == "input")
    target = next(n for n in canvas.nodes if n.type == "agent")
    await store.apply(
        Connect(project="demo", source=source.id, target=target.id, type="data_in"), USER
    )
    edges = read_canvas(store.project_root("demo")).edges
    assert (edges[0].source, edges[0].target, edges[0].type) == (source.id, target.id, "data_in")


async def test_connecting_an_illegal_edge_is_refused(store):
    canvas = read_canvas(store.project_root("demo"))
    agent = next(n for n in canvas.nodes if n.type == "agent")
    with pytest.raises(PathError) as exc:
        await store.apply(
            Connect(project="demo", source=agent.id, target=agent.id, type="chain"), USER
        )
    assert exc.value.code == "invalid_edge"


async def with_template_and_reviewer(store) -> tuple[str, str]:
    """extractor declares r.md; reviewer is a second agent to chain into."""
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "r.md"}]), USER
    )
    extractor = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    reviewer = await store.apply(
        CreateAgent(project="demo", name="reviewer", position=Position(x=400, y=0)), USER
    )
    return output_id(extractor.id, "r.md"), reviewer.node_id


async def test_a_chain_edge_stores_the_derived_output_id_as_its_source(store):
    source, target = await with_template_and_reviewer(store)
    await store.apply(Connect(project="demo", source=source, target=target, type="chain"), USER)
    edge = read_canvas(store.project_root("demo")).edges[0]
    assert (edge.source, edge.target, edge.type) == (source, target, "chain")


async def test_a_chain_from_a_name_not_in_the_template_is_refused_by_name(store):
    source, target = await with_template_and_reviewer(store)
    ghost = source.replace("r.md", "ghost.md")
    with pytest.raises(PathError) as exc:
        await store.apply(Connect(project="demo", source=ghost, target=target, type="chain"), USER)
    assert exc.value.code == "not_found"
    assert "'ghost.md'" in exc.value.message and "output template" in exc.value.message
    assert read_canvas(store.project_root("demo")).edges == []


async def test_an_output_cannot_be_the_target_of_data_in(store):
    source, _ = await with_template_and_reviewer(store)
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    input_id = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input").id
    with pytest.raises(PathError) as exc:
        await store.apply(Connect(project="demo", source=input_id, target=source, type="data_in"), USER)
    assert exc.value.code == "invalid_edge"


async def test_disconnecting_removes_the_edge(store):
    source, target = await with_template_and_reviewer(store)
    await store.apply(Connect(project="demo", source=source, target=target, type="chain"), USER)
    edge_id = read_canvas(store.project_root("demo")).edges[0].id
    await store.apply(Disconnect(project="demo", edge=edge_id), USER)
    assert read_canvas(store.project_root("demo")).edges == []


@pytest.mark.parametrize(
    "command",
    [
        lambda node: MoveNode(project="demo", node=node, position=Position(x=1, y=1)),
        lambda node: RemoveNode(project="demo", node=node),
        lambda node: RepointNode(project="demo", node=node, path="files/x.md"),
    ],
    ids=["move", "remove", "repoint"],
)
async def test_a_derived_output_is_refused_by_the_node_commands(store, command):
    """D2: an Output is an entry of the template; the canvas commands say
    so rather than answering "no such node"."""
    source, _ = await with_template_and_reviewer(store)
    before = read_canvas(store.project_root("demo"))
    with pytest.raises(PathError) as exc:
        await store.apply(command(source), USER)
    assert exc.value.code == "invalid_name"
    assert "agent" in exc.value.message
    assert read_canvas(store.project_root("demo")) == before


async def test_moving_a_stage_row_is_refused_with_a_named_reason(store):
    """D1: a node without a position is a row inside its agent node."""
    result = await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(
            MoveNode(project="demo", node=result.node_id, position=Position(x=1, y=1)), USER
        )
    assert exc.value.code == "invalid_name"
    assert "no position of its own" in exc.value.message
    assert read_canvas(store.project_root("demo")).node(result.node_id).position is None


async def test_removing_a_node_leaves_the_file_on_disk_by_default(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RemoveNode(project="demo", node=node.id), USER)
    assert (store.project_root("demo") / "files" / "a.txt").exists()
    assert store.get_project("demo").not_on_canvas == ["files/a.txt"]


async def test_removing_a_node_can_delete_its_backing_file_too(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RemoveNode(project="demo", node=node.id, delete_backing=True), USER)
    assert not (store.project_root("demo") / "files" / "a.txt").exists()


async def test_removing_a_node_also_removes_its_edges(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    source = next(n for n in canvas.nodes if n.type == "input")
    target = next(n for n in canvas.nodes if n.type == "agent")
    await store.apply(
        Connect(project="demo", source=source.id, target=target.id, type="data_in"), USER
    )
    await store.apply(RemoveNode(project="demo", node=source.id), USER)
    assert read_canvas(store.project_root("demo")).edges == []


async def test_repointing_a_node_updates_its_backing_path(store):
    await store.apply(WriteFile(project="demo", path="files/real.md", text="x"), USER)
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RepointNode(project="demo", node=node.id, path="files/real.md"), USER)
    assert read_canvas(store.project_root("demo")).node(node.id).path == "files/real.md"


async def test_repointing_onto_a_path_that_does_not_exist_is_allowed(store):
    """Deliberate: repoint is the reconcile action for a node whose file
    vanished (SPEC §12). Requiring the new target to exist would add a failure
    mode to a recovery path, and the read model reports `missing` honestly."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    await store.apply(RepointNode(project="demo", node=node.id, path="files/not-yet.md"), USER)
    view = next(n for n in store.get_project("demo").canvas.nodes if n.id == node.id)
    assert view.path == "files/not-yet.md"
    assert view.status == "missing"


async def test_repointing_onto_a_store_owned_file_is_refused(store):
    """Without this, a node could alias canvas.json and read_file would serve
    the store's own registry back as ordinary node content."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node.id, path="canvas.json"), USER)
    assert exc.value.code == "store_owned"


async def test_repointing_an_input_onto_an_agent_folder_is_refused(store):
    """The destructive case: repoint a stray Input node onto the agent's folder,
    then remove that Input node with delete_backing — _drop_subtree's prefix
    matching would take the entire agent with it. An Input stands on a file
    under files/."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(
            RepointNode(project="demo", node=node.id, path="agents/extractor"), USER
        )
    assert exc.value.code == "invalid_name"
    assert (store.project_root("demo") / "agents" / "extractor" / "soul.md").is_file()


@pytest.mark.parametrize("path,code", [("agents", "invalid_name"), ("AGENTS", "not_found")])
async def test_a_node_cannot_stand_on_the_folder_of_all_the_agents(store, path, code):
    """RemoveNode(delete_backing=True) on it would delete every agent, and
    no agent's live-run guard covers it."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node.id, path=path), USER)
    assert exc.value.code == code
    assert read_canvas(store.project_root("demo")).node(node.id).path == "files/a.txt"


async def test_an_import_name_with_a_separator_is_a_dropped_folder(store):
    """Phase 9 (R9): `a/b.txt` is a file in a dropped folder, kept as
    files/a/b.txt. A traversal or a Windows separator is still refused."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a/b.txt", content=b"x")], place=ORIGIN),
        USER,
    )
    assert (store.project_root("demo") / "files" / "a" / "b.txt").read_bytes() == b"x"
    for bad in ("a/../b.txt", "a\b.txt"):
        with pytest.raises(PathError) as exc:
            await store.apply(
                ImportFiles(project="demo", files=[ImportedFile(path=bad, content=b"x")], place=ORIGIN),
                USER,
            )
        assert exc.value.code == "invalid_name"


async def test_repointing_a_node_back_onto_its_own_path_is_allowed_when_it_owns_children(store):
    """Regression: the collision guard treated a node's OWN child as a colliding
    stranger, so a stage owning an attached script could never be re-pointed back
    to its original path — breaking SPEC §12 reconcile for exactly the nodes most
    likely to need it. Found by the Phase 1 exit test."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    stage_path = "agents/extractor/workflow/10-extract"
    await store.apply(
        CreateScript(
            project="demo", owner=f"{stage_path}/scripts", name="parse", position=ORIGIN
        ),
        USER,
    )
    stage = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "stage")
    await store.apply(RepointNode(project="demo", node=stage.id, path=stage_path), USER)
    assert read_canvas(store.project_root("demo")).node(stage.id).path == stage_path


async def test_repointing_a_node_outside_the_project_is_refused(store):
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    with pytest.raises(PathError):
        await store.apply(RepointNode(project="demo", node=node.id, path="../evil"), USER)


async def test_connect_returns_the_edge_id_in_its_own_field(store):
    """BUG-013: an edge id is not a node id."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    canvas = read_canvas(store.project_root("demo"))
    input_id = next(n for n in canvas.nodes if n.type == "input").id
    agent_id = next(n for n in canvas.nodes if n.type == "agent").id
    result = await store.apply(Connect(project="demo", source=input_id, target=agent_id, type="data_in"), USER)
    assert result.edge_id is not None and result.edge_id.startswith("e_")
    assert result.node_id is None
    assert read_canvas(store.project_root("demo")).edges[0].id == result.edge_id


async def test_writing_an_agent_json_changes_the_canvas_and_a_soul_edit_does_not(store):
    """agent.json holds the output template, so its content is what the
    agent's Outputs are; soul.md's content changes no node."""
    template = await store.apply(
        WriteFile(project="demo", path="agents/extractor/agent.json", text='{"outputs": [{"name": "a.md"}]}'),
        USER,
    )
    soul = await store.apply(WriteFile(project="demo", path="agents/extractor/soul.md", text="# x"), USER)
    assert (template.canvas_changed, soul.canvas_changed) == (True, False)
    assert [n.label for n in store.get_project("demo").canvas.nodes if n.type == "output"] == ["a.md"]


async def test_the_project_id_is_the_exact_name_of_its_folder(store):
    """BUG-053. NTFS finds the folder in any case and by its 8.3 name, but
    the guards and the project lock compare the id as text."""
    for command in (
        DeleteProject(project="DEMO"),
        RenameProject(project="DEMO", name="other"),
        CreateStage(project="DEMO", agent="extractor", name="late"),
    ):
        with pytest.raises(PathError) as exc:
            await store.apply(command, USER)
        assert exc.value.code == "project_not_found"
        assert "'demo'" in exc.value.message
    assert store.project_ids() == ["demo"]
    assert not (store.project_root("demo") / "agents/extractor/workflow/10-late").exists()


async def test_a_project_id_that_no_folder_has_names_no_folder(store):
    with pytest.raises(PathError) as exc:
        store.project_root("nothing")
    assert exc.value.code == "project_not_found"
    assert exc.value.message == "No project named 'nothing'"


async def test_a_short_name_of_a_project_is_refused(store):
    await store.apply(CreateProject(name="a project with a long name"), USER)
    short = short_name(store.projects_root / "a-project-with-a-long-name")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    with pytest.raises(PathError) as exc:
        store.project_root(short)
    assert exc.value.code == "project_not_found"
    with pytest.raises(PathError):
        await store.apply(DeleteProject(project=short), USER)
    assert (store.projects_root / "a-project-with-a-long-name").is_dir()


async def test_a_file_in_the_projects_root_is_not_a_project(store):
    (store.projects_root / "note.txt").write_text("x", encoding="utf-8")
    with pytest.raises(PathError) as exc:
        store.project_root("note.txt")
    assert exc.value.code == "project_not_found"


async def test_renaming_a_stage_needs_the_exact_name_of_its_folder(store):
    """BUG-053. `10-EXTRACT` found the folder and moved it; the node stayed."""
    made = await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(
            RenameStage(project="demo", agent="extractor", folder="10-EXTRACT", name="renamed"), USER
        )
    assert exc.value.code == "not_found"
    root = store.project_root("demo")
    assert [p.name for p in (root / "agents/extractor/workflow").iterdir()] == ["10-extract"]
    assert read_canvas(root).node(made.node_id).path == "agents/extractor/workflow/10-extract"


async def test_renaming_a_stage_by_its_short_name_is_refused(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="a long stage name"), USER)
    root = store.project_root("demo")
    short = short_name(root / "agents/extractor/workflow/10-a-long-stage-name")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    with pytest.raises(PathError) as exc:
        await store.apply(RenameStage(project="demo", agent="extractor", folder=short, name="x"), USER)
    assert exc.value.code == "not_found"
    assert (root / "agents/extractor/workflow/10-a-long-stage-name").is_dir()


async def test_a_stage_script_needs_the_exact_name_of_the_stage_folder(store):
    """BUG-053: the node's path would differ from the folder on disk."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(
            CreateScript(
                project="demo",
                owner="agents/extractor/workflow/10-EXTRACT/scripts",
                name="parse",
                position=ORIGIN,
            ),
            USER,
        )
    assert exc.value.code == "not_found"
    root = store.project_root("demo")
    assert not (root / "agents/extractor/workflow/10-extract/scripts/parse.py").exists()
    assert [n for n in read_canvas(root).nodes if n.type == "script"] == []


async def hand_edited_stage_node(store, path: str) -> str:
    """A second stage node, as a hand edit of canvas.json can make it; gives
    its id. The first one stands on the real folder `10-extract`."""
    root = store.project_root("demo")
    canvas = read_canvas(root)
    agent = next(n for n in canvas.nodes if n.type == "agent")
    node = Node(id="n_hand", type="stage", path=path, parent=agent.id)
    canvas.nodes.append(node)
    write_canvas(root, canvas)
    return node.id


@pytest.mark.parametrize(
    "path",
    ["agents/extractor/workflow/10-EXTRACT", "agents/extractor/WORKFLOW/10-extract"],
)
async def test_delete_backing_refuses_another_spelling_of_the_stage(store, path):
    """BUG-053. NTFS finds the folder, the rmtree takes it, and the node of
    `10-extract` stays."""
    made = await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    node = await hand_edited_stage_node(store, path)
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert exc.value.code == "not_found"
    root = store.project_root("demo")
    assert (root / "agents/extractor/workflow/10-extract/rules.md").is_file()
    assert read_canvas(root).node(made.node_id) is not None


async def test_delete_backing_refuses_the_short_name_of_a_stage(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="a long stage name"), USER)
    root = store.project_root("demo")
    short = short_name(root / "agents/extractor/workflow/10-a-long-stage-name")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    node = await hand_edited_stage_node(store, f"agents/extractor/workflow/{short}")
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert exc.value.code == "not_found"
    assert (root / "agents/extractor/workflow/10-a-long-stage-name").is_dir()


async def test_delete_backing_of_a_path_that_does_not_exist_still_passes(store):
    """A node may point at a missing path; removing it is the way out."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    node = await hand_edited_stage_node(store, "agents/extractor/workflow/20-gone")
    result = await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert result.changed_paths == []
    assert read_canvas(store.project_root("demo")).node(node) is None


async def test_delete_backing_of_a_file_in_the_workflow_folder_needs_no_stage(store):
    """A file directly in workflow/ is no stage folder, and passes."""
    await store.apply(WriteFile(project="demo", path="agents/extractor/workflow/notes.md", text="x"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.nodes.append(Node(id="n_note", type="input", path="agents/extractor/workflow/notes.md", position=ORIGIN))
    write_canvas(root, canvas)
    await store.apply(RemoveNode(project="demo", node="n_note", delete_backing=True), USER)
    assert not (root / "agents/extractor/workflow/notes.md").exists()


def node_of(store, node_type: str) -> Node:
    return next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == node_type)


@pytest.mark.parametrize(
    "path",
    ["files/a.txt", "agents/extractor/soul.md", "agents/extractor/workflow/10-extract"],
)
async def test_an_agent_node_can_point_only_at_an_agent_folder(store, path):
    """BUG-053: an agent node off its folder has no stages, no Outputs and no
    runs, and its stage nodes stay behind."""
    await store.apply(WriteFile(project="demo", path="files/a.txt", text="x"), USER)
    agent = node_of(store, "agent")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=agent.id, path=path), USER)
    assert exc.value.code == "invalid_name"
    assert node_of(store, "agent").path == "agents/extractor"


@pytest.mark.parametrize(
    "path",
    [
        "files/a.txt",
        "agents/extractor",
        "agents/extractor/workspace",
        "agents/extractor/workflow/notes",
        "agents/extractor/workflow/10-extract/scripts",
        "agents/other/workflow/10-extract",
    ],
)
async def test_a_stage_node_can_point_only_at_a_stage_folder_of_its_agent(store, path):
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    stage = node_of(store, "stage")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=stage.id, path=path), USER)
    assert exc.value.code == "invalid_name"
    assert node_of(store, "stage").path == stage.path


async def test_a_stage_node_with_no_agent_node_cannot_be_repointed(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    stage = next(n for n in canvas.nodes if n.type == "stage")
    stage.parent = None
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=stage.id, path=stage.path), USER)
    assert exc.value.code == "invalid_name"


async def test_a_stage_node_cannot_take_another_spelling_of_a_folder(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    stage = node_of(store, "stage")
    with pytest.raises(PathError) as exc:
        await store.apply(
            RepointNode(project="demo", node=stage.id, path="agents/extractor/workflow/10-EXTRACT"), USER
        )
    assert exc.value.code == "not_found"


async def test_a_stage_node_can_point_at_a_stage_folder_that_does_not_exist(store):
    """Repoint is the reconcile action (SPEC §12)."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    stage = node_of(store, "stage")
    path = "agents/extractor/workflow/20-later"
    await store.apply(RepointNode(project="demo", node=stage.id, path=path), USER)
    view = next(n for n in store.get_project("demo").canvas.nodes if n.id == stage.id)
    assert (view.path, view.status) == (path, "missing")


async def test_an_agent_node_can_point_at_an_agent_folder_that_does_not_exist(store):
    agent = node_of(store, "agent")
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/not-yet"), USER)
    view = next(n for n in store.get_project("demo").canvas.nodes if n.id == agent.id)
    assert (view.path, view.status) == ("agents/not-yet", "missing")


async def test_a_trailing_slash_is_no_part_of_a_repointed_path(store):
    agent = node_of(store, "agent")
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/fresh/"), USER)
    assert node_of(store, "agent").path == "agents/fresh"


async def test_an_agent_node_takes_its_stage_nodes_and_its_scripts_with_it(store):
    """A folder renamed outside the app: one repoint repairs the whole agent,
    and one undo puts it back."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    root = store.project_root("demo")
    (root / "agents/extractor").rename(root / "agents/renamed")
    agent, stage, script = (node_of(store, kind).id for kind in ("agent", "stage", "script"))
    await store.apply(RepointNode(project="demo", node=agent, path="agents/renamed"), USER)
    canvas = read_canvas(root)
    assert canvas.node(agent).path == "agents/renamed"
    assert canvas.node(stage).path == "agents/renamed/workflow/10-extract"
    assert canvas.node(script).path == "agents/renamed/workspace/tool.py"
    assert all(n.status == "ok" for n in store.get_project("demo").canvas.nodes)
    await store.undo("demo", USER)
    canvas = read_canvas(root)
    assert canvas.node(agent).path == "agents/extractor"
    assert canvas.node(stage).path == "agents/extractor/workflow/10-extract"
    assert canvas.node(script).path == "agents/extractor/workspace/tool.py"


async def test_an_agent_node_off_its_folder_can_go_back_to_it(store):
    """BUG-053: the agent's own stage nodes under the path stopped the repoint,
    so the Assistant could not repair it alone. Nothing under the old path of
    an agent off its folder moves with it: the old path is no agent's."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN), USER
    )
    root = store.project_root("demo")
    canvas = read_canvas(root)
    agent = next(n for n in canvas.nodes if n.type == "agent")
    agent.path = "files"
    write_canvas(root, canvas)
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/extractor"), USER)
    assert node_of(store, "agent").path == "agents/extractor"
    assert node_of(store, "stage").path == "agents/extractor/workflow/10-extract"
    assert node_of(store, "input").path == "files/a.txt"


async def test_stage_nodes_follow_their_agent_from_anywhere(store):
    """A child by `parent` belongs under its agent, also when it was left
    behind before."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    agent = next(n for n in canvas.nodes if n.type == "agent")
    agent.path = "agents/gone"
    write_canvas(root, canvas)
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/fresh"), USER)
    assert node_of(store, "stage").path == "agents/fresh/workflow/10-extract"


async def test_an_agent_node_cannot_take_the_folder_of_another_agent_node(store):
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    agent = node_of(store, "agent")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=agent.id, path="agents/other"), USER)
    assert exc.value.code == "name_conflict"


async def test_a_node_under_the_target_passes_when_no_agent_node_stands_on_it(store):
    """Scripts and stage rows of a folder with no agent node are that
    folder's: they do not stop an agent node that goes there."""
    second = await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    await store.apply(CreateStage(project="demo", agent="other", name="extract"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.nodes = [n for n in canvas.nodes if n.id != second.node_id]
    write_canvas(root, canvas)
    agent = node_of(store, "agent")
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/other"), USER)
    assert node_of(store, "agent").path == "agents/other"
    assert node_of(store, "stage").path == "agents/other/workflow/10-extract"


async def test_an_agent_node_on_the_target_stops_a_repoint_with_nodes_under_it(store):
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    await store.apply(CreateStage(project="demo", agent="other", name="extract"), USER)
    agent = next(n for n in read_canvas(store.project_root("demo")).nodes if n.path == "agents/extractor")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=agent.id, path="agents/other"), USER)
    assert exc.value.code == "name_conflict"


async def test_an_agent_repoint_cannot_put_two_nodes_on_one_path(store):
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    for agent in ("extractor", "other"):
        await store.apply(
            CreateScript(project="demo", owner=f"agents/{agent}/workspace", name="x", position=ORIGIN), USER
        )
    root = store.project_root("demo")
    canvas = read_canvas(root)
    other = next(n for n in canvas.nodes if n.type == "agent" and n.path == "agents/other")
    canvas.nodes = [n for n in canvas.nodes if n.id != other.id]
    write_canvas(root, canvas)
    agent = node_of(store, "agent")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=agent.id, path="agents/other"), USER)
    assert exc.value.code == "name_conflict"
    assert "agents/other/workspace/x.py" in exc.value.message
    assert node_of(store, "agent").path == "agents/extractor"


async def test_deleting_a_folder_drops_a_node_in_another_case(store):
    """NTFS finds the node's path in the deleted folder, so the node stays
    only as a row with nothing behind it."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    stage = next(n for n in canvas.nodes if n.type == "stage")
    stage.path = "agents/extractor/workflow/10-EXTRACT"
    write_canvas(root, canvas)
    await store.apply(DeleteStage(project="demo", agent="extractor", folder="10-extract"), USER)
    assert all(n.type != "stage" for n in read_canvas(root).nodes)


async def test_an_input_node_does_not_delete_a_folder_on_its_path(store):
    """A repoint to a missing path, and then a folder at that path. The
    delete of the node would take the folder and the nodes in it."""
    node = await input_on(store)
    await store.apply(RepointNode(project="demo", node=node, path="files/new"), USER)
    await store.apply(WriteFile(project="demo", path="files/new/b.md", text="B"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert exc.value.code == "invalid_name"
    root = store.project_root("demo")
    assert confined.is_file(root, "files/new/b.md")
    assert read_canvas(root).node(node) is not None


async def test_a_script_node_does_not_delete_a_folder_on_its_path(store):
    script = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    path = "agents/extractor/workspace/tool.py"
    await store.apply(DeleteFile(project="demo", path=path), USER)
    await store.apply(WriteFile(project="demo", path=f"{path}/b.md", text="B"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=script.node_id, delete_backing=True), USER)
    assert exc.value.code == "invalid_name"
    assert confined.is_file(store.project_root("demo"), f"{path}/b.md")


async def input_on(store, name: str = "a.txt") -> str:
    """An Input node on a new file under files/; gives its id."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path=name, content=b"A")], place=ORIGIN), USER
    )
    return next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.path == f"files/{name}")


@pytest.mark.parametrize(
    "path",
    [
        "Agents/extractor",
        "AGENTS/extractor/soul.md",
        "Files",
        "FILES/a.txt",
        "files/A.TXT",
        "agents/extractor/Workflow",
        "agents/EXTRACTOR/workspace",
    ],
)
async def test_a_repoint_refuses_another_spelling_at_every_level(store, path):
    """A review proved it: `Agents/extractor`, then delete_backing, took the
    folder of the agent past its guard."""
    node = await input_on(store)
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node, path=path), USER)
    assert exc.value.code == "not_found"
    assert read_canvas(store.project_root("demo")).node(node).path == "files/a.txt"


async def test_a_repoint_refuses_a_short_name_at_every_level(store):
    node = await input_on(store)
    root = store.project_root("demo")
    short = short_name(root / "agents/extractor/workspace")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node, path=f"agents/extractor/{short}"), USER)
    assert exc.value.code == "not_found"


async def test_a_name_that_nothing_has_passes_below_a_real_folder(store):
    node = await input_on(store)
    await store.apply(RepointNode(project="demo", node=node, path="files/later/new.md"), USER)
    assert read_canvas(store.project_root("demo")).node(node).path == "files/later/new.md"


@pytest.mark.parametrize(
    "path",
    [
        ".",
        "files",
        "files/folder",
        "agents/extractor",
        "agents/extractor/soul.md",
        "agents/extractor/workspace",
        "agents/extractor/workspace/tool.py",
    ],
)
async def test_an_input_node_stands_on_a_file_under_files_only(store, path):
    """The rule of PlaceFile and MoveFile. A folder here would let a delete
    of the node take the folder."""
    node = await input_on(store)
    (store.project_root("demo") / "files/folder").mkdir()
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node, path=path), USER)
    assert exc.value.code == "invalid_name"
    assert read_canvas(store.project_root("demo")).node(node).path == "files/a.txt"


@pytest.mark.parametrize(
    "path",
    [
        ".",
        "files/tool.py",
        "agents/extractor",
        "agents/extractor/workspace",
        "agents/extractor/workspace/notes.md",
        "agents/extractor/soul.md",
    ],
)
async def test_a_script_node_stands_on_a_script_path_only(store, path):
    made = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=made.node_id, path=path), USER)
    assert exc.value.code == "invalid_name"


async def test_a_script_node_can_go_to_another_script_path(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    made = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    path = "agents/extractor/workflow/10-extract/scripts/later.py"
    await store.apply(RepointNode(project="demo", node=made.node_id, path=path), USER)
    assert read_canvas(store.project_root("demo")).node(made.node_id).path == path


async def test_a_path_in_another_case_is_the_same_path_for_two_nodes(store):
    """A repoint to a missing path: nothing on disk refuses the spelling, so
    the collision check must."""
    first = await input_on(store, "a.txt")
    second = await input_on(store, "b.txt")
    await store.apply(RepointNode(project="demo", node=first, path="files/not-yet.md"), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=second, path="files/NOT-YET.MD"), USER)
    assert exc.value.code == "name_conflict"


async def test_a_path_in_another_case_is_an_ancestor_too(store):
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    root = store.project_root("demo")
    other = next(n for n in read_canvas(root).nodes if n.path == "agents/other")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=other.id, path="agents/extractor"), USER)
    assert exc.value.code == "name_conflict"


async def test_placing_a_file_refuses_another_spelling(store):
    """A review proved it: `files/NOTES.MD` gave a second node on the file,
    and the delete of that node left the first one behind."""
    await input_on(store)
    root = store.project_root("demo")
    (root / "agents/extractor/workspace/x.py").write_text("x", encoding="utf-8")
    for path in ("files/A.TXT", "Files/a.txt", "agents/extractor/WORKSPACE/x.py", "Agents/extractor/workspace/x.py"):
        with pytest.raises(PathError) as exc:
            await store.apply(PlaceFile(project="demo", path=path, position=ORIGIN), USER)
        assert exc.value.code == "not_found", path
    assert [n.path for n in read_canvas(root).nodes if n.type == "input"] == ["files/a.txt"]


async def test_a_node_in_another_case_counts_when_a_file_is_placed(store):
    node = await input_on(store)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = "files/A.TXT"
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceFile(project="demo", path="files/a.txt", position=ORIGIN), USER)
    assert exc.value.code == "name_conflict"


@pytest.mark.parametrize(
    "path,to,code",
    [
        (
            "agents/extractor/workflow/10-EXTRACT/scripts/a.py",
            "agents/extractor/workflow/10-extract/scripts/b.py",
            "not_found",
        ),
        (
            "agents/extractor/workflow/10-extract/scripts/a.py",
            "agents/extractor/workflow/10-EXTRACT/scripts/b.py",
            "not_found",
        ),
        (
            "agents/extractor/WORKFLOW/10-extract/scripts/a.py",
            "agents/extractor/workflow/10-extract/scripts/b.py",
            "invalid_name",
        ),
        ("files/A.TXT", "files/b.txt", "not_found"),
        ("files/a.txt", "FILES/b.txt", "invalid_name"),
    ],
)
async def test_a_move_refuses_another_spelling_at_both_ends(store, path, to, code):
    """The file would move, and the node on its real path would stay."""
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await input_on(store)
    root = store.project_root("demo")
    (root / "agents/extractor/workflow/10-extract/scripts").mkdir(exist_ok=True)
    (root / "agents/extractor/workflow/10-extract/scripts/a.py").write_text("x", encoding="utf-8")
    with pytest.raises(PathError) as exc:
        await store.apply(MoveFile(project="demo", path=path, to=to), USER)
    assert exc.value.code == code
    assert (root / "agents/extractor/workflow/10-extract/scripts/a.py").is_file()
    assert (root / "files/a.txt").is_file()


@pytest.mark.parametrize("path", ["Files", "Agents/extractor", "agents/extractor/Workspace"])
async def test_delete_backing_refuses_another_spelling_of_any_folder(store, path):
    node = await input_on(store)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = path
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert exc.value.code == "not_found"
    assert (root / "files/a.txt").is_file()
    assert (root / "agents/extractor/soul.md").is_file()


@pytest.mark.parametrize("path", [".", "agents"])
async def test_delete_backing_refuses_the_project_and_the_folder_of_all_the_agents(store, path):
    """A hand edit of canvas.json. No guard of one agent covers these."""
    node = await input_on(store)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(node).path = path
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(RemoveNode(project="demo", node=node, delete_backing=True), USER)
    assert exc.value.code == "invalid_name"
    assert (root / "canvas.json").is_file()
    assert (root / "agents/extractor/soul.md").is_file()


def viewed(store, node_id: str):
    return next(n for n in store.get_project("demo").canvas.nodes if n.id == node_id)


async def stages(store, *names: str) -> list[str]:
    """Stages of `extractor`; gives their node ids."""
    made = [
        await store.apply(CreateStage(project="demo", agent="extractor", name=name), USER) for name in names
    ]
    return [result.node_id for result in made]


async def test_the_agent_node_lists_the_stage_folders_with_no_node_in_order(store):
    """BUG-052: a workflow folder with no node still runs."""
    ids = await stages(store, "one", "two", "three")
    await store.apply(RemoveNode(project="demo", node=ids[2]), USER)
    await store.apply(RemoveNode(project="demo", node=ids[1]), USER)
    agent = node_of(store, "agent")
    view = viewed(store, agent.id)
    assert view.stages_not_on_canvas == ["20-two", "30-three"]
    assert view.stages_error is None


async def test_the_lists_are_filled_for_agent_nodes_only(store):
    ids = await stages(store, "one")
    await store.apply(WriteFile(project="demo", path="agents/extractor/agent.json", text='{"outputs": [{"name": "a.md"}]}'), USER)
    await store.apply(RemoveNode(project="demo", node=ids[0]), USER)
    for view in store.get_project("demo").canvas.nodes:
        if view.type != "agent":
            assert view.stages_not_on_canvas == [] and view.stages_error is None


async def test_every_stage_with_a_node_gives_an_empty_list(store):
    await stages(store, "one", "two")
    view = viewed(store, node_of(store, "agent").id)
    assert view.stages_not_on_canvas == []
    assert view.stages_error is None


async def test_the_folder_list_compares_the_exact_text(store):
    ids = await stages(store, "one")
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(ids[0]).path = "agents/extractor/workflow/10-ONE"
    write_canvas(root, canvas)
    view = viewed(store, node_of(store, "agent").id)
    assert view.stages_not_on_canvas == ["10-one"]
    assert viewed(store, ids[0]).status == "missing"


async def test_a_folder_with_no_stage_number_is_the_error_of_the_view(store):
    await stages(store, "one")
    (store.project_root("demo") / "agents/extractor/workflow/notes").mkdir()
    view = viewed(store, node_of(store, "agent").id)
    assert "No run can start" in view.stages_error and "'notes'" in view.stages_error
    assert view.stages_not_on_canvas == []


@pytest.mark.parametrize(
    "path,error",
    [
        ("files", None),
        ("files/a.txt", None),
        ("agents", None),
        ("agents/extractor/soul.md", None),
        ("agents/gone", "No agent named 'gone'"),
    ],
)
async def test_an_agent_node_off_its_folder_does_not_break_the_view(store, path, error):
    root = store.project_root("demo")
    canvas = read_canvas(root)
    agent = next(n for n in canvas.nodes if n.type == "agent")
    agent.path = path
    write_canvas(root, canvas)
    view = viewed(store, agent.id)
    assert view.stages_not_on_canvas == []
    assert view.stages_error == error


async def test_an_agent_with_no_workflow_folder_says_so(store):
    confined.rmtree(store.project_root("demo"), "agents/extractor/workflow")
    view = viewed(store, node_of(store, "agent").id)
    assert view.stages_not_on_canvas == []
    assert "no workflow" in view.stages_error


async def test_a_workflow_that_is_a_junction_is_an_error_not_a_crash(store, tmp_path):
    root = store.project_root("demo")
    confined.rmtree(root, "agents/extractor/workflow")
    (tmp_path / "elsewhere").mkdir()
    make_junction(root / "agents/extractor/workflow", tmp_path / "elsewhere")
    view = viewed(store, node_of(store, "agent").id)
    assert view.stages_not_on_canvas == []
    assert view.stages_error is not None


async def test_an_agent_folder_with_no_node_is_listed(store):
    root = store.project_root("demo")
    await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    assert store.get_project("demo").agents_not_on_canvas == []
    agent = next(n for n in read_canvas(root).nodes if n.path == "agents/other")
    await store.apply(RemoveNode(project="demo", node=agent.id), USER)
    (root / "agents/copied").mkdir()
    assert store.get_project("demo").agents_not_on_canvas == ["copied", "other"]


async def test_an_agent_list_compares_the_exact_text_and_a_link_is_no_agent(store, tmp_path):
    root = store.project_root("demo")
    (root / "agents/extractor").rename(root / "agents/Extractor")
    (tmp_path / "elsewhere").mkdir()
    make_junction(root / "agents/linked", tmp_path / "elsewhere")
    assert store.get_project("demo").agents_not_on_canvas == ["Extractor"]


async def test_a_project_with_no_agents_folder_lists_nothing(store):
    root = store.project_root("demo")
    await store.apply(RemoveNode(project="demo", node=node_of(store, "agent").id), USER)
    confined.rmtree(root, "agents")
    assert store.get_project("demo").agents_not_on_canvas == []


async def test_a_case_rename_of_an_agent_folder_shows_missing(store):
    """BUG-052: an agent folder renamed in case only, outside the app, kept
    the status ok while the structural routes refused it."""
    ids = await stages(store, "one")
    await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workspace", name="tool", position=ORIGIN), USER
    )
    root = store.project_root("demo")
    (root / "agents/extractor").rename(root / "agents/Extractor")
    view = viewed(store, node_of(store, "agent").id)
    assert view.status == "missing"
    assert "'Extractor'" in view.stages_error
    assert view.stages_not_on_canvas == []
    assert viewed(store, ids[0]).status == "missing"
    assert viewed(store, node_of(store, "script").id).status == "missing"


async def test_a_repoint_repairs_a_case_rename_of_an_agent_folder(store):
    """The way out of the missing state, with the stage nodes in one step."""
    ids = await stages(store, "one")
    root = store.project_root("demo")
    (root / "agents/extractor").rename(root / "agents/Extractor")
    agent = node_of(store, "agent")
    await store.apply(RepointNode(project="demo", node=agent.id, path="agents/Extractor"), USER)
    assert viewed(store, agent.id).status == "ok"
    assert viewed(store, ids[0]).status == "ok"
    assert viewed(store, ids[0]).path == "agents/Extractor/workflow/10-one"
    assert store.get_project("demo").agents_not_on_canvas == []


async def test_a_case_rename_of_a_stage_folder_shows_missing(store):
    ids = await stages(store, "one")
    await store.apply(
        CreateScript(
            project="demo", owner="agents/extractor/workflow/10-one/scripts", name="tool", position=ORIGIN
        ),
        USER,
    )
    root = store.project_root("demo")
    (root / "agents/extractor/workflow/10-one").rename(root / "agents/extractor/workflow/10-ONE")
    assert viewed(store, ids[0]).status == "missing"
    assert viewed(store, node_of(store, "script").id).status == "missing"
    view = viewed(store, node_of(store, "agent").id)
    assert view.status == "ok"
    assert view.stages_not_on_canvas == ["10-ONE"]


async def test_a_short_name_of_an_agent_shows_missing(store):
    await store.apply(CreateAgent(project="demo", name="a long agent name", position=ORIGIN), USER)
    root = store.project_root("demo")
    short = short_name(root / "agents/a-long-agent-name")
    if short is None:
        pytest.skip("this volume makes no 8.3 names")
    canvas = read_canvas(root)
    canvas.nodes.append(Node(id="n_hand", type="script", path=f"agents/{short}/soul.md", position=ORIGIN))
    write_canvas(root, canvas)
    assert viewed(store, "n_hand").status == "missing"


async def test_a_path_under_files_keeps_its_status(store):
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN), USER
    )
    root = store.project_root("demo")
    canvas = read_canvas(root)
    node = next(n for n in canvas.nodes if n.type == "input")
    node.path = "files/A.TXT"
    write_canvas(root, canvas)
    assert viewed(store, node.id).status == "ok"


async def test_a_link_on_the_way_stays_missing(store, tmp_path):
    ids = await stages(store, "one")
    root = store.project_root("demo")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/rules.md").write_text("x", encoding="utf-8")
    make_junction(root / "agents/extractor/workflow/20-linked", tmp_path / "elsewhere")
    make_junction(root / "agents/linked", tmp_path / "elsewhere")
    canvas = read_canvas(root)
    canvas.node(ids[0]).path = "agents/extractor/workflow/20-linked"
    canvas.nodes.append(Node(id="n_link", type="agent", path="agents/linked", position=ORIGIN))
    canvas.nodes.append(Node(id="n_file", type="input", path="agents/linked/rules.md", position=ORIGIN))
    write_canvas(root, canvas)
    assert viewed(store, ids[0]).status == "missing"
    assert viewed(store, "n_link").status == "missing"
    assert viewed(store, "n_file").status == "missing"


async def test_the_spelling_check_does_not_list_a_folder_per_node(store, monkeypatch):
    """The cost of one view does not grow with the number of nodes."""
    root = store.project_root("demo")

    async def listings_for(count: int) -> list[str]:
        for index in range(count):
            await store.apply(
                WriteFile(project="demo", path=f"agents/extractor/workspace/n{index}.py", text="x"), USER
            )
        canvas = read_canvas(root)
        canvas.nodes += [
            Node(id=f"n_{count}_{index}", type="script", path=f"agents/extractor/workspace/n{index}.py", position=ORIGIN)
            for index in range(count)
        ]
        write_canvas(root, canvas)
        seen: list[str] = []
        real = confined.listdir

        def counting(folder, relpath):
            seen.append(relpath)
            return real(folder, relpath)

        monkeypatch.setattr(confined, "listdir", counting)
        store.get_project("demo")
        monkeypatch.setattr(confined, "listdir", real)
        return seen

    few = await listings_for(1)
    many = await listings_for(25)
    for folder in ("agents", "agents/extractor/workflow"):
        assert few.count(folder) == many.count(folder), folder


async def a_stage_with_no_node(store) -> str:
    """The stage `one` of `extractor`, with its node removed; gives the folder."""
    ids = await stages(store, "one")
    await store.apply(RemoveNode(project="demo", node=ids[0]), USER)
    return "10-one"


async def test_placing_a_stage_gives_a_folder_its_node_and_undo_takes_it_back(store):
    """BUG-052. No file changes; the node is a row of its agent, with no
    position; one undo removes it, one redo brings it back."""
    folder = await a_stage_with_no_node(store)
    root = store.project_root("demo")
    before = sorted(p.as_posix() for p in (root / "agents").rglob("*"))
    result = await store.apply(PlaceStage(project="demo", agent="extractor", folder=folder), USER)
    assert result.changed_paths == []
    node = read_canvas(root).node(result.node_id)
    assert node.type == "stage"
    assert node.path == "agents/extractor/workflow/10-one"
    assert node.parent == node_of(store, "agent").id
    assert node.position is None
    assert viewed(store, node_of(store, "agent").id).stages_not_on_canvas == []
    assert viewed(store, node.id).status == "ok"
    assert sorted(p.as_posix() for p in (root / "agents").rglob("*")) == before

    entry = store.history("demo").entries[-1]
    assert entry.summary == "placed stage 10-one of extractor on the canvas"
    assert entry.reversible

    await store.undo("demo", USER)
    assert read_canvas(root).node(result.node_id) is None
    assert viewed(store, node_of(store, "agent").id).stages_not_on_canvas == ["10-one"]
    assert sorted(p.as_posix() for p in (root / "agents").rglob("*")) == before

    await store.redo("demo", USER)
    assert read_canvas(root).node(result.node_id).path == node.path


@pytest.mark.parametrize(
    "agent,folder,code",
    [
        ("EXTRACTOR", "10-one", "not_found"),
        ("nobody", "10-one", "not_found"),
        ("extractor", "10-ONE", "not_found"),
        ("extractor", "99-none", "not_found"),
        ("extractor", "notes", "invalid_name"),
        ("extractor", "10-one/scripts", "invalid_name"),
        ("extractor", "..", "invalid_name"),
    ],
)
async def test_placing_a_stage_needs_the_exact_names(store, agent, folder, code):
    await a_stage_with_no_node(store)
    (store.project_root("demo") / "agents/extractor/workflow/notes").mkdir()
    nodes = read_canvas(store.project_root("demo")).nodes
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent=agent, folder=folder), USER)
    assert exc.value.code == code
    assert read_canvas(store.project_root("demo")).nodes == nodes


async def test_placing_a_stage_refuses_a_link_in_the_workflow(store, tmp_path):
    await a_stage_with_no_node(store)
    (tmp_path / "elsewhere").mkdir()
    make_junction(store.project_root("demo") / "agents/extractor/workflow/20-linked", tmp_path / "elsewhere")
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent="extractor", folder="20-linked"), USER)
    assert exc.value.code == "not_found"


async def test_placing_a_stage_needs_an_agent_node(store):
    folder = await a_stage_with_no_node(store)
    await store.apply(RemoveNode(project="demo", node=node_of(store, "agent").id), USER)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent="extractor", folder=folder), USER)
    assert exc.value.code == "not_found"
    assert "no node on the canvas" in exc.value.message


async def test_placing_a_stage_that_has_a_node_is_a_conflict(store):
    await stages(store, "one")
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent="extractor", folder="10-one"), USER)
    assert exc.value.code == "name_conflict"


async def test_placing_a_stage_repairs_a_stage_node_of_another_case(store):
    """The row of the folder and the node of the folder are one node. It
    keeps its id and its edges, what is under it follows, and undo works."""
    ids = await stages(store, "one")
    made = await store.apply(
        CreateScript(project="demo", owner="agents/extractor/workflow/10-one/scripts", name="tool", position=ORIGIN),
        USER,
    )
    await store.apply(Connect(project="demo", source=made.node_id, target=ids[0], type="attach"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.node(ids[0]).path = "agents/extractor/workflow/10-ONE"
    canvas.node(made.node_id).path = "agents/extractor/workflow/10-ONE/scripts/tool.py"
    write_canvas(root, canvas)
    edges = read_canvas(root).edges

    result = await store.apply(PlaceStage(project="demo", agent="extractor", folder="10-one"), USER)

    assert result.node_id == ids[0]
    after = read_canvas(root)
    assert after.node(ids[0]).path == "agents/extractor/workflow/10-one"
    assert after.node(made.node_id).path == "agents/extractor/workflow/10-one/scripts/tool.py"
    assert after.edges == edges
    assert viewed(store, ids[0]).status == "ok"
    await store.undo("demo", USER)
    assert read_canvas(root).node(ids[0]).path == "agents/extractor/workflow/10-ONE"


async def test_a_node_of_another_kind_on_the_folder_stays_a_conflict(store):
    """Only a stage node of this agent is the row of this folder."""
    await a_stage_with_no_node(store)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.nodes.append(Node(id="n_in", type="input", path="agents/extractor/workflow/10-ONE", position=ORIGIN))
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent="extractor", folder="10-one"), USER)
    assert exc.value.code == "name_conflict"
    assert read_canvas(root).node("n_in").path == "agents/extractor/workflow/10-ONE"


async def test_a_stage_node_of_another_agent_on_the_folder_stays_a_conflict(store):
    await a_stage_with_no_node(store)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.nodes.append(Node(id="n_st", type="stage", path="agents/extractor/workflow/10-ONE", parent="n_other"))
    write_canvas(root, canvas)
    with pytest.raises(PathError) as exc:
        await store.apply(PlaceStage(project="demo", agent="extractor", folder="10-one"), USER)
    assert exc.value.code == "name_conflict"


async def test_the_agent_node_lists_every_stage_folder_in_order(store):
    """The frontend builds the order of a reorder from this list, so a folder
    with no node is in it."""
    ids = await stages(store, "one", "two", "three")
    await store.apply(RemoveNode(project="demo", node=ids[1]), USER)
    view = store.get_project("demo")
    agent = next(n for n in view.canvas.nodes if n.type == "agent")
    assert agent.stage_folders == ["10-one", "20-two", "30-three"]
    assert all(n.stage_folders == [] for n in view.canvas.nodes if n.type != "agent")


async def test_stage_folders_is_empty_for_an_agent_off_its_folder(store):
    await stages(store, "one")
    root = store.project_root("demo")
    canvas = read_canvas(root)
    agent = next(n for n in canvas.nodes if n.type == "agent")
    agent.path = "agents/gone"
    write_canvas(root, canvas)
    assert viewed(store, agent.id).stage_folders == []


async def test_a_stage_folder_the_app_cannot_use_does_not_break_the_view(store):
    """A review proved it: a folder `20-bad\\ud800` stopped the whole view
    with a serialization error."""
    await stages(store, "one")
    os.mkdir(store.project_root("demo") / "agents/extractor/workflow/20-bad\ud800")
    view = store.get_project("demo")
    view.model_dump_json()
    agent = next(n for n in view.canvas.nodes if n.type == "agent")
    assert agent.stage_folders == ["10-one"]
    assert agent.stages_not_on_canvas == []
    assert agent.stages_error == (
        "No run can start: the workflow of 'extractor' holds folders that the app cannot use "
        "(1 name hidden: the app cannot use it; rename it in VS Code)."
    )


async def test_the_error_names_a_stray_folder_and_counts_a_name_it_cannot_show(store):
    await stages(store, "one")
    root = store.project_root("demo")
    (root / "agents/extractor/workflow/notes").mkdir()
    os.mkdir(root / "agents/extractor/workflow/20-bad\ud800")
    agent = viewed(store, node_of(store, "agent").id)
    agent.model_dump_json()
    assert "'notes'" in agent.stages_error
    assert "It also holds folders that the app cannot use" in agent.stages_error


async def test_an_agent_folder_the_app_cannot_use_is_counted_and_not_named(store):
    root = store.project_root("demo")
    os.mkdir(root / "agents/bad\ud800")
    view = store.get_project("demo")
    view.model_dump_json()
    assert view.agents_not_on_canvas == []
    assert view.agents_not_on_canvas_hidden == 1


async def test_a_folder_that_goes_during_the_check_is_the_error_of_the_view(store, monkeypatch):
    await stages(store, "one")
    real = confined.listdir

    def gone(root, relpath):
        if relpath == "agents/extractor/workflow":
            raise FileNotFoundError(2, "gone", relpath)
        return real(root, relpath)

    monkeypatch.setattr(confined, "listdir", gone)
    view = viewed(store, node_of(store, "agent").id)
    assert view.stage_folders == []
    assert "no workflow" in view.stages_error


async def test_a_folder_that_became_a_file_during_the_check_is_the_error_of_the_view(store, monkeypatch):
    await stages(store, "one")
    real = confined.listdir

    def not_a_folder(root, relpath):
        if relpath == "agents/extractor/workflow":
            raise NotADirectoryError(20, "not a folder", relpath)
        return real(root, relpath)

    monkeypatch.setattr(confined, "listdir", not_a_folder)
    assert "no workflow" in viewed(store, node_of(store, "agent").id).stages_error


async def test_a_reorder_names_the_stray_folders_that_stop_it(store):
    await stages(store, "one", "two")
    (store.project_root("demo") / "agents/extractor/workflow/notes").mkdir()
    with pytest.raises(PathError) as exc:
        await store.apply(
            ReorderStages(project="demo", agent="extractor", order=["20-two", "10-one"]), USER
        )
    assert exc.value.code == "invalid_name"
    assert "'notes'" in exc.value.message and "stop the order" in exc.value.message
    assert (store.project_root("demo") / "agents/extractor/workflow/10-one").is_dir()


async def test_a_reorder_with_no_stray_folder_keeps_its_own_refusal(store):
    await stages(store, "one", "two")
    with pytest.raises(PathError) as exc:
        await store.apply(ReorderStages(project="demo", agent="extractor", order=["10-one"]), USER)
    assert exc.value.message == "The order must list every stage exactly once"


@pytest.mark.parametrize(
    "kind,path",
    [
        ("agent", "Agents/extractor"),
        ("agent", "AGENTS/extractor"),
        ("stage", "agents/extractor/WORKFLOW/10-one"),
        ("stage", "Agents/extractor/workflow/10-one"),
    ],
)
async def test_another_spelling_of_the_fixed_folders_shows_missing(store, kind, path):
    await stages(store, "one")
    root = store.project_root("demo")
    canvas = read_canvas(root)
    node = next(n for n in canvas.nodes if n.type == kind)
    node.path = path
    write_canvas(root, canvas)
    assert viewed(store, node.id).status == "missing"
