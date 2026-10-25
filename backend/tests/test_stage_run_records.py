"""The run kind `stage`, its record and the pure helpers on a run state (Pass 8)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from wocai.store.runstate import (
    CopiedStage,
    RunState,
    StageRunRecord,
    StageState,
    declared_paths,
    holds,
    made_at,
    made_files,
    maker_of,
    plain_path,
    results_of,
    run_dir,
    source_path,
    stage_order,
    stage_position,
)
from wocai.store.paths import PathError
from wocai.store.sizes import files_text, size_text

NOW = "2026-10-25T10:00:00Z"


def _agent_run(stages: list[StageState], status: str = "finished") -> RunState:
    return RunState(
        run_id="r1", project="demo", agent="a", kind="agent", created_at=NOW,
        status=status, stages=stages,
    )


def _record(copied: list[CopiedStage] | None = None, copy_done: bool = True) -> StageRunRecord:
    return StageRunRecord(
        stage="30-c", position=3, total=4, source="r0", copied=copied or [], copy_done=copy_done
    )


def _stage_run(
    stages: list[StageState], copied: list[CopiedStage] | None = None,
    status: str = "finished", copy_done: bool = True,
) -> RunState:
    return RunState(
        run_id="r2", project="demo", agent="a", kind="stage", created_at=NOW,
        status=status, stages=stages, stage_run=_record(copied, copy_done),
    )


def _stage(folder: str, status: str = "finished", outputs: list[str] | None = None,
           finished_at: str | None = None) -> StageState:
    return StageState(
        folder=folder, status=status, outputs=outputs or [], finished_at=finished_at  # type: ignore[arg-type]
    )


def test_a_stage_run_needs_its_record_and_only_a_stage_run_has_one() -> None:
    with pytest.raises(ValidationError, match="stage_run is set exactly when kind is 'stage'"):
        RunState(run_id="r", project="p", agent="a", kind="stage", created_at=NOW)
    with pytest.raises(ValidationError, match="stage_run is set exactly when kind is 'stage'"):
        RunState(
            run_id="r", project="p", agent="a", kind="agent", created_at=NOW,
            stage_run=_record(),
        )
    assert _stage_run([]).stage_run is not None
    assert _agent_run([]).stage_run is None


def test_an_agent_run_holds_a_finished_stage_and_a_live_run_holds_nothing() -> None:
    state = _agent_run([_stage("10-a"), _stage("20-b", "failed")])
    assert holds(state, "10-a")
    assert not holds(state, "20-b")
    assert not holds(state, "30-c")
    for live in ("running", "pending"):
        assert not holds(_agent_run([_stage("10-a")], status=live), "10-a")


def test_a_stage_run_holds_its_copies_after_the_copy_and_its_stage_only_when_it_finished() -> None:
    copied = [CopiedStage(folder="10-a", made_in="r0", finished_at=NOW, outputs=[])]
    done = _stage_run([_stage("30-c", "failed")], copied)
    assert holds(done, "10-a")
    assert not holds(done, "30-c")
    assert holds(_stage_run([_stage("30-c")], copied), "30-c")
    half = _stage_run([], copied, status="failed", copy_done=False)
    assert not holds(half, "10-a")
    assert not holds(_stage_run([_stage("30-c")], copied, status="running"), "30-c")


def test_a_script_run_holds_nothing() -> None:
    state = RunState(
        run_id="r3", project="demo", agent="a", kind="script", created_at=NOW,
        status="finished", stages=[_stage("10-a")],
    )
    assert not holds(state, "10-a")
    assert made_files(state) == set()


def test_made_at_of_a_copied_stage_is_the_time_it_finished_where_it_was_made() -> None:
    copied = [CopiedStage(
        folder="10-a", made_in="r0", finished_at="2026-10-20T08:00:00Z",
        outputs=["agents/a/runs/r2/x.md"],
    )]
    state = _stage_run([_stage("30-c", finished_at="2026-10-25T09:00:00Z")], copied)
    assert made_at(state, "10-a") == "2026-10-20T08:00:00Z"
    assert made_at(state, "30-c") == "2026-10-25T09:00:00Z"
    assert made_at(state, "20-b") is None
    assert results_of(state, "10-a") == ["agents/a/runs/r2/x.md"]
    assert results_of(state, "20-b") is None
    failed = _stage_run([_stage("30-c", "failed")], copied)
    assert made_at(failed, "30-c") is None
    assert results_of(failed, "30-c") is None


def test_made_files_of_a_failed_stage_run_is_empty_and_of_a_finished_one_is_its_stage_outputs() -> None:
    copied = [CopiedStage(
        folder="10-a", made_in="r0", finished_at=NOW, outputs=["agents/a/runs/r2/old.md"]
    )]
    own = ["agents/a/runs/r2/new.md"]
    assert made_files(_stage_run([_stage("30-c", "failed", own)], copied)) == set()
    assert made_files(_stage_run([_stage("30-c", "finished", own)], copied)) == set(own)
    agent = _agent_run([_stage("10-a", outputs=["p/1"]), _stage("20-b", "failed", ["p/2"])])
    assert made_files(agent) == {"p/1", "p/2"}


def test_made_files_of_a_stage_run_with_no_record_fails_loudly() -> None:
    """The validator makes this state impossible; a state made around it
    (model_construct) gets a clear error, not an assert."""
    broken = _stage_run([_stage("30-c")]).model_copy(update={"stage_run": None})
    with pytest.raises(ValueError, match="Run r2 is a stage run with no stage_run record"):
        made_files(broken)


def test_maker_is_the_last_declaring_stage_else_the_last_finished_stage() -> None:
    state = _agent_run([
        _stage("10-a", outputs=["p/x"]), _stage("20-b", outputs=["p/x", "p/y"]),
        _stage("30-c"), _stage("40-d", "failed"),
    ])
    assert maker_of(state, "p/x") == "20-b"
    assert maker_of(state, "p/y") == "20-b"
    assert maker_of(state, "p/none") == "30-c"
    assert maker_of(_agent_run([_stage("10-a", "failed")]), "p/none") is None
    assert maker_of(_stage_run([_stage("30-c")]), "anything") == "30-c"


def test_a_declared_path_is_read_in_its_plain_form() -> None:
    """finish_stage keeps a path as the model wrote it ("./", "//"). There is
    one comparison rule: the plain form."""
    assert plain_path("agents/a/runs/r1/./x") == "agents/a/runs/r1/x"
    assert plain_path("agents/a/runs/r1//sub/x") == "agents/a/runs/r1/sub/x"
    state = _agent_run(
        [_stage("10-a", outputs=["p/./x"]), _stage("20-b", outputs=["p//y"]), _stage("30-c")]
    )
    assert maker_of(state, "p/x") == "10-a"
    assert maker_of(state, "p/y") == "20-b"


def test_declared_paths_include_the_copies() -> None:
    copied = [
        CopiedStage(folder="10-a", made_in="r0", finished_at=NOW, outputs=["c/1"]),
        CopiedStage(folder="20-b", made_in="r0", finished_at=NOW, outputs=["c/2"]),
    ]
    state = _stage_run([_stage("30-c", outputs=["o/3"])], copied)
    assert declared_paths(state) == {"c/1", "c/2", "o/3"}
    assert stage_order(state) == ["10-a", "20-b", "30-c"]
    assert stage_order(_agent_run([_stage("10-a"), _stage("20-b")])) == ["10-a", "20-b"]


def test_stage_position_of_a_stage_run_comes_from_its_record() -> None:
    assert stage_position(_stage_run([_stage("30-c")]), 0) == (3, 4)
    agent = _agent_run([_stage("10-a"), _stage("20-b"), _stage("30-c")])
    assert stage_position(agent, 1) == (2, 3)


def test_source_path_swaps_the_run_folder_only() -> None:
    path = f"{run_dir('a', 'r2')}/r1/sub/r2.md"
    assert source_path("a", "r0", "r2", path) == f"{run_dir('a', 'r0')}/r1/sub/r2.md"


@pytest.mark.parametrize(
    "path",
    [
        f"{run_dir('old', 'r2')}/pages.json",  # the agent got a new name after the run
        f"{run_dir('a', 'r22')}/pages.json",  # the same start, another run
        run_dir("a", "r2"),  # the folder itself
    ],
)
def test_source_path_refuses_a_path_that_is_not_in_the_run_folder(path: str) -> None:
    with pytest.raises(PathError) as refused:
        source_path("a", "r0", "r2", path)
    assert (refused.value.code, refused.value.message) == (
        "name_conflict",
        f"Run r2 records {path} as a copied file, but the path is not in the folder of the "
        f"run, {run_dir('a', 'r2')}/. This can occur when the agent got a new name after the "
        "run. Start a new stage run.",
    )


@pytest.mark.parametrize(
    ("n", "text"),
    [
        (0, "0 B"), (812, "812 B"), (1023, "1023 B"), (1024, "1.0 KB"), (1280, "1.3 KB"),
        (2048, "2.0 KB"), (10 * 1024, "10 KB"), (10752, "11 KB"), (13_002_342, "12 MB"),
        (9_437_184, "9.0 MB"), (14 * 2**20, "14 MB"), (3 * 2**30, "3.0 GB"), (5000 * 2**30, "5000 GB"),
    ],
)
def test_size_text_mirrors_the_frontend(n: int, text: str) -> None:
    assert size_text(n) == text


@pytest.mark.parametrize(
    ("n", "text"), [(0, "no files"), (1, "1 file"), (2, "2 files"), (52, "52 files")]
)
def test_files_text_gives_one_file_and_more_files(n: int, text: str) -> None:
    assert files_text(n) == text
