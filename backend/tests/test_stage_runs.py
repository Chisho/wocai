"""Pass 8 (design §8, the integration cases 1–9, 11 and 12, Review Focus 2
and 4): a stage run runs one stage of the workflow, from the results of the
earlier stages copied in from the newest run that holds them.

The world is `tests.phase_harness`: the app built the production way, the
real store, run manager and Copilot runner. Each stage attempt is the fake
Copilot, so no test here spends a Copilot request. The run manager's clock
is a counter that moves one second at each read, so each finish time is
after the one before it (the source rule and the stale rule compare them).
"""

from __future__ import annotations

import asyncio
import errno
import itertools
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

import pytest

from tests.copilot_helpers import fail_stage, finish_stage, shell, write
from tests.phase_harness import agent_stages, make_world, settle
from wocai.assistant.tools import AssistantToolset, run_summary
from wocai.runtime import runs as runs_module
from wocai.runtime import stage_run as planner
from wocai.runtime.runs import RunManager
from wocai.runtime.stage_run import Refusal
from wocai.store import confined
from wocai.store.canvas import Position, output_id
from wocai.store.commands import (
    Author,
    Connect,
    CreateAgent,
    CreateRunFolder,
    CreateStage,
    DeleteRun,
    RenameAgent,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.runstate import StageState
from wocai.store.outputs import stale_sentence
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, run_dir
from wocai.store.sizes import size_text
from wocai.store.store import NodeView
from wocai.tooltypes import ToolCall

USER = Author()
P = "demo"
A = "a"
MODEL = "fake-agent"
MADE_BY = {
    "10-extract": "pages.json",
    "20-classify": "labels.csv",
    "30-report": "report.md",
    "40-summary": "summary.md",
}
STAGE_LINE = (
    "This is a stage run: only this stage runs, and the later stages do not run in this run."
)
HELLO = f"agents/{A}/workspace/hello.py"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    start = datetime(2026, 10, 25, 10, 0, 0, tzinfo=timezone.utc)
    ticks = itertools.count(1)
    monkeypatch.setattr(
        runs_module,
        "_now",
        lambda: (start + timedelta(seconds=next(ticks))).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


class World(NamedTuple):
    app: object
    store: object
    runs: RunManager
    tmp_path: Path
    project: Path


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for _http, app, _adapters, root in make_world(tmp_path, monkeypatch, P):
        store = app.state.store
        await store.apply(CreateAgent(project=P, name=A, position=Position(x=0, y=0)), USER)
        for name in ("extract", "classify", "report"):
            await store.apply(CreateStage(project=P, agent=A, name=name), USER)
        await store.apply(
            UpdateAgentSettings(
                project=P,
                agent=A,
                model=MODEL,
                outputs=[{"name": name} for name in ("pages.json", "labels.csv", "report.md")],
            ),
            USER,
        )
        yield World(app, store, app.state.runs, root, root / "projects" / P)
        # A failed test can leave a gated run waiting: stop it, then wait.
        await app.state.runs.stop(timeout_s=5)
        await settle(app)


# -- the fake agent ----------------------------------------------------


def work(stage: str) -> list[dict]:
    """One stage attempt: write the stage's file, then finish and declare it."""
    name = MADE_BY[stage]
    return [
        write("{run_dir}/" + name, "{stage} of {run_id}\n"),
        *finish_stage("{run_dir}/" + name, report=f"Wrote {name}."),
    ]


def held(stage: str) -> list[dict]:
    """`work`, only after the test calls `release` for the stage."""
    return [{"wait_for": "{prompt_dir}/release"}, *work(stage)]


def release(w: World, run_id: str, stage: str, agent: str = A) -> None:
    (w.project / run_dir(agent, run_id) / stage / "release").write_text("go", encoding="utf-8")


def failing() -> list[dict]:
    return fail_stage("tried", "needed")


def prompted(w: World, run_id: str, agent: str = A) -> list[str]:
    """The stage folders of the run that hold a prompt: the stages that
    Copilot started in this run."""
    folder = w.project / run_dir(agent, run_id)
    return sorted(entry.parent.name for entry in folder.glob("*/prompt.md"))


def prompt(w: World, run_id: str, stage: str, name: str = "prompt.md", agent: str = A) -> str:
    return text(w, f"{run_dir(agent, run_id)}/{stage}/{name}")


def absolute(w: World, relpath: str) -> str:
    return str(w.project / relpath)


# -- helpers -----------------------------------------------------------


async def full_run(w: World, runs: list[list[dict]] | None = None) -> RunState:
    agent_stages(w.tmp_path, *(runs or [work(stage) for stage in w.store.stage_folders(P, A)]))
    started = await w.runs.start(P, A, USER)
    await settle(w.app)
    return w.store.read_run(P, A, started.run_id, live=set())


async def stage_run(w: World, stage: str, runs: list[list[dict]] | None = None, agent: str = A) -> RunState:
    agent_stages(w.tmp_path, *(runs if runs is not None else [work(stage)]))
    started = await w.runs.start_stage(P, agent, stage, USER)
    await settle(w.app)
    return w.store.read_run(P, agent, started.run_id, live=set())


def outputs(w: World) -> dict[str, NodeView]:
    return {
        node.label: node
        for node in w.store.get_project(P).canvas.nodes
        if node.type == "output" and node.path == f"agents/{A}/agent.json"
    }


def text(w: World, relpath: str) -> str:
    return w.store.read_file(P, relpath).text


def report(w: World, run_id: str, agent: str = A) -> str:
    return text(w, f"{run_dir(agent, run_id)}/run-report.md")


def run_log(w: World, run_id: str, agent: str = A) -> str:
    return text(w, f"{run_dir(agent, run_id)}/run.log")


def run_folders(w: World, agent: str = A) -> list[str]:
    runs = w.project / "agents" / agent / "runs"
    return sorted(entry.name for entry in runs.iterdir()) if runs.is_dir() else []


def copy_entries(w: World, run_id: str) -> list:
    return [
        entry
        for entry in w.store.history(P).entries
        if entry.command == "CopyRunFiles" and entry.author.id == run_id
    ]


async def until(predicate, timeout: float = 5.0) -> None:
    """Poll for a positive signal; fail when it does not come."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        assert loop.time() < deadline, "the signal did not come"
        await asyncio.sleep(0.005)


def cancel_asked(w: World, run_id: str) -> bool:
    """The task of the run has a cancel. The task gets it at its next step,
    also when the copy ends first: the test can then let the copy go."""
    return w.runs._inner[f"{P}/{A}/{run_id}"].cancelling() > 0


def assert_nothing_held(w: World) -> None:
    assert w.runs.busy(P) is None
    assert w.runs.held_run_keys() == set()
    assert w.runs._starting == set()
    w.runs.assert_no_live_run(P, A)


# -- design 1 ----------------------------------------------------------


async def test_a_stage_run_of_20_after_a_full_run(world):
    full = await full_run(world)
    t = await stage_run(world, "20-classify")
    R, T = full.run_id, t.run_id

    assert t.status == "finished" and t.kind == "stage"
    assert prompted(world, T) == ["20-classify"]
    told = prompt(world, T, "20-classify")
    assert (
        f"{STAGE_LINE} The results of the earlier stages were copied from run {R} into your "
        "run folder."
    ) in told
    assert (
        f"### Made by the earlier stages (copied from run {R})\n\n"
        f"- {absolute(world, run_dir(A, T) + '/pages.json')}"
    ) in told
    # The rules and the soul are the ones of stage 20 in the full run.
    assert told.split("## Your folders")[0] == prompt(world, R, "20-classify").split("## Your folders")[0]

    record = t.stage_run
    assert (record.stage, record.position, record.total, record.source) == (
        "20-classify", 2, 3, R,
    )
    assert [(c.folder, c.made_in, c.outputs) for c in record.copied] == [
        ("10-extract", R, [f"{run_dir(A, T)}/pages.json"])
    ]
    assert record.copied[0].finished_at == full.stages[0].finished_at
    assert [s.folder for s in t.stages] == ["20-classify"]

    copied = text(world, f"{run_dir(A, T)}/pages.json")
    assert copied == text(world, f"{run_dir(A, R)}/pages.json") == f"10-extract of {R}\n"
    size = len(copied.encode())
    assert record.copy_done and (record.copied_files, record.copied_bytes) == (1, size)
    assert len(copy_entries(world, T)) == 1

    header = report(world, T)
    assert header.startswith(f"# Stage run {T}\n\nAgent: {A}. Copilot model: {MODEL}. Started: ")
    assert f"Source run: {R}, the newest run in which 10-extract finished.\n" in header
    assert f"Copied into this folder (1 file, {size_text(size)}):\n" in header
    assert f"  {run_dir(A, T)}/pages.json (from {run_dir(A, R)}/pages.json)\n" in header
    assert "## Stage 20 — " in header and "## Stage 10" not in header
    assert f"[copy] 1 file, {size_text(size)} from run {R} (10-extract)\n" in run_log(world, T)

    out = outputs(world)
    assert out["labels.csv"].resolved_path == f"{run_dir(A, T)}/labels.csv"
    assert out["labels.csv"].stale is None
    assert out["pages.json"].resolved_path == f"{run_dir(A, R)}/pages.json"
    assert out["pages.json"].stale is None
    assert out["report.md"].resolved_path == f"{run_dir(A, R)}/report.md"
    stale = out["report.md"].stale
    assert stale is not None and (stale.stage_run, stale.stage, stale.made_by, stale.run) == (
        T, "20-classify", "30-report", R,
    )


# -- design 2 ----------------------------------------------------------


async def test_a_chain_of_stage_runs_and_a_four_stage_warning(world):
    await world.store.apply(CreateStage(project=P, agent=A, name="summary"), USER)
    full = await full_run(world)
    t20 = await stage_run(world, "20-classify")

    t40 = await stage_run(world, "40-summary")
    assert t40.stage_run.source == full.run_id
    warning = (
        f"Run {t20.run_id} has newer results of 20-classify (finished "
        f"{t20.stages[0].finished_at}). This stage run does not use them: no run has the "
        "stages after them, up to 30-report. To use them, run stage 30-report first, then "
        "this stage."
    )
    assert t40.stage_run.warnings == [warning]
    assert f"\nWarning: {warning}\n" in report(world, t40.run_id)
    assert f"[warn] {warning}\n" in run_log(world, t40.run_id)
    assert outputs(world)["report.md"].stale.stage_run == t20.run_id

    t30 = await stage_run(world, "30-report")
    assert t30.stage_run.source == t20.run_id
    assert [(c.folder, c.made_in) for c in t30.stage_run.copied] == [
        ("10-extract", full.run_id),
        ("20-classify", t20.run_id),
    ]
    assert t30.stage_run.warnings == []
    folder = run_dir(A, t30.run_id)
    assert text(world, f"{folder}/pages.json") == f"10-extract of {full.run_id}\n"
    assert text(world, f"{folder}/labels.csv") == f"20-classify of {t20.run_id}\n"
    report_md = outputs(world)["report.md"]
    assert report_md.resolved_path == f"{folder}/report.md" and report_md.stale is None


# -- design 3 ----------------------------------------------------------


async def test_a_run_that_failed_at_20_is_the_source_of_a_stage_run_of_20(world):
    await full_run(world)
    failed = await full_run(world, [work("10-extract"), failing()])
    assert failed.status == "failed" and failed.stages[1].status == "failed"

    t = await stage_run(world, "20-classify")
    assert t.status == "finished" and t.stage_run.source == failed.run_id
    assert t.stage_run.warnings == []
    assert text(world, f"{run_dir(A, t.run_id)}/pages.json") == f"10-extract of {failed.run_id}\n"


# -- design 4 ----------------------------------------------------------


async def test_no_source_refuses_and_leaves_no_run_folder(world):
    message = (
        "Stage 20-classify needs the results of 10-extract. No run has finished 10-extract. "
        "Run the agent, or run stage 10-extract first."
    )
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert (refused.value.code, refused.value.message) == ("upstream_not_produced", message)
    assert run_folders(world) == [] and world.store.list_runs(P, A) == []
    assert_nothing_held(world)

    plan = world.runs.plan_stage(P, A, "20-classify")
    assert plan.refusal == Refusal(code="upstream_not_produced", message=message)
    assert (plan.position, plan.total) == (2, 3)

    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "25-x", USER)
    assert (refused.value.code, refused.value.message) == (
        "not_found", "Agent 'a' has no stage '25-x'",
    )
    assert world.runs.plan_stage(P, A, "25-x").refusal == Refusal(
        code="not_found", message="Agent 'a' has no stage '25-x'"
    )
    assert run_folders(world) == []
    with pytest.raises(PathError) as missing:
        world.runs.plan_stage("nowhere", A, "20-classify")
    assert missing.value.code == "project_not_found"


# -- design 5 ----------------------------------------------------------


async def test_live_runs_refuse_both_ways_and_a_script_run_beside_it_is_accepted(world):
    await full_run(world)
    agent_stages(world.tmp_path, held("10-extract"), work("20-classify"), work("30-report"))
    live = await world.runs.start(P, A, USER)
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert refused.value.code == "run_in_progress"
    assert world.runs.plan_stage(P, A, "20-classify").refusal.code == "run_in_progress"
    await until(lambda: (world.project / run_dir(A, live.run_id) / "10-extract/prompt.md").exists(), 30)
    release(world, live.run_id, "10-extract")
    await settle(world.app)
    assert world.store.read_run(P, A, live.run_id, live=set()).status == "finished"

    agent_stages(world.tmp_path, held("20-classify"))
    t = await world.runs.start_stage(P, A, "20-classify", USER)
    assert world.runs.active_run_for(P, A) == t.run_id
    with pytest.raises(PathError) as refused:
        await world.runs.start(P, A, USER)
    assert refused.value.code == "run_in_progress"
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "30-report", USER)
    assert refused.value.code == "run_in_progress"

    await world.store.apply(WriteFile(project=P, path=HELLO, text="print('hi')\n"), USER)
    script = await world.runs.start_script(P, A, HELLO, [], USER)
    done = await world.runs.wait(P, A, script.run_id, timeout_s=60)
    assert done.status == "finished" and done.kind == "script"
    assert world.runs.active_run_for(P, A) == t.run_id
    await until(lambda: (world.project / run_dir(A, t.run_id) / "20-classify/prompt.md").exists(), 30)
    release(world, t.run_id, "20-classify")
    await settle(world.app)
    assert world.store.read_run(P, A, t.run_id, live=set()).status == "finished"
    assert_nothing_held(world)


# -- design 6 ----------------------------------------------------------


async def test_an_agent_with_no_model_runs_a_stage_on_the_default_of_copilot(world):
    """No model is not a refusal (copilot-local design §8.2): the stage runs
    on the app default, else on Copilot's own."""
    await world.store.apply(CreateAgent(project=P, name="b", position=Position(x=0, y=0)), USER)
    await world.store.apply(CreateStage(project=P, agent="b", name="work"), USER)
    assert world.runs.plan_stage(P, "b", "10-work").refusal is None
    done = await stage_run(
        world, "10-work", [[write("{run_dir}/w.md", "x"), *finish_stage("{run_dir}/w.md")]], agent="b"
    )
    assert done.status == "finished" and done.model is None
    assert "Copilot model: the default of Copilot." in report(world, done.run_id, "b")
    assert_nothing_held(world)


async def test_a_refusal_of_the_check_with_the_claim_is_redacted(world, monkeypatch):
    """The source file is gone: the check with the claim refuses (R-gone).
    Its text goes to the caller, so it gets the redactor of the plan (final
    wave, M3)."""
    full = await full_run(world)
    (world.project / run_dir(A, full.run_id) / "pages.json").unlink()
    monkeypatch.setattr(
        world.runs._config, "redactor", lambda: lambda text: text.replace("pages.json", "[KEY]")
    )
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert refused.value.code == "upstream_not_produced"
    assert refused.value.message == (
        f"Run {full.run_id} declared {run_dir(A, full.run_id)}/[KEY] for stage 10-extract, but "
        f"the file is gone or is not a regular file. Run stage 10-extract again, or delete run "
        f"{full.run_id}."
    )
    assert run_folders(world) == [full.run_id]
    assert_nothing_held(world)


# -- design 7 ----------------------------------------------------------


async def test_a_deleted_source_file_and_the_limit_refuse(world, monkeypatch):
    full = await full_run(world)
    R = full.run_id
    source = f"{run_dir(A, R)}/pages.json"
    (world.project / source).unlink()
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert (refused.value.code, refused.value.message) == (
        "upstream_not_produced",
        f"Run {R} declared {source} for stage 10-extract, but the file is gone or is not a "
        f"regular file. Run stage 10-extract again, or delete run {R}.",
    )
    plan = world.runs.plan_stage(P, A, "20-classify")
    assert plan.refusal.code == "upstream_not_produced" and plan.source == R

    (world.project / source).write_text("12345", encoding="utf-8")
    monkeypatch.setattr(planner, "STAGE_COPY_FILE_MAX_BYTES", 4)
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert (refused.value.code, refused.value.message) == (
        "copy_too_large",
        f"{source} is {size_text(5)}, more than 256 MiB, the limit for one copied file. Run "
        "the agent instead.",
    )
    monkeypatch.setattr(planner, "STAGE_COPY_FILE_MAX_BYTES", 100)
    monkeypatch.setattr(planner, "STAGE_COPY_TOTAL_MAX_BYTES", 4)
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert (refused.value.code, refused.value.message) == (
        "copy_too_large",
        f"The results to copy are {size_text(5)}, more than 1 GiB. Run the agent instead.",
    )
    assert run_folders(world) == [R]
    assert_nothing_held(world)


# -- design 8 ----------------------------------------------------------


async def test_resume_of_a_failed_stage_run_uses_the_same_folder_and_copies_nothing_again(world):
    full = await full_run(world)
    t = await stage_run(world, "20-classify", [failing()])
    assert t.status == "failed" and t.stage_run.copy_done and t.stages[0].attempts == 1

    agent_stages(world.tmp_path, work("20-classify"))
    resumed = await world.runs.resume(P, A, t.run_id, USER)
    assert resumed.kind == "stage" and resumed.run_id == t.run_id
    await settle(world.app)

    final = world.store.read_run(P, A, t.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 2
    assert run_folders(world) == sorted([full.run_id, t.run_id])
    assert len(copy_entries(world, t.run_id)) == 1
    assert run_log(world, t.run_id).count("[copy]") == 1
    told = prompt(world, t.run_id, "20-classify", "prompt-2.md")
    assert f"copied from run {full.run_id} into your run folder." in told
    assert "This is attempt 2 at this stage." in told
    text_of = report(world, t.run_id)
    assert "(FAILED)" in text_of and "— attempt 2" in text_of
    assert outputs(world)["labels.csv"].resolved_path == f"{run_dir(A, t.run_id)}/labels.csv"


async def test_a_failed_copy_ends_the_run_failed_and_resume_copies_again(world, monkeypatch):
    full = await full_run(world)
    R = full.run_id
    source = f"{run_dir(A, R)}/pages.json"
    original = confined.write_stream

    def full_disk(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(confined, "write_stream", full_disk)
    t = await stage_run(world, "20-classify", [])
    reason = f"The copy from run {R} failed: {source} could not be copied: No space left on device."
    assert t.status == "failed" and t.reason == reason
    assert t.stages[0].status == "pending" and t.stages[0].attempts == 0
    assert not t.stage_run.copy_done
    assert f"[end] failed: {reason}\n" in run_log(world, t.run_id)
    assert "[copy]" not in run_log(world, t.run_id)
    assert f"\nStage 20-classify did not run. {reason}\n" in report(world, t.run_id)
    assert_nothing_held(world)

    # P16: the source file is checked again before the claim.
    saved = (world.project / source).read_bytes()
    (world.project / source).unlink()
    with pytest.raises(PathError) as refused:
        await world.runs.resume(P, A, t.run_id, USER)
    assert refused.value.code == "upstream_not_produced" and source in refused.value.message
    assert world.store.read_run(P, A, t.run_id, live=set()).reason == reason
    assert_nothing_held(world)
    (world.project / source).write_bytes(saved)

    monkeypatch.setattr(confined, "write_stream", original)
    agent_stages(world.tmp_path, work("20-classify"))
    await world.runs.resume(P, A, t.run_id, USER)
    await settle(world.app)
    final = world.store.read_run(P, A, t.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 1
    assert final.stage_run.copy_done and final.stage_run.copied_files == 1
    assert run_log(world, t.run_id).count("[copy] 1 file,") == 1
    assert text(world, f"{run_dir(A, t.run_id)}/pages.json") == saved.decode()


async def test_resume_of_a_stage_run_whose_source_is_gone_is_refused(world, monkeypatch):
    full = await full_run(world)

    def full_disk(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(confined, "write_stream", full_disk)
    t = await stage_run(world, "20-classify", [])
    assert t.status == "failed" and not t.stage_run.copy_done
    await world.store.apply(DeleteRun(project=P, agent=A, run_id=full.run_id), USER)
    with pytest.raises(PathError) as refused:
        await world.runs.resume(P, A, t.run_id, USER)
    assert (refused.value.code, refused.value.message) == (
        "not_found", f"Run {full.run_id} is gone. Start a new stage run.",
    )
    assert_nothing_held(world)


async def test_resume_of_a_stage_run_after_the_agent_got_a_new_name_names_the_recorded_path(
    world, monkeypatch
):
    """The record keeps the copied paths with the old agent folder. A
    resume under the new name must not cut them by length into a wrong
    path (Task 7 M3): it names the recorded path and refuses."""
    await full_run(world)

    def full_disk(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(confined, "write_stream", full_disk)
    t = await stage_run(world, "20-classify", [])
    assert t.status == "failed" and not t.stage_run.copy_done
    await world.store.apply(RenameAgent(project=P, agent=A, name="renamed"), USER)
    recorded = f"{run_dir(A, t.run_id)}/pages.json"
    assert t.stage_run.copied[0].outputs == [recorded]
    with pytest.raises(PathError) as refused:
        await world.runs.resume(P, "renamed", t.run_id, USER)
    assert (refused.value.code, refused.value.message) == (
        "name_conflict",
        f"Run {t.run_id} records {recorded} as a copied file, but the path is not in the "
        f"folder of the run, {run_dir('renamed', t.run_id)}/. This can occur when the agent "
        "got a new name after the run. Start a new stage run.",
    )
    assert_nothing_held(world)


async def test_resume_after_a_stop_during_the_copy_copies_again_and_writes_no_interrupted_section(
    world, monkeypatch
):
    full = await full_run(world)
    original = confined.write_stream
    entered = threading.Event()
    release = threading.Event()

    def held_stream(root, relpath, source, *, max_bytes, block=1_048_576):
        entered.set()
        assert release.wait(timeout=10)
        return original(root, relpath, source, max_bytes=max_bytes, block=block)

    monkeypatch.setattr(confined, "write_stream", held_stream)
    t = await world.runs.start_stage(P, A, "20-classify", USER)
    while not entered.is_set():
        await asyncio.sleep(0.01)
    stopping = asyncio.create_task(world.runs.stop(timeout_s=10))
    await until(lambda: cancel_asked(world, t.run_id))
    release.set()
    await stopping

    stopped = world.store.read_run(P, A, t.run_id, live=set())
    assert stopped.status == "interrupted" and not stopped.stage_run.copy_done
    assert stopped.stages[0].status == "pending" and stopped.stages[0].attempts == 0
    assert "[stop] backend stopped during the copy; run interrupted" in run_log(world, t.run_id)

    # The backend starts again: a new run manager.
    monkeypatch.setattr(confined, "write_stream", original)
    app = world.app
    again = RunManager(
        store=app.state.store,
        config=app.state.config,
        runner=world.runs._runner,
        tokens=app.state.tokens,
        base_url=world.runs.base_url,
        executor=world.runs._executor,
    )
    agent_stages(world.tmp_path, work("20-classify"))
    await again.resume(P, A, t.run_id, USER)
    await asyncio.gather(*list(again._tasks.values()), return_exceptions=True)

    final = world.store.read_run(P, A, t.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 1
    assert final.stage_run.copy_done
    text_of = report(world, t.run_id)
    assert "(INTERRUPTED)" not in text_of and "The backend stopped during this attempt" not in text_of
    assert run_log(world, t.run_id).count("[copy] 1 file,") == 1
    assert text(world, f"{run_dir(A, t.run_id)}/pages.json") == f"10-extract of {full.run_id}\n"


# -- design 9 ----------------------------------------------------------


async def test_deleting_the_stage_run_ends_the_staleness_and_writes_no_agent_json(world):
    full = await full_run(world)
    t = await stage_run(world, "20-classify")
    assert outputs(world)["report.md"].stale is not None
    agent_json = world.project / "agents" / A / "agent.json"
    before = agent_json.read_bytes()

    await world.store.apply(DeleteRun(project=P, agent=A, run_id=t.run_id), USER)
    out = outputs(world)
    assert out["report.md"].stale is None
    assert out["labels.csv"].resolved_path == f"{run_dir(A, full.run_id)}/labels.csv"
    assert agent_json.read_bytes() == before
    deleted = world.store.history(P).entries[-1]
    assert deleted.command == "DeleteRun" and f"agents/{A}/agent.json" not in deleted.paths


# -- design 11 ---------------------------------------------------------


async def test_a_downstream_agent_of_a_stale_output_starts_and_names_it(world):
    b = await world.store.apply(
        CreateAgent(project=P, name="b", position=Position(x=400, y=0)), USER
    )
    await world.store.apply(CreateStage(project=P, agent="b", name="use"), USER)
    await world.store.apply(UpdateAgentSettings(project=P, agent="b", model=MODEL), USER)
    a_node = next(n for n in world.store.get_project(P).canvas.nodes if n.path == f"agents/{A}")
    await world.store.apply(
        Connect(project=P, source=output_id(a_node.id, "report.md"), target=b.node_id, type="chain"),
        USER,
    )
    await full_run(world)
    await stage_run(world, "20-classify")
    note = outputs(world)["report.md"].stale
    assert note is not None
    line = f"Upstream Output report.md of agent {A} is stale: {stale_sentence(note)}"

    used = [write("{run_dir}/used.md", "x"), *finish_stage("{run_dir}/used.md", report="Used the report.")]
    agent_stages(world.tmp_path, used)
    started = await world.runs.start(P, "b", USER)
    await settle(world.app)
    assert world.store.read_run(P, "b", started.run_id, live=set()).status == "finished"
    assert f"Copilot model: {MODEL}\nWarning: {line}\n" in report(world, started.run_id, "b")
    assert f"[warn] {line}\n" in run_log(world, started.run_id, "b")

    alone = await stage_run(world, "10-use", [used], agent="b")
    assert alone.status == "finished"
    assert f"\nWarning: {line}\n" in report(world, alone.run_id, "b")
    assert f"[warn] {line}\n" in run_log(world, alone.run_id, "b")


# -- design 12 ---------------------------------------------------------


async def test_a_crashing_script_in_a_stage_run_is_not_a_failure(world):
    """SPEC §5: Copilot sees the traceback, fixes the script and runs it
    again; the stage is not failed for it."""
    await full_run(world)
    broken = "raise ValueError('boom in classify')\n"
    fixed = "import sys\nopen(sys.argv[1] + '/labels.csv', 'w').write('a,1\\n')\n"
    t = await stage_run(
        world,
        "20-classify",
        [[
            write("classify.py", broken),
            shell("python", "classify.py", "{run_dir}"),
            write("classify.py", fixed),
            shell("python", "classify.py", "{run_dir}"),
            *finish_stage(
                "{run_dir}/labels.csv",
                report="The first script crashed with a ValueError. I fixed it and ran it again.",
            ),
        ]],
    )
    assert t.status == "finished" and t.stages[0].attempts == 1
    assert "ValueError: boom in classify" in run_log(world, t.run_id)
    # The script wrote in text mode, so Windows put CRLF in the file.
    assert text(world, f"{run_dir(A, t.run_id)}/labels.csv") == "a,1\r\n"
    assert "The first script crashed with a ValueError." in report(world, t.run_id)
    assert outputs(world)["labels.csv"].resolved_path == f"{run_dir(A, t.run_id)}/labels.csv"


# -- Review Focus 2 ----------------------------------------------------


async def test_after_a_stage_run_ends_the_agent_runs_again(world):
    await full_run(world)
    done = await stage_run(world, "20-classify")
    assert done.status == "finished"
    assert_nothing_held(world)
    failed = await stage_run(world, "20-classify", [failing()])
    assert failed.status == "failed"
    assert_nothing_held(world)
    again = await full_run(world)
    assert again.status == "finished" and again.kind == "agent"
    assert (await stage_run(world, "30-report")).status == "finished"
    assert_nothing_held(world)


async def test_a_refused_stage_run_start_releases_the_claim(world, monkeypatch):
    full = await full_run(world)
    source = world.project / run_dir(A, full.run_id) / "pages.json"
    saved = source.read_bytes()
    source.unlink()
    with pytest.raises(PathError) as refused:
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert refused.value.code == "upstream_not_produced"  # refused after the claim
    assert run_folders(world) == [full.run_id]
    assert_nothing_held(world)
    source.write_bytes(saved)

    original = world.store.apply

    async def no_folder(cmd, author):
        if isinstance(cmd, CreateRunFolder):
            raise OSError(errno.EACCES, "Permission denied")
        return await original(cmd, author)

    monkeypatch.setattr(world.store, "apply", no_folder)
    with pytest.raises(OSError):
        await world.runs.start_stage(P, A, "20-classify", USER)
    assert_nothing_held(world)
    monkeypatch.setattr(world.store, "apply", original)

    assert (await full_run(world)).status == "finished"
    assert (await stage_run(world, "20-classify")).status == "finished"


async def test_a_resumed_stage_run_is_held_as_a_stage_run(world, monkeypatch):
    await full_run(world)
    t = await stage_run(world, "20-classify", [failing()])
    key = f"{P}/{A}/{t.run_id}"
    seen: list[str | None] = []
    original = world.store.apply

    async def spy(cmd, author):
        if isinstance(cmd, WriteRunState) and cmd.state.status == "running":
            seen.append(world.runs._kinds.get(key))
        return await original(cmd, author)

    monkeypatch.setattr(world.store, "apply", spy)
    agent_stages(world.tmp_path, held("20-classify"))
    await world.runs.resume(P, A, t.run_id, USER)
    assert seen and set(seen) == {"stage"}
    assert world.runs._kinds[key] == "stage"
    assert world.runs.active_run_for(P, A) == t.run_id
    with pytest.raises(PathError) as refused:
        await world.runs.start(P, A, USER)
    assert refused.value.code == "run_in_progress"
    await until(lambda: (world.project / run_dir(A, t.run_id) / "20-classify/prompt-2.md").exists(), 30)
    release(world, t.run_id, "20-classify")
    await settle(world.app)
    assert world.store.read_run(P, A, t.run_id, live=set()).status == "finished"
    assert_nothing_held(world)
    assert (await full_run(world)).status == "finished"


# -- the first stage ---------------------------------------------------


async def test_the_first_stage_runs_with_no_source_and_no_copy_line(world):
    t = await stage_run(world, "10-extract")
    assert t.status == "finished" and t.kind == "stage"
    record = t.stage_run
    assert (record.source, record.copied, record.copy_done) == (None, [], True)
    assert (record.position, record.total) == (1, 3)
    assert prompted(world, t.run_id) == ["10-extract"]
    assert (
        f"{STAGE_LINE} This is the first stage, so there are no earlier results."
        in prompt(world, t.run_id, "10-extract")
    )
    header = report(world, t.run_id)
    assert (
        "Stage: 10-extract (1 of 3). Only this stage runs. The later stages do not run.\n"
        "No earlier stage: no source run. Only the wired inputs.\n"
    ) in header
    assert "Source run" not in header and "Copied into" not in header
    assert "[copy]" not in run_log(world, t.run_id)
    assert copy_entries(world, t.run_id) == []
    out = outputs(world)
    assert out["pages.json"].resolved_path == f"{run_dir(A, t.run_id)}/pages.json"
    assert out["labels.csv"].status == "placeholder"
    plan = world.runs.plan_stage(P, A, "10-extract")
    assert (plan.source, plan.stages, plan.refusal, plan.files) == (None, [], None, 0)


# -- fix round 1 -------------------------------------------------------


async def test_an_error_after_the_copy_fails_the_run_with_a_record_that_agrees(world, monkeypatch):
    """The copy ended, then a write of the run failed: an infrastructure
    failure, not a failed copy. The record says that the files are copied
    and that the stage did not run; a resume runs the stage and copies
    nothing again."""
    full = await full_run(world)
    original = world.runs._append
    failed: list[str] = []

    async def no_copy_line(project, agent, run_id, name, text, author):
        if "[copy]" in text and not failed:
            failed.append(text)
            raise OSError(errno.EIO, "the log cannot be written")
        return await original(project, agent, run_id, name, text, author)

    monkeypatch.setattr(world.runs, "_append", no_copy_line)
    t = await stage_run(world, "20-classify", [])
    assert failed
    reason = f"OSError: [Errno {errno.EIO}] the log cannot be written"
    assert t.status == "failed" and t.reason == reason
    assert t.stage_run.copy_done and t.stage_run.copied_files == 1
    assert t.stages[0].status == "pending" and t.stages[0].attempts == 0
    assert f"\nStage 20-classify did not run. {reason}.\n" in report(world, t.run_id)
    assert f"[end] failed: {reason}\n" in run_log(world, t.run_id)
    assert_nothing_held(world)

    agent_stages(world.tmp_path, work("20-classify"))
    await world.runs.resume(P, A, t.run_id, USER)
    await settle(world.app)
    final = world.store.read_run(P, A, t.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 1
    assert len(copy_entries(world, t.run_id)) == 1
    assert text(world, f"{run_dir(A, t.run_id)}/pages.json") == f"10-extract of {full.run_id}\n"


async def test_a_user_cancel_during_the_copy_then_a_resume_copies_again(world, monkeypatch):
    await full_run(world)
    original = confined.write_stream
    entered = threading.Event()
    release = threading.Event()

    def held_stream(root, relpath, source, *, max_bytes, block=1_048_576):
        entered.set()
        assert release.wait(timeout=10)
        return original(root, relpath, source, max_bytes=max_bytes, block=block)

    monkeypatch.setattr(confined, "write_stream", held_stream)
    t = await world.runs.start_stage(P, A, "20-classify", USER)
    while not entered.is_set():
        await asyncio.sleep(0.01)
    cancelling = asyncio.create_task(world.runs.cancel(P, A, t.run_id))
    await until(lambda: cancel_asked(world, t.run_id))
    release.set()
    cancelled = await cancelling

    assert cancelled.status == "cancelled" and cancelled.reason == "Cancelled by the user"
    assert not cancelled.stage_run.copy_done
    assert cancelled.stages[0].status == "pending" and cancelled.stages[0].attempts == 0
    assert "\nStage 20-classify did not run. Cancelled by the user.\n" in report(world, t.run_id)
    assert "[end] cancelled: Cancelled by the user\n" in run_log(world, t.run_id)
    assert_nothing_held(world)

    monkeypatch.setattr(confined, "write_stream", original)
    agent_stages(world.tmp_path, work("20-classify"))
    await world.runs.resume(P, A, t.run_id, USER)
    await settle(world.app)
    final = world.store.read_run(P, A, t.run_id, live=set())
    assert final.status == "finished" and final.stage_run.copy_done
    assert final.stages[0].attempts == 1
    assert len(copy_entries(world, t.run_id)) == 2
    assert run_log(world, t.run_id).count("[copy] 1 file,") == 1
    assert_nothing_held(world)


async def declared_nothing_in_10(w: World) -> RunState:
    """A finished full run whose stage 10 declared no file. `finish_stage`
    takes at least one output now, so such a run is a record from before,
    or a run.json edited by hand: written here as the run itself writes it."""
    run_id = "20261025-090000"
    author = Author(kind="agent_run", id=run_id)
    folder = run_dir(A, run_id)
    await w.store.apply(CreateRunFolder(project=P, agent=A, run_id=run_id), author)
    stages = [StageState(folder="10-extract", status="finished", finished_at="2026-10-25T09:00:10Z")]
    for n, stage in enumerate(("20-classify", "30-report"), start=2):
        path = f"{folder}/{MADE_BY[stage]}"
        await w.store.apply(WriteFile(project=P, path=path, text=f"{stage} of {run_id}\n"), author)
        stages.append(
            StageState(folder=stage, status="finished", finished_at=f"2026-10-25T09:00:{n}0Z", outputs=[path])
        )
    state = RunState(
        run_id=run_id, project=P, agent=A, kind="agent", status="finished",
        created_at="2026-10-25T09:00:00Z", finished_at="2026-10-25T09:00:40Z", stages=stages,
    )
    await w.store.apply(WriteRunState(project=P, agent=A, run_id=run_id, state=state), author)
    return state


async def test_a_source_stage_that_declared_no_file_warns_and_copies_nothing(world):
    full = await declared_nothing_in_10(world)
    R = full.run_id
    warning = (
        f"Stage 10-extract declared no result in run {R}, so nothing of it was copied. If "
        "this stage needs a file of it, run stage 10-extract again and declare the file in "
        "finish_stage."
    )
    assert world.runs.plan_stage(P, A, "20-classify").warnings == [warning]
    t = await stage_run(world, "20-classify")
    assert t.status == "finished"
    record = t.stage_run
    assert (record.source, record.warnings, record.copy_done) == (R, [warning], True)
    assert (record.copied_files, record.copied_bytes) == (0, 0)
    log = run_log(world, t.run_id)
    assert f"[warn] {warning}\n" in log
    assert f"[copy] no file to copy from run {R} (10-extract)\n" in log
    assert copy_entries(world, t.run_id) == []
    header = report(world, t.run_id)
    assert (
        f"  10-extract: made in run {R}; no files copied.\n"
        "Copied into this folder: no files.\n"
    ) in header
    assert f"\nWarning: {warning}\n" in header


async def test_the_warnings_of_a_stage_run_are_logged_one_time_also_after_a_resume(world):
    """SPEC §3: one `[warn]` line for each warning of the start. A stale
    upstream Output is said again at each start and resume (`_drive`)."""
    full = await declared_nothing_in_10(world)
    t = await stage_run(world, "20-classify", [failing()])
    assert t.status == "failed"
    agent_stages(world.tmp_path, work("20-classify"))
    await world.runs.resume(P, A, t.run_id, USER)
    await settle(world.app)
    assert world.store.read_run(P, A, t.run_id, live=set()).status == "finished"
    assert run_log(world, t.run_id).count(
        f"[warn] Stage 10-extract declared no result in run {full.run_id}"
    ) == 1


async def test_resume_of_a_stage_run_with_no_source_and_no_copy_is_refused(world):
    """A run.json edited by hand: a copy that did not end, but no source
    run. The resume is refused with a message that names the run."""
    run_id = "20261025-090000"
    author = Author(kind="agent_run", id=run_id)
    await world.store.apply(CreateRunFolder(project=P, agent=A, run_id=run_id), author)
    state = RunState.model_validate(
        {
            "run_id": run_id, "project": P, "agent": A, "kind": "stage", "status": "failed",
            "created_at": "2026-10-25T09:00:00Z", "model": MODEL,
            "stages": [{"folder": "20-classify"}],
            "stage_run": {
                "stage": "20-classify", "position": 2, "total": 3, "source": None,
                "copy_done": False,
            },
        }
    )
    await world.store.apply(
        WriteRunState(project=P, agent=A, run_id=run_id, state=state), author
    )
    with pytest.raises(PathError) as refused:
        await world.runs.resume(P, A, run_id, USER)
    assert refused.value.code == "name_conflict"
    assert refused.value.message == (
        f"Run {run_id} is a stage run whose copy did not end, but its run.json names no "
        "source run. Start a new stage run."
    )
    assert_nothing_held(world)


# -- design 10 ---------------------------------------------------------


def assistant_toolset(w: World) -> AssistantToolset:
    return AssistantToolset(
        store=w.store, config=w.app.state.config, user_config=w.app.state.user_config,
        user="local", runs=w.runs, project=P,
        author=Author(kind="assistant", id="20261025-120000"), redact=lambda text: text,
    )


async def call_tool(toolset: AssistantToolset, **arguments):
    return await toolset.dispatch(
        ToolCall(id="c1", name="start_run", arguments=json.dumps(arguments))
    )


async def test_the_assistant_starts_a_stage_run_and_a_refusal_is_a_tool_error(world):
    toolset = assistant_toolset(world)
    refused = await call_tool(toolset, agent=A, stage="20-classify")
    assert refused.is_error
    assert refused.content == (
        "Stage 20-classify needs the results of 10-extract. No run has finished 10-extract. "
        "Run the agent, or run stage 10-extract first."
    )
    unknown = await call_tool(toolset, agent=A, stage="25-x")
    assert unknown.is_error and unknown.content == "Agent 'a' has no stage '25-x'"
    not_text = await call_tool(toolset, agent=A, stage=20)
    assert not_text.is_error
    assert not_text.content == "start_run's 'stage' must be a stage folder, like 20-classify."
    assert run_folders(world) == [] and toolset.changes == []
    assert_nothing_held(world)

    full = await full_run(world)
    agent_stages(world.tmp_path, work("20-classify"))
    started = await call_tool(toolset, agent=A, stage="20-classify")
    assert not started.is_error, started.content
    summary = json.loads(started.content)
    assert summary["kind"] == "stage"
    assert summary["stage_run"] == {"stage": "20-classify", "source": full.run_id, "warnings": []}
    assert [stage["folder"] for stage in summary["stages"]] == ["20-classify"]
    assert toolset.changes[-1].command == "start_run"
    assert toolset.changes[-1].summary == (
        f"started stage run {summary['run_id']} of 'a' (20-classify)"
    )
    await settle(world.app)
    done = world.store.read_run(P, A, summary["run_id"], live=set())
    assert done.status == "finished" and done.kind == "stage"

    agent_stages(world.tmp_path, *(work(stage) for stage in ("10-extract", "20-classify", "30-report")))
    whole = json.loads((await call_tool(toolset, agent=A)).content)
    assert whole["kind"] == "agent" and "stage_run" not in whole
    assert toolset.changes[-1].summary == f"started run {whole['run_id']} of 'a'"
    await settle(world.app)


def test_run_summary_has_the_kind_and_the_stage_run():
    base = {
        "project": P, "agent": A, "status": "finished", "created_at": "2026-10-25T09:00:00Z",
        "model": MODEL,
    }
    plain = run_summary(
        RunState.model_validate(
            {**base, "run_id": "r1", "kind": "agent", "stages": [{"folder": "10-extract"}]}
        )
    )
    assert plain["kind"] == "agent" and "stage_run" not in plain
    staged = run_summary(
        RunState.model_validate(
            {
                **base, "run_id": "r2", "kind": "stage", "stages": [{"folder": "20-classify"}],
                "stage_run": {
                    "stage": "20-classify", "position": 2, "total": 3, "source": "r1",
                    "warnings": ["Run r1 declared nothing."],
                },
            }
        )
    )
    assert staged["kind"] == "stage"
    assert staged["stage_run"] == {
        "stage": "20-classify", "source": "r1", "warnings": ["Run r1 declared nothing."],
    }
    first = run_summary(
        RunState.model_validate(
            {
                **base, "run_id": "r3", "kind": "stage", "stages": [{"folder": "10-extract"}],
                "stage_run": {"stage": "10-extract", "position": 1, "total": 3, "source": None},
            }
        )
    )
    assert first["stage_run"] == {"stage": "10-extract", "source": None, "warnings": []}
