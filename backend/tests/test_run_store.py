import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from wocai.store.canvas import Position
from wocai.store.commands import (
    AppendFile,
    Author,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

USER = Author()
RUNNER = Author(kind="agent_run", id="20260902-101500")
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    return made


def state(run_id: str = "20260902-101500", **overrides) -> RunState:
    fields = dict(
        run_id=run_id,
        project="demo",
        agent="extractor",
        kind="agent",
        status="running",
        created_at="2026-09-02T10:15:00Z",
        model={"label": "glm", "name": "glm-test"},
        stages=[StageState(folder="10-extract")],
    )
    fields.update(overrides)
    return RunState(**fields)


async def test_appending_does_not_rewrite_canvas_json(store):
    """The reason FILE_HANDLERS exists. A stage appends to run.log on every
    iteration; if that went through the canvas path, canvas.json would be
    rewritten dozens of times per stage and a full project view broadcast
    with each one."""
    root = store.project_root("demo")
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    before = (root / "canvas.json").read_bytes()
    before_mtime = (root / "canvas.json").stat().st_mtime_ns
    for line in ("one\n", "two\n"):
        await store.apply(
            AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text=line),
            RUNNER,
        )
    assert (root / "canvas.json").read_bytes() == before
    assert (root / "canvas.json").stat().st_mtime_ns == before_mtime
    assert (root / "agents/extractor/runs/r1/run.log").read_text() == "one\ntwo\n"


async def test_appending_to_a_new_file_reports_a_canvas_change(store):
    """Creating a path can flip a node from placeholder to ok, so the first
    append must broadcast; later appends to the same file must not."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    first = await store.apply(
        AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text="a\n"), RUNNER
    )
    second = await store.apply(
        AppendFile(project="demo", path="agents/extractor/runs/r1/run.log", text="b\n"), RUNNER
    )
    assert first.canvas_changed is True
    assert second.canvas_changed is False


async def test_appending_outside_the_project_is_refused(store):
    with pytest.raises(PathError):
        await store.apply(AppendFile(project="demo", path="../escape.log", text="x"), RUNNER)


async def test_appending_to_canvas_json_is_refused(store):
    with pytest.raises(PathError) as exc:
        await store.apply(AppendFile(project="demo", path="canvas.json", text="x"), RUNNER)
    assert exc.value.code == "store_owned"


async def test_run_state_round_trips_through_the_store(store):
    await store.apply(
        CreateRunFolder(project="demo", agent="extractor", run_id="20260902-101500"), RUNNER
    )
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="20260902-101500", state=state()),
        RUNNER,
    )
    read = store.read_run("demo", "extractor", "20260902-101500")
    assert read.status == "interrupted"  # nothing is live in this test
    assert read.stages[0].folder == "10-extract"
    assert read.model["label"] == "glm"


async def test_a_running_run_with_no_live_task_reads_as_interrupted(store):
    """SPEC delta H. The backend restarted mid-run; the file still says
    "running". Reported as interrupted, never rewritten on read — a read
    that repairs state is a canvas that lies."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    # `live` holds `agent/run-id` strings (BUG-028), never the bare run id.
    assert store.read_run("demo", "extractor", "r1", live={"extractor/r1"}).status == "running"
    assert store.read_run("demo", "extractor", "r1", live=set()).status == "interrupted"
    on_disk = (store.project_root("demo") / "agents/extractor/runs/r1/run.json").read_text()
    assert '"running"' in on_disk  # untouched


async def test_listing_runs_is_newest_first_and_skips_folders_with_no_state(store):
    for run_id in ("20260902-101500", "20260902-101600"):
        await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), RUNNER)
        await store.apply(
            WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state(run_id)),
            RUNNER,
        )
    await store.apply(
        CreateRunFolder(project="demo", agent="extractor", run_id="20260902-101700"), RUNNER
    )
    listed = [run.run_id for run in store.list_runs("demo", "extractor")]
    assert listed == ["20260902-101600", "20260902-101500"]


async def test_run_state_is_written_atomically(store, monkeypatch):
    """A half-written run.json is read by the run monitor a second later."""
    import os

    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    seen: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src, dst, *args, **kwargs):
        seen.append((str(src), str(dst)))
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(os, "replace", spy)
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    assert any(dst.endswith("run.json") for _, dst in seen)


async def test_agent_settings_round_trip(store):
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            model="glm",
            budgets={"stage_token_budget": 5000, "max_iterations": None},
        ),
        USER,
    )
    settings = store.agent_settings("demo", "extractor")
    assert settings.model == "glm"
    assert settings.budgets.stage_token_budget == 5000
    assert settings.budgets.max_iterations is None


async def test_agents_using_a_model_are_found_across_projects(store):
    await store.apply(CreateProject(name="other"), USER)
    await store.apply(CreateAgent(project="other", name="summarizer", position=ORIGIN), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="glm", budgets={}), USER
    )
    await store.apply(
        UpdateAgentSettings(project="other", agent="summarizer", model="glm", budgets={}), USER
    )
    assert sorted(store.agents_using_model("glm")) == ["demo/extractor", "other/summarizer"]
    assert store.agents_using_model("absent") == []


async def test_a_running_stage_of_an_interrupted_run_reads_as_interrupted(store):
    state = RunState(
        run_id="r2",
        project="demo",
        agent="extractor",
        kind="agent",
        status="running",
        created_at="2026-09-18T10:00:00Z",
        stages=[
            StageState(folder="10-extract", status="finished"),
            StageState(folder="20-report", status="running"),
        ],
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r2"), Author())
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r2", state=state), Author()
    )
    read = store.read_run("demo", "extractor", "r2", live=set())
    assert read.status == "interrupted"
    assert [s.status for s in read.stages] == ["finished", "interrupted"]
    on_disk = RunState.model_validate_json(
        (store.project_root("demo") / "agents/extractor/runs/r2/run.json").read_text()
    )
    assert on_disk.stages[1].status == "running"  # derived, never written back


async def test_a_runs_undeclared_files_are_listed_as_not_declared(store):
    """D5: what a run produced that neither the output template nor a stage
    declared has to be visible somewhere, or the app is quietly hiding work
    that happened."""
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    for name in ("report.md", "scratch.py", "run.log"):
        await store.apply(
            WriteFile(project="demo", path=f"agents/extractor/runs/r1/{name}", text="x"), RUNNER
        )
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r1", state=state("r1")), RUNNER
    )
    not_declared = store.get_project("demo").not_declared
    assert "agents/extractor/runs/r1/scratch.py" in not_declared
    assert "agents/extractor/runs/r1/report.md" in not_declared
    # run.log is the runtime's own bookkeeping, not something the agent left.
    assert "agents/extractor/runs/r1/run.log" not in not_declared


def test_a_run_json_without_kind_does_not_validate():
    """R1, no legacy: a run.json from before Phase 8C is not read as an agent run."""
    with pytest.raises(ValidationError):
        RunState.model_validate(
            {"run_id": "r", "project": "p", "agent": "a", "created_at": "2026-09-27T00:00:00Z"}
        )


async def test_a_run_json_without_kind_is_not_a_run_the_store_names(store):
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r1"), RUNNER)
    old = state("r1").model_dump(mode="json")
    del old["kind"]
    (store.project_root("demo") / "agents/extractor/runs/r1/run.json").write_text(
        json.dumps(old), encoding="utf-8"
    )
    assert store.list_runs("demo", "extractor") == []
    with pytest.raises(PathError):
        store.read_run("demo", "extractor", "r1")
