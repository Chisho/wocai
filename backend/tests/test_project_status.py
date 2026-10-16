"""Phase 9 Task 6 (R14): a project's status line, derived from its runs, the
live runs and the live Assistant turns. A read: nothing is written to disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder, WriteRunState
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStatus, ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    return made


def stages(*statuses: str) -> list[StageState]:
    return [
        StageState(folder=f"{(index + 1) * 10}-step{index + 1}", status=status)
        for index, status in enumerate(statuses)
    ]


async def record(
    store: ProjectStore,
    run_id: str,
    status: str,
    stage_statuses: tuple[str, ...],
    *,
    created_at: str,
    finished_at: str | None = None,
    resumed_at: str | None = None,
    kind: str = "agent",
) -> None:
    """A run as the runtime records it: its folder and its run.json, written
    by the run itself."""
    runner = Author(kind="agent_run", id=run_id)
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), runner)
    state = RunState(
        run_id=run_id,
        project="demo",
        agent="extractor",
        kind=kind,
        status=status,
        created_at=created_at,
        resumed_at=resumed_at,
        finished_at=finished_at,
        stages=stages(*stage_statuses),
    )
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state), runner
    )


def status_of(store: ProjectStore, live_runs=(), turns=()) -> ProjectStatus:
    (summary,) = store.list_projects(set(live_runs), set(turns))
    return summary.status


async def test_a_project_with_no_runs_is_idle_and_changed_at_its_last_entry(store):
    (summary,) = store.list_projects(set(), set())
    assert summary.id == "demo"
    assert summary.status == ProjectStatus(kind="idle")
    assert summary.changed_at == store.history("demo").entries[-1].at


async def test_a_live_run_shows_its_stage_and_its_position(store):
    await record(
        store, "20261001-100000", "running", ("finished", "running", "pending"),
        created_at="2026-10-01T10:00:00Z",
    )
    status = status_of(store, live_runs={"demo/extractor/20261001-100000"})
    assert status == ProjectStatus(
        kind="running",
        run_kind="agent",
        agent="extractor",
        stage="20-step2",
        stage_index=2,
        stage_count=3,
        started_at="2026-10-01T10:00:00Z",
        ended_at=None,
    )


async def test_a_running_record_with_no_live_task_reads_as_interrupted(store):
    await record(
        store, "20261001-100000", "running", ("finished", "running", "pending"),
        created_at="2026-10-01T10:00:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index) == ("interrupted", "20-step2", 2)
    # A live run of ANOTHER project, or of another agent, is not this one.
    assert status_of(store, live_runs={"other/extractor/20261001-100000"}).kind == "interrupted"


async def test_a_failed_run_names_the_stage_it_failed_at(store):
    await record(
        store, "20261001-100000", "failed", ("finished", "finished", "failed"),
        created_at="2026-10-01T10:00:00Z", finished_at="2026-10-01T10:05:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index, status.stage_count) == ("failed", "30-step3", 3, 3)
    assert status.ended_at == "2026-10-01T10:05:00Z"


async def test_a_finished_run_names_no_stage(store):
    await record(
        store, "20261001-100000", "finished", ("finished", "finished"),
        created_at="2026-10-01T10:00:00Z", finished_at="2026-10-01T10:05:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index, status.stage_count) == ("finished", None, None, 2)


async def test_the_newest_run_wins_and_a_live_run_wins_over_a_newer_one(store):
    await record(
        store, "20261001-090000", "running", ("running",), created_at="2026-10-01T09:00:00Z"
    )
    await record(
        store, "20261001-110000", "failed", ("failed",),
        created_at="2026-10-01T11:00:00Z", finished_at="2026-10-01T11:01:00Z",
    )
    assert status_of(store).kind == "failed"
    live = status_of(store, live_runs={"demo/extractor/20261001-090000"})
    assert (live.kind, live.started_at) == ("running", "2026-10-01T09:00:00Z")


async def test_a_script_run_has_no_stage(store):
    await record(
        store, "20261001-100000", "finished", (), created_at="2026-10-01T10:00:00Z",
        finished_at="2026-10-01T10:00:02Z", kind="script",
    )
    status = status_of(store)
    assert (status.kind, status.run_kind, status.stage, status.stage_count) == ("finished", "script", None, None)


async def test_a_live_assistant_turn_sets_assistant_working(store):
    status = status_of(store, turns={"demo"})
    assert status.assistant_working is True and status.kind == "idle"
    assert status_of(store, turns={"other"}).assistant_working is False


async def test_changed_at_is_the_newest_of_the_last_entry_and_the_runs(store):
    await record(
        store, "20261001-100000", "finished", ("finished",),
        created_at="2026-10-01T10:00:00Z", finished_at="2999-01-01T00:00:00Z",
    )
    (summary,) = store.list_projects(set(), set())
    assert summary.changed_at == "2999-01-01T00:00:00Z"


async def test_project_ids_lists_the_projects_without_their_status(store):
    await store.apply(CreateProject(name="alpha"), USER)
    assert store.project_ids() == ["alpha", "demo"]


async def test_a_live_resumed_run_counts_its_time_from_the_current_attempt(store):
    await record(
        store, "20261001-100000", "running", ("running",),
        created_at="2026-10-01T10:00:00Z", resumed_at="2026-10-01T12:00:00Z",
    )
    status = status_of(store, live_runs={"demo/extractor/20261001-100000"})
    assert (status.kind, status.started_at) == ("running", "2026-10-01T12:00:00Z")


async def test_a_project_that_cannot_be_read_is_left_out_of_the_list(store, monkeypatch, caplog):
    await store.apply(CreateProject(name="broken"), USER)
    real_newest = store.history_newest_at

    def newest(project_id: str):
        if project_id == "broken":
            raise PermissionError("history/log.jsonl")
        return real_newest(project_id)

    monkeypatch.setattr(store, "history_newest_at", newest)
    with caplog.at_level("WARNING"):
        listed = store.list_projects(set(), set())
    assert [summary.id for summary in listed] == ["demo"]
    assert "broken" in caplog.text
