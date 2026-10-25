"""Pass 8 (design §5 and §7): an Output follows the newest successful run
that made its file, and it is stale when a newer successful stage run made
new results of an earlier stage. Both are derived when the canvas is read;
nothing of them is written to disk."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    DeleteRun,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.outputs import StaleNote, stale_sentence
from wocai.store.runstate import (
    CopiedStage,
    RunState,
    StageRunRecord,
    StageState,
    run_dir,
)
from wocai.store.store import NodeView, ProjectStore

USER = Author()
AGENT = "a"
STAGES = ("10-extract", "20-classify", "30-report")
MADE_BY = {"10-extract": "pages.json", "20-classify": "labels.csv", "30-report": "report.md"}


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name=AGENT, position=Position(x=0, y=0)), USER)
    await made.apply(
        UpdateAgentSettings(
            project="demo",
            agent=AGENT,
            outputs=[{"name": name} for name in MADE_BY.values()],
        ),
        USER,
    )
    return made


def at(hour: int, minute: int = 0) -> str:
    return f"2026-10-25T{hour:02d}:{minute:02d}:00Z"


def path(run_id: str, name: str) -> str:
    return f"{run_dir(AGENT, run_id)}/{name}"


async def write_run(store: ProjectStore, state: RunState, files: list[str]) -> None:
    """A run folder, its files and its run.json, written as the run itself
    writes them."""
    author = Author(kind="agent_run", id=state.run_id)
    await store.apply(CreateRunFolder(project="demo", agent=AGENT, run_id=state.run_id), author)
    for name in files:
        await store.apply(
            WriteFile(project="demo", path=path(state.run_id, name), text=f"{state.run_id} {name}"),
            author,
        )
    await store.apply(
        WriteRunState(project="demo", agent=AGENT, run_id=state.run_id, state=state), author
    )


async def full_run(
    store: ProjectStore,
    run_id: str,
    hour: int,
    *,
    failed_at: str | None = None,
    declare: bool = True,
) -> RunState:
    """An agent run of the three stages, created at `hour`; stage k finishes
    at `hour`:k0. Each stage declares its file (unless `declare` is False).
    With `failed_at`, that stage fails and the later ones stay pending."""
    stages: list[StageState] = []
    files: list[str] = []
    ended = False
    for number, folder in enumerate(STAGES, start=1):
        if ended:
            stages.append(StageState(folder=folder))
            continue
        if folder == failed_at:
            stages.append(StageState(folder=folder, status="failed"))
            ended = True
            continue
        name = MADE_BY[folder]
        files.append(name)
        stages.append(
            StageState(
                folder=folder,
                status="finished",
                finished_at=at(hour, number * 10),
                outputs=[path(run_id, name)] if declare else [],
            )
        )
    state = RunState(
        run_id=run_id,
        project="demo",
        agent=AGENT,
        kind="agent",
        status="failed" if failed_at else "finished",
        created_at=at(hour),
        finished_at=at(hour, 40),
        stages=stages,
    )
    await write_run(store, state, files)
    return state


def made_where(source: RunState, folder: str) -> tuple[str, str]:
    """The run in which `folder` really ran, and when it finished there: a
    copy keeps the record of the run it came from."""
    copied = source.stage_run.copied if source.stage_run is not None else []
    for stage in copied:
        if stage.folder == folder:
            return stage.made_in, stage.finished_at
    own = next(s for s in source.stages if s.folder == folder)
    assert own.finished_at is not None
    return source.run_id, own.finished_at


async def stage_run(
    store: ProjectStore,
    run_id: str,
    hour: int,
    stage: str,
    source: RunState | None,
    *,
    status: str = "finished",
    declares: tuple[str, ...] | None = None,
    extra: tuple[str, ...] = (),
) -> RunState:
    """A stage run of `stage`, created at `hour`, that copied the results of
    the earlier stages from `source` and finished its stage at `hour`:30.
    `declares` are the names its own stage declared (default: the stage's
    own file); `extra` are files it wrote and did not declare."""
    position = STAGES.index(stage) + 1
    copied: list[CopiedStage] = []
    files: list[str] = []
    for folder in STAGES[: position - 1]:
        assert source is not None
        made_in, finished_at = made_where(source, folder)
        name = MADE_BY[folder]
        files.append(name)
        copied.append(
            CopiedStage(
                folder=folder, made_in=made_in, finished_at=finished_at, outputs=[path(run_id, name)]
            )
        )
    names = declares if declares is not None else (MADE_BY[stage],)
    finished = status == "finished"
    files += [name for name in names if name not in files] if finished else []
    files += list(extra)
    state = RunState(
        run_id=run_id,
        project="demo",
        agent=AGENT,
        kind="stage",
        status=status,
        created_at=at(hour),
        finished_at=at(hour, 40),
        stages=[
            StageState(
                folder=stage,
                status="finished" if finished else "failed",
                finished_at=at(hour, 30) if finished else None,
                outputs=[path(run_id, name) for name in names] if finished else [],
            )
        ],
        stage_run=StageRunRecord(
            stage=stage,
            position=position,
            total=len(STAGES),
            source=source.run_id if source is not None else None,
            copied=copied,
            copy_done=True,
            copied_files=len(copied),
        ),
    )
    await write_run(store, state, files)
    return state


def outputs(store: ProjectStore) -> dict[str, NodeView]:
    return {n.label: n for n in store.get_project("demo").canvas.nodes if n.type == "output"}


def resolved(store: ProjectStore) -> dict[str, str | None]:
    return {name: view.resolved_path for name, view in outputs(store).items()}


# -- resolution (design §5) -------------------------------------------------------


async def test_a_stage_run_that_made_the_file_moves_the_output_and_one_that_only_copied_it_does_not(
    store,
):
    full = await full_run(store, "20261025-090000", 9)
    await stage_run(store, "20261025-100000", 10, "20-classify", full, extra=("report.md",))
    assert resolved(store) == {
        "pages.json": path(full.run_id, "pages.json"),  # only copied
        "labels.csv": path("20261025-100000", "labels.csv"),  # made by the stage
        "report.md": path(full.run_id, "report.md"),  # written, not declared
    }
    # C19: a stage that overwrites a copied file and declares it made that file.
    await stage_run(
        store, "20261025-110000", 11, "20-classify", full, declares=("labels.csv", "pages.json")
    )
    assert resolved(store)["pages.json"] == path("20261025-110000", "pages.json")
    assert resolved(store)["labels.csv"] == path("20261025-110000", "labels.csv")


async def test_a_declared_path_is_compared_in_its_plain_form(store):
    """The model can declare "<run>/./labels.csv"; that is labels.csv."""
    full = await full_run(store, "20261025-090000", 9)
    later = await stage_run(store, "20261025-100000", 10, "20-classify", full)
    stage = later.stages[0].model_copy(
        update={"outputs": [f"{run_dir(AGENT, later.run_id)}/./labels.csv"]}
    )
    await store.apply(
        WriteRunState(
            project="demo", agent=AGENT, run_id=later.run_id,
            state=later.model_copy(update={"stages": [stage]}),
        ),
        Author(kind="agent_run", id=later.run_id),
    )
    assert resolved(store)["labels.csv"] == path(later.run_id, "labels.csv")


async def test_a_newer_agent_run_wins_and_the_placeholder_rule_stays(store):
    full = await full_run(store, "20261025-090000", 9)
    await stage_run(store, "20261025-100000", 10, "20-classify", full)
    newer = await full_run(store, "20261025-110000", 11)
    assert resolved(store) == {name: path(newer.run_id, name) for name in MADE_BY.values()}
    # The newest candidate has no report.md: a placeholder, with no fallback
    # to an older run that has one.
    (store.project_root("demo") / path(newer.run_id, "report.md")).unlink()
    report = outputs(store)["report.md"]
    assert (report.status, report.resolved_path, report.stale) == ("placeholder", None, None)
    # A failed stage run is no candidate, and a newer script run is none either.
    await stage_run(store, "20261025-120000", 12, "20-classify", newer, status="failed")
    script = RunState(
        run_id="20261025-130000", project="demo", agent=AGENT, kind="script",
        status="finished", created_at=at(13), finished_at=at(13, 1),
    )
    await write_run(store, script, ["labels.csv"])
    assert resolved(store)["labels.csv"] == path(newer.run_id, "labels.csv")


async def test_an_output_is_never_missing(store):
    full = await full_run(store, "20261025-090000", 9)
    (store.project_root("demo") / path(full.run_id, "report.md")).unlink()
    assert {(n, v.status) for n, v in outputs(store).items()} == {
        ("pages.json", "ok"), ("labels.csv", "ok"), ("report.md", "placeholder"),
    }
    shutil.rmtree(store.project_root("demo") / run_dir(AGENT, full.run_id))
    views = outputs(store).values()
    assert {view.status for view in views} == {"placeholder"}
    assert all(view.resolved_path is None and view.stale is None for view in views)


# -- staleness (design §7) --------------------------------------------------------


async def test_a_newer_successful_stage_run_of_an_earlier_stage_makes_an_output_stale(store):
    before = (store.project_root("demo") / "canvas.json").read_bytes()
    full = await full_run(store, "20261025-090000", 9)
    later = await stage_run(store, "20261025-100000", 10, "20-classify", full)
    view = outputs(store)["report.md"]
    assert view.status == "ok" and view.resolved_path == path(full.run_id, "report.md")
    assert view.stale == StaleNote(
        stage_run=later.run_id,
        stage="20-classify",
        made_by="30-report",
        run=full.run_id,
        since=at(10, 30),
        based_on=at(9, 20),
    )
    # The stage run's own Output and the Output of an earlier stage are not stale.
    assert outputs(store)["labels.csv"].stale is None
    assert outputs(store)["pages.json"].stale is None
    # Nothing derived is written: no `stale` in a file.
    assert (store.project_root("demo") / "canvas.json").read_bytes() == before
    for folder in (store.project_root("demo") / "agents/a/runs").iterdir():
        assert "stale" not in (folder / "run.json").read_text(encoding="utf-8")


async def test_a_newer_stage_run_names_the_newest_one(store):
    full = await full_run(store, "20261025-090000", 9)
    await stage_run(store, "20261025-100000", 10, "10-extract", None)
    newest = await stage_run(store, "20261025-110000", 11, "20-classify", full)
    assert outputs(store)["report.md"].stale.stage_run == newest.run_id


async def test_a_stage_run_in_the_source_chain_does_not_make_it_stale(store):
    full = await full_run(store, "20261025-090000", 9)
    classify = await stage_run(store, "20261025-100000", 10, "20-classify", full)
    report = await stage_run(store, "20261025-110000", 11, "30-report", classify)
    views = outputs(store)
    assert views["report.md"].resolved_path == path(report.run_id, "report.md")
    assert views["report.md"].stale is None
    assert views["labels.csv"].resolved_path == path(classify.run_id, "labels.csv")
    assert views["labels.csv"].stale is None


async def test_a_newer_full_run_and_a_full_run_that_failed_later_do_not(store):
    full = await full_run(store, "20261025-090000", 9)
    # D9: a full run that finished 20 again and then failed moves no Output
    # and makes nothing stale.
    await full_run(store, "20261025-100000", 10, failed_at="30-report")
    report = outputs(store)["report.md"]
    assert report.resolved_path == path(full.run_id, "report.md") and report.stale is None
    await stage_run(store, "20261025-110000", 11, "20-classify", full)
    assert outputs(store)["report.md"].stale is not None
    newer = await full_run(store, "20261025-120000", 12)
    report = outputs(store)["report.md"]
    assert report.resolved_path == path(newer.run_id, "report.md") and report.stale is None


async def test_a_failed_stage_run_does_not(store):
    full = await full_run(store, "20261025-090000", 9)
    await stage_run(store, "20261025-100000", 10, "20-classify", full, status="failed")
    views = outputs(store)
    assert views["labels.csv"].resolved_path == path(full.run_id, "labels.csv")
    assert all(view.stale is None for view in views.values())


async def test_the_maker_falls_back_to_the_last_finished_stage(store):
    """C13: no stage of the run declared the file, so the cautious choice is
    the last finished stage. pages.json is then counted as made in 30 too."""
    full = await full_run(store, "20261025-090000", 9, declare=False)
    await stage_run(store, "20261025-100000", 10, "20-classify", full)
    views = outputs(store)
    assert views["report.md"].stale.made_by == "30-report"
    assert views["pages.json"].stale.made_by == "30-report"
    assert views["pages.json"].stale.stage == "20-classify"


async def test_the_maker_reads_a_declared_path_in_its_plain_form(store):
    """Stage 20 of the full run declared "<run>/./labels.csv": stage 20 made
    labels.csv (not the last finished stage, C13). A newer stage run of 20
    that does not declare it gives no stale note (N is M); a newer stage run
    of 10 gives a note that names 20 as the maker."""
    full = await full_run(store, "20261025-090000", 9)
    stages = [
        stage.model_copy(update={"outputs": [f"{run_dir(AGENT, full.run_id)}/./labels.csv"]})
        if stage.folder == "20-classify" else stage
        for stage in full.stages
    ]
    full = full.model_copy(update={"stages": stages})
    await store.apply(
        WriteRunState(project="demo", agent=AGENT, run_id=full.run_id, state=full),
        Author(kind="agent_run", id=full.run_id),
    )
    await stage_run(store, "20261025-100000", 10, "20-classify", full, declares=())
    labels = outputs(store)["labels.csv"]
    assert labels.resolved_path == path(full.run_id, "labels.csv") and labels.stale is None
    await stage_run(store, "20261025-110000", 11, "10-extract", None)
    note = outputs(store)["labels.csv"].stale
    assert note is not None and (note.made_by, note.stage) == ("20-classify", "10-extract")


async def test_deleting_t_ends_it_and_a_renamed_stage_does_not_make_it(store):
    full = await full_run(store, "20261025-090000", 9)
    later = await stage_run(store, "20261025-100000", 10, "20-classify", full)
    assert outputs(store)["report.md"].stale is not None
    await store.apply(DeleteRun(project="demo", agent=AGENT, run_id=later.run_id), USER)
    assert outputs(store)["report.md"].stale is None
    # A stage renamed since the run: 20-sort is not in the run's own order.
    renamed = await stage_run(store, "20261025-110000", 11, "20-classify", full, declares=())
    record = renamed.stage_run.model_copy(update={"stage": "20-sort"})
    state = renamed.model_copy(
        update={
            "stages": [renamed.stages[0].model_copy(update={"folder": "20-sort"})],
            "stage_run": record,
        }
    )
    await store.apply(
        WriteRunState(project="demo", agent=AGENT, run_id=state.run_id, state=state),
        Author(kind="agent_run", id=state.run_id),
    )
    assert all(view.stale is None for view in outputs(store).values())


def test_the_stale_sentence_is_exact():
    note = StaleNote(
        stage_run="20261025-100000",
        stage="20-classify",
        made_by="30-report",
        run="20261025-090000",
        since="2026-10-25T10:30:00Z",
        based_on="2026-10-25T09:20:00Z",
    )
    assert stale_sentence(note) == (
        "Stale. Run 20261025-090000 made this file in stage 30-report from the results of "
        "20-classify of 2026-10-25T09:20:00Z. Stage run 20261025-100000 made new results of "
        "20-classify on 2026-10-25T10:30:00Z. To make this file again, run stage 30-report "
        "alone, or run the agent."
    )


# -- Not declared and the project status ------------------------------------------


async def test_not_declared_covers_three_kinds_and_never_lists_the_copies(store):
    full = await full_run(store, "20261025-090000", 9)
    await write_run(
        store,
        full.model_copy(update={"run_id": "20261025-091000", "created_at": at(9, 10)}),
        ["report.md", "agent-scratch.txt"],
    )
    later = await stage_run(
        store, "20261025-100000", 10, "20-classify", full, extra=("stage-scratch.txt",)
    )
    script = RunState(
        run_id="20261025-110000", project="demo", agent=AGENT, kind="script",
        status="finished", created_at=at(11), finished_at=at(11, 1),
    )
    await write_run(store, script, ["made.txt"])
    # A copied file that is not a template name: declared by stage 10 of the
    # source, so it is a copy in the stage run.
    copied = later.stage_run.copied[0].model_copy(
        update={"outputs": [*later.stage_run.copied[0].outputs, path(later.run_id, "items.csv")]}
    )
    state = later.model_copy(
        update={"stage_run": later.stage_run.model_copy(update={"copied": [copied]})}
    )
    author = Author(kind="agent_run", id=later.run_id)
    await store.apply(
        WriteFile(project="demo", path=path(later.run_id, "items.csv"), text="copy"), author
    )
    await store.apply(
        WriteRunState(project="demo", agent=AGENT, run_id=later.run_id, state=state), author
    )
    assert store.get_project("demo").not_declared == [
        path("20261025-091000", "agent-scratch.txt"),
        path(later.run_id, "stage-scratch.txt"),
        path(script.run_id, "made.txt"),
    ]


async def test_not_declared_reads_a_declared_path_in_its_plain_form(store):
    """A file declared as "<run>/./items.csv" is declared: it is shown on its
    stage row, so it is not "Not declared"."""
    run_id = "20261025-090000"
    state = RunState(
        run_id=run_id, project="demo", agent=AGENT, kind="agent", status="finished",
        created_at=at(9), finished_at=at(9, 40),
        stages=[
            StageState(
                folder="10-extract", status="finished", finished_at=at(9, 10),
                outputs=[f"{run_dir(AGENT, run_id)}/./items.csv"],
            )
        ],
    )
    await write_run(store, state, ["items.csv", "scratch.txt"])
    assert store.get_project("demo").not_declared == [path(run_id, "scratch.txt")]


async def test_the_status_of_a_running_stage_run_gives_its_position(store):
    full = await full_run(store, "20261025-090000", 9)
    running = RunState(
        run_id="20261025-100000",
        project="demo",
        agent=AGENT,
        kind="stage",
        status="running",
        created_at=at(10),
        stages=[StageState(folder="20-classify", status="running")],
        stage_run=StageRunRecord(
            stage="20-classify", position=2, total=3, source=full.run_id, copy_done=True
        ),
    )
    await write_run(store, running, [])
    (summary,) = store.list_projects({f"demo/{AGENT}/{running.run_id}"}, set())
    status = summary.status
    assert status.kind == "running" and status.stage == "20-classify"
    assert (status.run_kind, status.stage_index, status.stage_count) == ("stage", 2, 3)
    # Once it ended, the count stays the workflow's, not the one stage.
    ended = running.model_copy(
        update={
            "status": "finished",
            "finished_at": at(10, 40),
            "stages": [StageState(folder="20-classify", status="finished", finished_at=at(10, 30))],
        }
    )
    await store.apply(
        WriteRunState(project="demo", agent=AGENT, run_id=ended.run_id, state=ended),
        Author(kind="agent_run", id=ended.run_id),
    )
    (summary,) = store.list_projects(set(), set())
    assert (summary.status.kind, summary.status.stage_index, summary.status.stage_count) == (
        "finished", None, 3,
    )
