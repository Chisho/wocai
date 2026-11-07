from pathlib import Path

import pytest

from tests.junctions import short_name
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
    Disconnect,
    ImportedFile,
    ImportFiles,
    MoveNode,
    RemoveNode,
    RenameProject,
    RenameStage,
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


async def test_repointing_onto_a_path_that_swallows_another_node_is_refused(store):
    """The destructive case: repoint a stray Input node onto the agent's folder,
    then remove that Input node with delete_backing — _drop_subtree's prefix
    matching would take the entire agent with it."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(
            RepointNode(project="demo", node=node.id, path="agents/extractor"), USER
        )
    assert exc.value.code == "name_conflict"
    assert (store.project_root("demo") / "agents" / "extractor" / "soul.md").is_file()


@pytest.mark.parametrize("path", ["agents", "AGENTS"])
async def test_a_node_cannot_stand_on_the_folder_of_all_the_agents(store, path):
    """RemoveNode(delete_backing=True) on it would delete every agent, and
    no agent's live-run guard covers it."""
    await store.apply(
        ImportFiles(project="demo", files=[ImportedFile(path="a.txt", content=b"A")], place=ORIGIN),
        USER,
    )
    node = next(n for n in read_canvas(store.project_root("demo")).nodes if n.type == "input")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=node.id, path=path), USER)
    assert exc.value.code == "invalid_name"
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
    ["files/a.txt", "agents/extractor/soul.md", "agents/extractor/workflow/10-extract", "Agents/extractor"],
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


async def test_a_node_of_another_agent_still_stops_a_repoint(store):
    """The exemption is for the agent's own children, by `parent`."""
    second = await store.apply(CreateAgent(project="demo", name="other", position=ORIGIN), USER)
    await store.apply(CreateStage(project="demo", agent="other", name="extract"), USER)
    root = store.project_root("demo")
    canvas = read_canvas(root)
    canvas.nodes = [n for n in canvas.nodes if n.id != second.node_id]
    write_canvas(root, canvas)
    agent = node_of(store, "agent")
    with pytest.raises(PathError) as exc:
        await store.apply(RepointNode(project="demo", node=agent.id, path="agents/other"), USER)
    assert exc.value.code == "name_conflict"
