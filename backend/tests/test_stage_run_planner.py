"""The pure stage-run planner: the source rule, the refusals, the warnings
and the copy limits (Pass 8, design §2)."""
from __future__ import annotations

from collections.abc import Sequence

import pytest

from wocai.runtime import stage_run
from wocai.runtime.stage_run import (
    PlannedStage,
    Refusal,
    SourceChoice,
    StageRunPlan,
    check_files,
    choose_source,
    needed_text,
    plan_view,
)
from wocai.store import transfer_format
from wocai.store.runstate import CopiedStage, RunState, StageRunRecord, StageState, run_dir

AGENT = "a"
NEW = "T9"
"""The id of the stage run that is planned."""
WF = ["10-extract", "20-classify", "30-report"]
WF4 = ["10-extract", "20-classify", "30-check", "40-report"]


def t(minute: int) -> str:
    return f"2026-10-25T10:{minute:02d}:00Z"


def p(run_id: str, name: str) -> str:
    return f"{run_dir(AGENT, run_id)}/{name}"


Stage = tuple[str, str | None, Sequence[str]]
"""(folder, finished_at, declared names); no finish time: the stage failed."""
Copied = tuple[str, str, str, Sequence[str]]
"""(folder, made_in, finished_at, names)."""


def run(
    run_id: str,
    *,
    created: str,
    stages: Sequence[Stage] = (),
    kind: str = "agent",
    status: str = "finished",
    stage: str | None = None,
    copied: Sequence[Copied] = (),
    copy_done: bool = True,
    workflow: Sequence[str] = WF,
) -> RunState:
    states = [
        StageState(
            folder=folder,
            status="finished" if finished_at is not None else "failed",
            finished_at=finished_at,
            outputs=[p(run_id, name) for name in names],
        )
        for folder, finished_at, names in stages
    ]
    record = None
    if kind == "stage":
        assert stage is not None
        record = StageRunRecord(
            stage=stage,
            position=list(workflow).index(stage) + 1,
            total=len(workflow),
            source="src",
            copied=[
                CopiedStage(
                    folder=folder, made_in=made_in, finished_at=finished_at,
                    outputs=[p(run_id, name) for name in names],
                )
                for folder, made_in, finished_at, names in copied
            ],
            copy_done=copy_done,
        )
    return RunState(
        run_id=run_id, project="demo", agent=AGENT, kind=kind,  # type: ignore[arg-type]
        status=status, created_at=created, stages=states, stage_run=record,  # type: ignore[arg-type]
    )


def full(run_id: str, created: str, *stages: Stage, status: str = "finished") -> RunState:
    return run(run_id, created=created, stages=stages, status=status)


def choose(stage: str, runs: list[RunState], workflow: Sequence[str] = WF) -> SourceChoice | Refusal:
    return choose_source(agent=AGENT, stage=stage, workflow=list(workflow), runs=runs, run_id=NEW)


def chosen(stage: str, runs: list[RunState], workflow: Sequence[str] = WF) -> SourceChoice:
    choice = choose(stage, runs, workflow)
    assert isinstance(choice, SourceChoice), choice
    return choice


def refused(stage: str, runs: list[RunState], workflow: Sequence[str] = WF) -> Refusal:
    choice = choose(stage, runs, workflow)
    assert isinstance(choice, Refusal), choice
    return choice


def source_id(choice: SourceChoice) -> str:
    assert choice.source is not None
    return choice.source.run_id


@pytest.mark.parametrize(
    ("folders", "text"),
    [
        (["10-extract"], "10-extract"),
        (["10-extract", "20-classify"], "10-extract and 20-classify"),
        (["10-extract", "20-classify", "30-check"], "10-extract to 30-check"),
    ],
)
def test_needed_text_joins_one_two_and_more(folders: list[str], text: str) -> None:
    assert needed_text(folders) == text


def test_the_source_is_the_newest_run_by_the_finish_time_of_the_last_needed_stage() -> None:
    older = full("r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]))
    newer = full("r2", t(10), ("10-extract", t(11), ["pages.json"]), ("20-classify", t(12), ["c.json"]))
    choice = chosen("30-report", [newer, older])
    assert source_id(choice) == "r2"
    assert choice.copied == [
        CopiedStage(folder="10-extract", made_in="r2", finished_at=t(11), outputs=[p(NEW, "pages.json")]),
        CopiedStage(folder="20-classify", made_in="r2", finished_at=t(12), outputs=[p(NEW, "c.json")]),
    ]
    assert choice.sources == [p("r2", "pages.json"), p("r2", "c.json")]
    assert choice.warnings == []


@pytest.mark.parametrize("status", ["failed", "cancelled", "interrupted"])
def test_an_ended_run_that_finished_the_needed_stages_counts(status: str) -> None:
    ended = full(
        "r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]),
        ("30-report", None, []), status=status,
    )
    assert source_id(chosen("30-report", [ended])) == "r1"


def test_live_runs_and_script_runs_are_never_a_source() -> None:
    old = full("r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]))
    live = full(
        "r2", t(10), ("10-extract", t(11), ["pages.json"]), ("20-classify", t(12), ["c.json"]),
        status="running",
    )
    script = run("r3", created=t(20), kind="script")
    choice = chosen("30-report", [old, live, script])
    assert source_id(choice) == "r1"
    assert choice.warnings == []
    assert refused("30-report", [live, script]).code == "upstream_not_produced"


def test_a_stage_run_is_a_source_for_its_copies_and_its_finished_stage_only() -> None:
    r1 = run(
        "r1", created=t(0), workflow=WF4,
        stages=[("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]),
                ("30-check", t(3), ["k.json"])],
    )
    made = run(
        "s1", created=t(10), kind="stage", stage="20-classify", workflow=WF4,
        copied=[("10-extract", "r1", t(1), ["pages.json"])],
        stages=[("20-classify", t(12), ["c.json"])],
    )
    # s1 holds 10 (copied) and 20 (its own), and its 20 is the newest.
    assert source_id(chosen("30-check", [r1, made], WF4)) == "s1"
    # s1 does not hold 30, so a stage run of 40 uses r1.
    assert source_id(chosen("40-report", [r1, made], WF4)) == "r1"

    failed = run(
        "s2", created=t(20), kind="stage", stage="20-classify", status="failed", workflow=WF4,
        copied=[("10-extract", "r1", t(1), ["pages.json"])],
        stages=[("20-classify", None, [])],
    )
    # A stage run whose stage failed holds its copies, not its stage.
    assert source_id(chosen("30-check", [r1, failed], WF4)) == "r1"
    assert source_id(chosen("20-classify", [r1, failed], WF4)) == "s2"

    not_copied = run(
        "s3", created=t(30), kind="stage", stage="20-classify", status="failed", workflow=WF4,
        copied=[("10-extract", "r1", t(1), ["pages.json"])], copy_done=False,
        stages=[("20-classify", None, [])],
    )
    # A copy that did not end gives nothing.
    assert source_id(chosen("20-classify", [r1, not_copied], WF4)) == "r1"


def test_a_resumed_old_run_that_finished_later_wins() -> None:
    resumed = full("r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", t(40), ["c.json"]))
    newer = full("r2", t(10), ("10-extract", t(11), ["pages.json"]), ("20-classify", t(12), ["c.json"]))
    choice = chosen("30-report", [resumed, newer])
    assert source_id(choice) == "r1"
    # r2 has every needed stage, but its 20-classify is older (ruling R6).
    assert choice.warnings == [
        f"Run r2 has newer results of 10-extract (finished {t(11)}). This stage run does not "
        "use them: the 20-classify of run r2 finished before the 20-classify of run r1."
    ]


def test_a_tie_goes_to_the_newest_created_at_then_run_id() -> None:
    stages: list[Stage] = [("10-extract", t(1), ["pages.json"]), ("20-classify", t(20), ["c.json"])]
    first = full("r-a", t(0), *stages)
    later = full("r-b", t(5), *stages)
    assert source_id(chosen("30-report", [later, first])) == "r-b"
    same_a = full("r-a", t(5), *stages)
    same_b = full("r-b", t(5), *stages)
    assert source_id(chosen("30-report", [same_b, same_a])) == "r-b"
    assert source_id(chosen("30-report", [same_a, same_b])) == "r-b"


def test_the_first_stage_has_no_source_and_no_warning() -> None:
    r1 = full("r1", t(0), ("10-extract", t(1), ["pages.json"]))
    choice = chosen("10-extract", [r1])
    assert choice == SourceChoice(source=None, copied=[], sources=[], warnings=[])
    assert chosen("10-extract", []) == choice
    assert check_files(choice, {}, source_id="", owner=lambda path: "") == (0, 0)
    plan = plan_view("10-extract", 1, 3, choice, (0, 0))
    assert plan == StageRunPlan(
        stage="10-extract", position=1, total=3, source=None, stages=[], files=0, bytes=0,
        warnings=[], refusal=None,
    )


def test_a_stage_not_in_the_workflow_gives_not_found() -> None:
    assert refused("25-x", []) == Refusal(code="not_found", message="Agent 'a' has no stage '25-x'")


def test_no_run_with_the_first_needed_stage_gives_r_none() -> None:
    message = (
        "Stage 30-report needs the results of 10-extract and 20-classify. No run has finished "
        "10-extract. Run the agent, or run stage 10-extract first."
    )
    # The agent never ran.
    refusal = refused("30-report", [])
    assert refusal == Refusal(code="upstream_not_produced", message=message)
    # A run failed at 10-extract: the stage exists, so it was not renamed.
    failed = full("r1", t(0), ("10-extract", None, []), status="failed")
    assert refused("30-report", [failed]) == Refusal(code="upstream_not_produced", message=message)
    plan = plan_view("30-report", 3, 3, refusal, None)
    assert plan == StageRunPlan(
        stage="30-report", position=3, total=3, source=None, stages=[], files=0, bytes=0,
        warnings=[], refusal=refusal,
    )


def test_a_partial_line_names_the_stage_to_run_first_and_its_source() -> None:
    older = full("r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", None, []),
                 status="failed")
    newer = full("r2", t(10), ("10-extract", t(11), ["pages.json"]), ("20-classify", None, []),
                 status="failed")
    assert refused("30-report", [older, newer]) == Refusal(
        code="upstream_not_produced",
        message=(
            "Stage 30-report needs the results of 10-extract and 20-classify. No run has "
            "finished all of them. Run stage 20-classify first (it uses run r2 for 10-extract), "
            "or run the agent."
        ),
    )
    two = run(
        "r3", created=t(20), workflow=WF4, status="failed",
        stages=[("10-extract", t(21), ["pages.json"]), ("20-classify", t(22), ["c.json"]),
                ("30-check", None, [])],
    )
    assert refused("40-report", [older, two], WF4).message == (
        "Stage 40-report needs the results of 10-extract to 30-check. No run has finished all "
        "of them. Run stage 30-check first (it uses run r3 for 10-extract and 20-classify), or "
        "run the agent."
    )


def test_a_renamed_stage_adds_the_renamed_sentence() -> None:
    renamed_first = full("r1", t(0), ("10-pages", t(1), ["pages.json"]), ("20-classify", t(2), []))
    assert refused("30-report", [renamed_first]).message == (
        "Stage 30-report needs the results of 10-extract and 20-classify. No run has finished "
        "10-extract. Run the agent, or run stage 10-extract first. A stage that was renamed or "
        "moved counts as a new stage."
    )
    renamed_next = full("r2", t(10), ("10-extract", t(11), ["pages.json"]), ("20-sort", t(12), []))
    assert refused("30-report", [renamed_next]).message == (
        "Stage 30-report needs the results of 10-extract and 20-classify. No run has finished "
        "all of them. Run stage 20-classify first (it uses run r2 for 10-extract), or run the "
        "agent. A stage that was renamed or moved counts as a new stage."
    )
    # A copied stage of that name counts as a stage that existed.
    copied = run(
        "s1", created=t(20), kind="stage", stage="30-report", status="failed",
        copied=[("10-extract", "r9", t(1), []), ("20-classify", "r9", t(2), [])],
        copy_done=False, stages=[("30-report", None, [])],
    )
    assert refused("30-report", [renamed_next, copied]).message.endswith(
        "or run the agent."
    )


def test_a_newer_result_that_no_run_carries_forward_warns() -> None:
    source = run(
        "r1", created=t(0), workflow=WF4,
        stages=[("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]),
                ("30-check", t(3), ["k.json"])],
    )
    newer_10 = run(
        "r2", created=t(10), workflow=WF4, status="failed",
        stages=[("10-extract", t(11), ["pages.json"]), ("20-classify", None, [])],
    )
    newest = run(
        "r3", created=t(20), workflow=WF4, status="failed",
        stages=[("10-extract", t(21), ["pages.json"]), ("20-classify", t(22), ["c.json"]),
                ("30-check", None, [])],
    )
    choice = chosen("40-report", [source, newer_10, newest], WF4)
    assert source_id(choice) == "r1"
    assert choice.warnings == [
        f"Run r3 has newer results of 10-extract (finished {t(21)}). This stage run does not "
        "use them: no run has the stages after them, up to 30-check. To use them, run the "
        "stages 20-classify to 30-check one at a time first, then this stage.",
        f"Run r3 has newer results of 20-classify (finished {t(22)}). This stage run does not "
        "use them: no run has the stages after them, up to 30-check. To use them, run stage "
        "30-check first, then this stage.",
    ]


def test_a_newer_result_of_the_last_needed_stage_in_a_run_without_the_earlier_ones_warns() -> None:
    source = full("r1", t(0), ("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]))
    # r2 ran before 10-extract was in the workflow (an old name), so it does
    # not hold every needed stage, but it holds a newer 20-classify.
    old_flow = full("r2", t(10), ("10-pages", t(11), ["pages.json"]), ("20-classify", t(12), ["c.json"]))
    choice = chosen("30-report", [source, old_flow])
    assert source_id(choice) == "r1"
    assert choice.warnings == [
        f"Run r2 has newer results of 20-classify (finished {t(12)}). This stage run does not "
        "use them: run r2 does not have the results of all the stages before 20-classify."
    ]


def test_a_needed_stage_with_no_declared_file_warns() -> None:
    source = full("r1", t(0), ("10-extract", t(1), []), ("20-classify", t(2), ["c.json"]))
    choice = chosen("30-report", [source])
    assert choice.warnings == [
        "Stage 10-extract declared no result in run r1, so nothing of it was copied. If this "
        "stage needs a file of it, run stage 10-extract again and declare the file in "
        "finish_stage."
    ]
    assert choice.copied[0] == CopiedStage(
        folder="10-extract", made_in="r1", finished_at=t(1), outputs=[]
    )
    assert choice.sources == [p("r1", "c.json")]


def test_a_declared_run_record_is_left_out_with_a_warning() -> None:
    source = full(
        "r1", t(0),
        ("10-extract", t(1), ["run.json", "pages.json", "sub/run.json"]),
        ("20-classify", t(2), ["RUN.LOG", "Run-Report.md", "c.json"]),
    )
    choice = chosen("30-report", [source])
    assert choice.warnings == [
        f"Run r1 declared {p('r1', 'run.json')} for stage 10-extract. It is a record of that "
        "run, so it was not copied.",
        f"Run r1 declared {p('r1', 'RUN.LOG')} for stage 20-classify. It is a record of that "
        "run, so it was not copied.",
        f"Run r1 declared {p('r1', 'Run-Report.md')} for stage 20-classify. It is a record of "
        "that run, so it was not copied.",
    ]
    assert choice.sources == [p("r1", "pages.json"), p("r1", "sub/run.json"), p("r1", "c.json")]
    assert [c.outputs for c in choice.copied] == [
        [p(NEW, "pages.json"), p(NEW, "sub/run.json")],
        [p(NEW, "c.json")],
    ]


def test_a_declared_path_is_read_by_its_parts() -> None:
    folder = run_dir(AGENT, "r1")
    source = full("r1", t(0), ("10-extract", t(1), []), ("20-classify", t(2), []))
    source.stages[0].outputs = [
        f"{folder}/./run.json",
        f"{folder}//RUN.LOG",
        f"{folder}/x.json",
        f"{folder}/./x.json",
        f"{folder}/sub//y.json",
    ]
    source.stages[1].outputs = [
        f"{folder}/../r2/x.json",
        "agents/a/runs/r2/z.json",
        f"{folder}",
        "files/notes.md",
    ]
    choice = chosen("30-report", [source])
    assert choice.warnings == [
        f"Run r1 declared {folder}/./run.json for stage 10-extract. It is a record of that run, "
        "so it was not copied.",
        f"Run r1 declared {folder}//RUN.LOG for stage 10-extract. It is a record of that run, "
        "so it was not copied.",
        f"Run r1 declared {folder}/../r2/x.json for stage 20-classify. The app cannot use this "
        "path, so it was not copied.",
        "Run r1 declared agents/a/runs/r2/z.json for stage 20-classify. It is not a file in the "
        "folder of that run, so it was not copied.",
        f"Run r1 declared {folder} for stage 20-classify. It is not a file in the folder of that "
        "run, so it was not copied.",
        "Run r1 declared files/notes.md for stage 20-classify. It is not a file in the folder of "
        "that run, so it was not copied.",
    ]
    # x.json and ./x.json are one file: one source, one target.
    assert choice.sources == [f"{folder}/x.json", f"{folder}/sub/y.json"]
    assert choice.copied[0].outputs == [p(NEW, "x.json"), p(NEW, "sub/y.json")]
    assert choice.copied[1].outputs == []


def test_an_unusable_declared_path_is_named_in_a_printable_form() -> None:
    folder = run_dir(AGENT, "r1")
    source = full("r1", t(0), ("10-extract", t(1), []), ("20-classify", t(2), ["c.json"]))
    source.stages[0].outputs = [f"{folder}/bad\nname.json", f"{folder}/" + "n" * 300]
    choice = chosen("30-report", [source])
    assert choice.warnings[0] == (
        f"Run r1 declared {folder}/bad\\x0aname.json for stage 10-extract. The app cannot use "
        "this path, so it was not copied."
    )
    long_name = (f"{folder}/" + "n" * 300)[:200] + "…"
    assert choice.warnings[1] == (
        f"Run r1 declared {long_name} for stage 10-extract. The app cannot use this path, so it "
        "was not copied."
    )
    assert choice.sources == [p("r1", "c.json")]


def test_a_chain_keeps_the_run_where_the_work_was_made() -> None:
    made = run(
        "s1", created=t(10), kind="stage", stage="20-classify",
        copied=[("10-extract", "r0", t(1), ["pages.json"])],
        stages=[("20-classify", t(12), ["c.json"])],
    )
    choice = chosen("30-report", [made])
    assert source_id(choice) == "s1"
    assert choice.copied == [
        CopiedStage(folder="10-extract", made_in="r0", finished_at=t(1), outputs=[p(NEW, "pages.json")]),
        CopiedStage(folder="20-classify", made_in="s1", finished_at=t(12), outputs=[p(NEW, "c.json")]),
    ]
    # The files themselves come from the source folder, where s1 copied them.
    assert choice.sources == [p("s1", "pages.json"), p("s1", "c.json")]
    plan = plan_view("30-report", 3, 3, choice, (2, 300))
    assert plan.stages == [
        PlannedStage(folder="10-extract", made_in="r0", finished_at=t(1), files=1),
        PlannedStage(folder="20-classify", made_in="s1", finished_at=t(12), files=1),
    ]
    assert (plan.source, plan.files, plan.bytes, plan.refusal) == ("s1", 2, 300, None)


def test_a_plan_of_a_source_choice_needs_the_totals() -> None:
    choice = chosen("10-extract", [])
    with pytest.raises(ValueError, match="totals"):
        plan_view("10-extract", 1, 3, choice, None)


def test_a_path_declared_by_two_stages_is_copied_once() -> None:
    source = full(
        "r1", t(0), ("10-extract", t(1), ["x.json"]), ("20-classify", t(2), ["x.json", "y.json"])
    )
    choice = chosen("30-report", [source])
    assert choice.sources == [p("r1", "x.json"), p("r1", "y.json")]
    assert [c.outputs for c in choice.copied] == [
        [p(NEW, "x.json")], [p(NEW, "x.json"), p(NEW, "y.json")]
    ]
    sizes = {p("r1", "x.json"): 10, p("r1", "y.json"): 5}
    assert check_files(choice, sizes, source_id="r1", owner=lambda path: "10-extract") == (2, 15)


def test_a_gone_file_gives_r_gone_and_the_limits_give_copy_too_large(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert stage_run.STAGE_COPY_FILE_MAX_BYTES == transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES
    assert stage_run.STAGE_COPY_TOTAL_MAX_BYTES == transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES
    source = full("r1", t(0), ("10-extract", t(1), ["x.json"]), ("20-classify", t(2), ["y.json"]))
    choice = chosen("30-report", [source])
    owners = {p("r1", "x.json"): "10-extract", p("r1", "y.json"): "20-classify"}

    gone = check_files(
        choice, {p("r1", "x.json"): 1, p("r1", "y.json"): None}, source_id="r1",
        owner=owners.__getitem__,
    )
    assert gone == Refusal(
        code="upstream_not_produced",
        message=(
            f"Run r1 declared {p('r1', 'y.json')} for stage 20-classify, but the file is gone or "
            "is not a regular file. Run stage 20-classify again, or delete run r1."
        ),
    )
    # A size that the store did not give counts as gone too.
    missing = check_files(choice, {p("r1", "x.json"): 1}, source_id="r1", owner=owners.__getitem__)
    assert isinstance(missing, Refusal) and missing.code == "upstream_not_produced"

    monkeypatch.setattr(stage_run, "STAGE_COPY_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(stage_run, "STAGE_COPY_TOTAL_MAX_BYTES", 150)
    at_limits = {p("r1", "x.json"): 100, p("r1", "y.json"): 50}
    assert check_files(choice, at_limits, source_id="r1", owner=owners.__getitem__) == (2, 150)
    too_big = check_files(
        choice, {p("r1", "x.json"): 101, p("r1", "y.json"): 1}, source_id="r1",
        owner=owners.__getitem__,
    )
    assert too_big == Refusal(
        code="copy_too_large",
        message=(
            f"{p('r1', 'x.json')} is 101 B, more than 256 MiB, the limit for one copied file. "
            "Run the agent instead."
        ),
    )
    too_much = check_files(
        choice, {p("r1", "x.json"): 100, p("r1", "y.json"): 100}, source_id="r1",
        owner=owners.__getitem__,
    )
    assert too_much == Refusal(
        code="copy_too_large",
        message="The results to copy are 200 B, more than 1 GiB. Run the agent instead.",
    )
    plan = plan_view("30-report", 3, 3, choice, too_much)
    assert (plan.source, plan.refusal, plan.files, plan.bytes) == ("r1", too_much, 0, 0)
    assert len(plan.stages) == 2


def test_same_inputs_give_the_same_plan() -> None:
    runs = [
        run(
            "r1", created=t(0), workflow=WF4,
            stages=[("10-extract", t(1), ["pages.json"]), ("20-classify", t(2), ["c.json"]),
                    ("30-check", t(3), ["k.json"])],
        ),
        run(
            "r2", created=t(10), workflow=WF4, status="failed",
            stages=[("10-extract", t(11), ["pages.json"]), ("20-classify", None, [])],
        ),
        run(
            "s1", created=t(20), kind="stage", stage="20-classify", workflow=WF4,
            copied=[("10-extract", "r1", t(1), [])], stages=[("20-classify", t(22), ["c.json"])],
        ),
    ]

    def plan(order: list[RunState]) -> StageRunPlan:
        choice = chosen("40-report", order, WF4)
        sizes = dict.fromkeys(choice.sources, 7)
        totals = check_files(choice, sizes, source_id=source_id(choice), owner=lambda path: "")
        return plan_view("40-report", 4, 4, choice, totals)

    first = plan(runs)
    assert plan(runs) == first
    assert plan(list(reversed(runs))) == first
    assert first.source == "r1"
    assert first.files == 3 and first.bytes == 21
