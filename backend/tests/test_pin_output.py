"""Output pinning (SPEC §2, §7 item 7, D2/D3): an Output follows the newest
succeeded run unless its template entry is pinned to one run — and a pin is
an ordinary, undoable edit of agent.json."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wocai.store.canvas import Position, output_id, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    DeleteRun,
    OutputEntry,
    PinEdit,
    UpdateAgentSettings,
)
from wocai.store.paths import PathError
from wocai.store.store import NodeView, ProjectStore
from tests.run_fixtures import make_run

USER = Author()
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await made.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[{"name": "report.md", "description": "The report."}],
        ),
        USER,
    )
    await make_run(made, "r1", {"report.md": "one"})
    await make_run(made, "r2", {"report.md": "two"})
    return made


def the_output(store: ProjectStore, name: str = "report.md") -> NodeView:
    return next(
        n for n in store.get_project("demo").canvas.nodes if n.type == "output" and n.label == name
    )


def template(store: ProjectStore) -> list[dict]:
    path = store.project_root("demo") / "agents/extractor/agent.json"
    return json.loads(path.read_text(encoding="utf-8"))["outputs"]


async def pin(store: ProjectStore, run_id: str | None, name: str = "report.md") -> None:
    node = the_output(store, name)
    await store.apply(store.pin_command("demo", node.id, run_id), USER)


async def test_an_unpinned_output_follows_the_newest_succeeded_run(store):
    node = the_output(store)
    agent_id = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    assert node.id == output_id(agent_id, "report.md") and node.parent == agent_id
    assert node.status == "ok" and node.pin is None
    assert node.resolved_path == "agents/extractor/runs/r2/report.md"
    assert node.description == "The report." and node.position is None


async def test_pinning_is_a_template_edit_that_points_the_output_at_that_run(store):
    await pin(store, "r1")
    assert template(store) == [{"name": "report.md", "description": "The report.", "pin": "r1"}]
    node = the_output(store)
    assert node.pin == "r1" and node.resolved_path == "agents/extractor/runs/r1/report.md"
    assert node.status == "ok"
    # Runs never write the canvas, and a pin does not either: canvas.json
    # holds no Output.
    assert all(n.type != "output" for n in read_canvas(store.project_root("demo")).nodes)


async def test_a_pinned_output_is_left_alone_by_a_later_run(store):
    await pin(store, "r1")
    await make_run(store, "r3", {"report.md": "three"})
    assert the_output(store).resolved_path == "agents/extractor/runs/r1/report.md"
    # A template name is shown by its Output, never as Not declared (D5).
    assert "agents/extractor/runs/r3/report.md" not in store.get_project("demo").not_declared


async def test_unpinning_follows_the_newest_succeeded_run_again(store):
    await pin(store, "r1")
    await pin(store, None)
    node = the_output(store)
    assert node.pin is None and node.resolved_path == "agents/extractor/runs/r2/report.md"


async def test_a_nested_output_is_pinned_to_the_same_sub_path(store):
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "out/report.md"}]),
        USER,
    )
    await make_run(store, "r3", {"out/report.md": "three"})
    await make_run(store, "r4", {"out/report.md": "four"})
    assert the_output(store, "out/report.md").resolved_path == "agents/extractor/runs/r4/out/report.md"
    await pin(store, "r3", "out/report.md")
    assert the_output(store, "out/report.md").resolved_path == "agents/extractor/runs/r3/out/report.md"


async def test_pinning_to_a_run_without_that_file_is_refused_and_writes_nothing(store):
    await make_run(store, "r9", {"other.csv": "x"})
    before = template(store)
    with pytest.raises(PathError) as info:
        await pin(store, "r9")
    assert info.value.code == "not_found" and "r9" in info.value.message
    with pytest.raises(PathError):
        await pin(store, "../r1")
    assert template(store) == before


async def test_a_pin_to_a_script_run_is_refused(store):
    """Phase 8C: a script run is no answer of the agent's workflow, so an
    Output can never name one."""
    await make_run(store, "r3", {"report.md": "from a script"}, kind="script")
    before = template(store)
    with pytest.raises(PathError, match="script run"):
        await store.apply(
            UpdateAgentSettings(
                project="demo", agent="extractor", pin=PinEdit(name="report.md", run_id="r3")
            ),
            USER,
        )
    assert template(store) == before


@pytest.mark.parametrize("record", [None, "{not json", '{"run_id": "r3"}'])
async def test_a_pin_to_a_run_with_no_readable_record_is_refused(store, record):
    """Fail closed: a run whose run.json is gone or does not validate cannot
    show that it is an agent run."""
    folder = store.project_root("demo") / "agents/extractor/runs/r3"
    folder.mkdir()
    (folder / "report.md").write_text("three", encoding="utf-8")
    if record is not None:
        (folder / "run.json").write_text(record, encoding="utf-8")
    before = template(store)
    with pytest.raises(PathError, match="no readable record"):
        await pin(store, "r3")
    assert template(store) == before


async def test_only_an_output_can_be_pinned(store):
    agent_id = next(n.id for n in read_canvas(store.project_root("demo")).nodes if n.type == "agent")
    with pytest.raises(PathError) as info:
        store.pin_command("demo", agent_id, "r1")
    assert info.value.code == "invalid_name"
    # "ghost.md" is not in the template: `pin_command` only parses the node
    # id and resolves the agent, so this is checked in the handler, under
    # the lock, against the live document — not here.
    with pytest.raises(PathError) as info:
        await store.apply(store.pin_command("demo", output_id(agent_id, "ghost.md"), "r1"), USER)
    assert info.value.code == "not_found" and "output template" in info.value.message


async def test_pinning_does_not_clobber_a_concurrent_template_edit(store):
    """TASK-052 review finding: the old `pin_command` read the whole template
    before the lock and rebuilt it whole, so applying a pin command built
    from a stale read could silently undo a template edit that landed in
    between. The narrow `PinEdit` field means the merge happens under the
    lock, from the document as it stands there — so it never can."""
    node = the_output(store)
    stale = store.pin_command("demo", node.id, "r1")
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[
                {"name": "report.md", "description": "The report."},
                {"name": "summary.md", "description": "A short summary."},
            ],
        ),
        USER,
    )
    await store.apply(stale, USER)
    assert template(store) == [
        {"name": "report.md", "description": "The report.", "pin": "r1"},
        {"name": "summary.md", "description": "A short summary.", "pin": None},
    ]


async def test_deleting_the_pinned_run_unpins_in_the_same_entry_and_falls_back(store):
    await pin(store, "r1")
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="r1"), USER)
    assert template(store)[0]["pin"] is None
    entry = store.history("demo").entries[-1]
    assert entry.command == "DeleteRun"
    assert "agents/extractor/agent.json" in entry.paths
    node = the_output(store)
    assert node.pin is None and node.resolved_path == "agents/extractor/runs/r2/report.md"


async def test_undo_of_a_pin_is_refused_once_its_run_is_deleted(store):
    """SPEC §7.4: an undo whose target has since been changed — here, by
    DeleteRun's own unpin of the same entry — is refused, and the refusal
    names the change."""
    await pin(store, "r1")
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="r1"), USER)
    with pytest.raises(PathError) as info:
        await store.undo("demo", USER)
    assert info.value.code == "history_conflict"
    assert "r1" in info.value.message and "deleted run" in info.value.message.lower()
    # Nothing was reverted: the unpin DeleteRun made is still in force.
    assert template(store)[0]["pin"] is None


async def test_deleting_an_unpinned_run_leaves_the_template_alone(store):
    before = (store.project_root("demo") / "agents/extractor/agent.json").read_bytes()
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="r2"), USER)
    assert (store.project_root("demo") / "agents/extractor/agent.json").read_bytes() == before
    assert the_output(store).resolved_path == "agents/extractor/runs/r1/report.md"


async def test_a_pin_is_undoable(store):
    await pin(store, "r1")
    entry = store.history("demo").entries[-1]
    assert entry.command == "UpdateAgentSettings" and entry.reversible
    await store.undo("demo", USER)
    node = the_output(store)
    assert node.pin is None and node.resolved_path == "agents/extractor/runs/r2/report.md"
    await store.redo("demo", USER)
    assert the_output(store).pin == "r1"


async def test_append_output_adds_one_entry_and_keeps_the_pins(store):
    """R11: Promote sends one entry; the store appends it under the lock,
    so a pin set since the panel loaded the template is not lost."""
    await pin(store, "r1")
    await store.apply(
        UpdateAgentSettings(
            project="demo", agent="extractor",
            append_output=OutputEntry(name="notes.md", description="Promoted."),
        ),
        USER,
    )
    assert template(store) == [
        {"name": "report.md", "description": "The report.", "pin": "r1"},
        {"name": "notes.md", "description": "Promoted.", "pin": None},
    ]
    entry = store.history("demo").entries[-1]
    assert entry.command == "UpdateAgentSettings"
    assert entry.summary == "changed extractor's output template"
    await store.undo("demo", USER)
    assert [item["name"] for item in template(store)] == ["report.md"]


async def test_append_output_refuses_a_name_the_template_holds(store):
    with pytest.raises(PathError) as exc:
        await store.apply(
            UpdateAgentSettings(project="demo", agent="extractor", append_output=OutputEntry(name="REPORT.md")),
            USER,
        )
    assert exc.value.code == "name_conflict"


async def test_append_output_never_comes_with_outputs_or_a_pin(store):
    for extra in ({"outputs": []}, {"pin": PinEdit(name="report.md", run_id="r1")}):
        with pytest.raises(PathError) as exc:
            await store.apply(
                UpdateAgentSettings(
                    project="demo", agent="extractor", append_output=OutputEntry(name="x.md"), **extra
                ),
                USER,
            )
        assert exc.value.code == "invalid_name"
    assert [item["name"] for item in template(store)] == ["report.md"]
