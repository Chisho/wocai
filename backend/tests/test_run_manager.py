import asyncio
import os
import re
import shutil
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_manager
from tests.fake_llm import ScriptedModel, batch, boom, fail, finish, say, tool
from tests.worker_harness import worker_client
from wocai.models.types import Usage
from wocai.runtime.runs import RUN_FILES_CAP, RunManager
from wocai.runtime.tools import READ_CAP_CHARS, SCRIPT_OUTPUT_IN_RESULT
from wocai.runtime.worker_client import WorkerClient, WorkerRefused
from wocai.store.canvas import Position, output_id
from wocai.store.commands import (
    Author,
    Connect,
    CreateAgent,
    CreateProject,
    CreateRunFolder,
    CreateStage,
    ImportedFile,
    ImportFiles,
    ReconcileDiskChange,
    UpdateAgentSettings,
    WriteFile,
    WriteRunState,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

USER = Author()
KEY = "sk-run-manager-leak-0123456789"


class OneModel:
    """A ModelManager stand-in returning the same scripted adapter every time."""

    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def with_run_folder(make_reply):
    """A scripted reply that needs the run folder, which only exists once the
    manager has minted a run id. The folder is stated in the first user message, so
    the reply reads it back from the conversation it is handed."""

    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[1].content or "")
        assert found, "the stage context no longer names the run folder"
        # The context states it in a sentence, so the capture picks up the
        # full stop. A path segment ending in "." is refused by
        # validate_segment, and the resulting tool error is a confusing way to
        # learn that a test helper mis-parsed a prompt.
        return make_reply(found.group(1).rstrip("."))

    return reply


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890")
    )
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="report"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="input.csv", content=b"a,b\n1,2\n")],
            place=Position(x=0, y=0),
        ),
        USER,
    )
    await ready_env(store, "demo")
    return store, config, tmp_path


def manager(store, config, model, events=None) -> RunManager:
    async def emit(project: str, state) -> None:
        if events is not None:
            events.append((project, state.run_id, state.status))

    return run_manager(
        store=store,
        config=config,
        models=OneModel(model),
        executor=worker_client(),
        emit=emit,
    )


async def settle(run: RunManager) -> None:
    """Wait for every live run to finish. Runs are background tasks by design —
    starting one returns immediately so the UI can render "running"."""
    await asyncio.gather(*list(run._tasks.values()), return_exceptions=True)


async def test_a_two_stage_run_finishes_and_leaves_a_report(world):
    store, config, _ = world
    model = ScriptedModel(
        [
            with_run_folder(
                lambda run: tool("write_file", path=f"{run}/10-items.csv", text="id\n1\n")
            ),
            with_run_folder(
                lambda run: finish([f"{run}/10-items.csv"], "Extracted one row.")
            ),
            finish([], "Nothing further to report."),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert [stage.status for stage in final.stages] == ["finished", "finished"]
    report = store.read_file(
        "demo", f"agents/extractor/runs/{state.run_id}/run-report.md"
    ).text
    assert "## Stage 10 —" in report
    assert "## Stage 20 —" in report
    assert "Extracted one row." in report


async def test_spend_is_live_per_iteration_and_never_double_counted(world):
    """BUG-012: run.json and run.changed carry a stage's spend on every model
    call, not only when the stage ends; and the stage's total is exactly the
    loop's total (the observer is the one accumulator)."""
    store, config, _ = world
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv", prompt=100, completion=10),
            tool("read_file", path="files/input.csv", prompt=200, completion=20),
            finish([], "done"),
            finish([], "done"),
        ]
    )
    frames = []

    async def emit(project, state):
        frames.append(state.model_copy(deep=True))

    run = run_manager(
        store=store, config=config, models=OneModel(model),
        executor=worker_client(), emit=emit,
    )
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    first = final.stages[0]
    # Three calls in stage 1: 100/10, 200/20 and the finish call (10/5 default).
    assert first.usage.prompt_tokens == 310 and first.usage.completion_tokens == 35
    assert first.iterations == 3
    # The frames show the spend growing mid-stage, before the stage ends.
    mid = [f.stages[0].usage.total for f in frames if f.stages[0].status == "running"]
    assert 110 in mid and 330 in mid
    assert final.usage.total == sum(s.usage.total for s in final.stages)
    assert final.budget is not None and final.budget.stage_token_budget is None  # no limit by default
    assert final.script_limits is not None and final.script_limits.timeout_s == 120
    assert [s.ended_by for s in final.stages] == ["finish_stage", "finish_stage"]


async def test_cached_tokens_reach_run_json_and_the_report(world):
    """8D: the cached share of the prompt is summed by the one accumulator
    and printed in the report when the provider reported it."""
    store, config, _ = world
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv", prompt=1000, completion=10, cached=800),
            tool("finish_stage", outputs=[], report="done", prompt=1200, completion=10, cached=1000),
            finish([], "two"),
        ]
    )
    runner = manager(store, config, model)
    started = await runner.start("demo", "extractor", USER)
    await settle(runner)

    state = store.read_run("demo", "extractor", started.run_id, live=set())
    stage = state.stages[0]
    assert stage.usage.cached_tokens == 1800 and stage.attempt_usage.cached_tokens == 1800
    assert state.usage.cached_tokens == 1800 and stage.cache_reported and state.cache_reported
    assert not state.stages[1].cache_reported
    report = store.read_file("demo", f"agents/extractor/runs/{started.run_id}/run-report.md").text
    assert "2200 prompt / 20 completion tokens, 1800 cached (81%)" in report


async def test_no_cache_field_shows_no_cached_figure(world):
    store, config, _ = world
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv", prompt=1000, completion=10),
            tool("finish_stage", outputs=[], report="done", prompt=1200, completion=10),
            finish([], "two"),
        ]
    )
    runner = manager(store, config, model)
    started = await runner.start("demo", "extractor", USER)
    await settle(runner)

    state = store.read_run("demo", "extractor", started.run_id, live=set())
    assert state.usage.cached_tokens == 0
    assert not state.cache_reported
    assert not any(stage.cache_reported for stage in state.stages)
    report = store.read_file("demo", f"agents/extractor/runs/{started.run_id}/run-report.md").text
    assert "cached" not in report


async def test_a_resumed_stage_does_not_count_cached_tokens_twice(world):
    """BUG-012 with the cached figure: the stage total is the sum of its
    attempts, cached tokens included, and each section gives its own."""
    store, config, _ = world
    model = ScriptedModel(
        [
            say("thinking", prompt=100, completion=10, cached=40),
            say("still thinking", prompt=100, completion=10, cached=60),
            fail("tried", "needed"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    first = store.read_run("demo", "extractor", state.run_id, live=set()).stages[0]
    runner._models = OneModel(
        ScriptedModel(
            [
                tool("finish_stage", outputs=[], report="done", prompt=200, completion=3, cached=150),
                finish([], "two"),
            ]
        )
    )
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    stage = final.stages[0]
    assert first.usage.cached_tokens == 100
    assert stage.attempt_usage.cached_tokens == 150
    assert stage.usage == first.usage + stage.attempt_usage
    assert stage.usage.cached_tokens == 250
    assert final.usage.cached_tokens == sum(s.usage.cached_tokens for s in final.stages) == 250
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    # The fail call reported no cache field: it adds 10 prompt tokens and 0 cached.
    assert (
        "this attempt: 3 iterations, 210 prompt / 25 completion tokens, 100 cached (47%); "
        "stage total: 3 iterations, 210 prompt / 25 completion tokens, 100 cached (47%)"
    ) in report
    assert (
        "this attempt: 1 iterations, 200 prompt / 3 completion tokens, 150 cached (75%); "
        "stage total: 4 iterations, 410 prompt / 28 completion tokens, 250 cached (60%)"
    ) in report


async def test_an_attempt_with_no_cache_field_prints_no_cached_figure(world):
    """Attempt 1 reports the cache; attempt 2, after a resume, does not. The
    attempt figure of attempt 2 has no cached figure: "0 cached" would be a
    confident zero for an unknown. The stage total keeps its cached figure,
    because some calls of the stage reported it."""
    store, config, _ = world
    model = ScriptedModel(
        [
            say("thinking", prompt=100, completion=10, cached=40),
            tool("fail_stage", tried="tried", needed="needed", prompt=100, completion=10, cached=60),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    first = store.read_run("demo", "extractor", state.run_id, live=set()).stages[0]
    assert first.cache_reported and first.attempt_cache_reported
    runner._models = OneModel(
        ScriptedModel(
            [
                tool("finish_stage", outputs=[], report="done", prompt=200, completion=3),
                finish([], "two"),
            ]
        )
    )
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    stage = store.read_run("demo", "extractor", state.run_id, live=set()).stages[0]
    assert stage.cache_reported and not stage.attempt_cache_reported
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert (
        "this attempt: 1 iterations, 200 prompt / 3 completion tokens; "
        "stage total: 3 iterations, 400 prompt / 23 completion tokens, 100 cached (25%)"
    ) in report


async def test_each_way_a_stage_ends_is_recorded(world):
    store, config, _ = world
    config.save_app_settings(
        config.app_settings().model_copy(
            update={"defaults": config.app_settings().defaults.model_copy(update={"max_iterations": 2})}
        )
    )
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv"),
            tool("read_file", path="files/input.csv"),
            tool("read_file", path="files/input.csv"),
        ]
    )
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "iterations"
    assert final.stages[0].iterations == 2

    model = ScriptedModel([fail("everything", "a miracle")])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    assert store.read_run("demo", "extractor", state.run_id).stages[0].ended_by == "fail_stage"

    model = ScriptedModel([boom()])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    assert store.read_run("demo", "extractor", state.run_id).stages[0].ended_by == "model_error"


async def test_script_limits_are_read_at_every_stage_start(world):
    """BUG-006: a limit edited in app.json applies to the next stage of a run
    already in flight; no restart, and the run's record says which values
    the latest stage ran under."""
    store, config, _ = world

    def shrink_timeout(messages):
        current = config.app_settings()
        config.save_app_settings(
            current.model_copy(
                update={"defaults": current.defaults.model_copy(update={"script_timeout_s": 7})}
            )
        )
        return finish([], "stage one done")

    model = ScriptedModel([shrink_timeout, with_run_folder(lambda run: finish([], "two"))])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    assert final.status == "finished"
    assert final.script_limits is not None and final.script_limits.timeout_s == 7


async def test_resume_of_an_interrupted_run_writes_the_missing_section_and_a_log_line(world):
    store, config, _ = world
    run_id = "20260918-090000"
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), USER)
    state = RunState(
        run_id=run_id, project="demo", agent="extractor", kind="agent", status="running",
        created_at="2026-09-18T09:00:00Z", model={"label": "fake", "name": "fake-1"},
        stages=[
            StageState(folder="10-extract", status="running", attempts=2, iterations=5,
                       usage=Usage(prompt_tokens=100, completion_tokens=20),
                       attempt_iterations=2,
                       attempt_usage=Usage(prompt_tokens=40, completion_tokens=6)),
            StageState(folder="20-report"),
        ],
    )
    await store.apply(WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state), USER)
    model = ScriptedModel([with_run_folder(lambda r: finish([], "again")), with_run_folder(lambda r: finish([], "two"))])
    run = manager(store, config, model)
    await run.resume("demo", "extractor", run_id, USER)
    await settle(run)
    folder = store.project_root("demo") / f"agents/extractor/runs/{run_id}"
    report = (folder / "run-report.md").read_text(encoding="utf-8")
    assert "## Stage 10 — " in report and "(INTERRUPTED) — attempt 2" in report
    assert "The backend stopped during this attempt after 2 iterations." in report
    # The attempt's own figures, then the stage's, both from run.json: the
    # section is written after a restart, from what was persisted live.
    assert (
        "this attempt: 2 iterations, 40 prompt / 6 completion tokens; "
        "stage total: 5 iterations, 100 prompt / 20 completion tokens"
    ) in report
    log = (folder / "run.log").read_text(encoding="utf-8")
    assert "[resume] 10-extract attempt 3 after interrupted:" in log
    # The resumed stage is told that a backend stop ended the attempt before.
    assert "Attempt 2 ended because the backend stopped during it" in model.calls[0][1].content
    final = store.read_run("demo", "extractor", run_id)
    assert final.status == "finished"
    assert final.stages[0].attempts == 3


async def test_a_failed_stage_halts_the_run_and_keeps_what_was_produced(world):
    """SPEC §5: a failed run halts at its stage and keeps every file produced
    so far, including failed attempts — that trail is the point."""
    store, config, _ = world
    model = ScriptedModel(
        [
            with_run_folder(
                lambda run: tool("write_file", path=f"{run}/partial.csv", text="id\n")
            ),
            fail("parsed it three ways", "a CSV with a header row"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert [stage.status for stage in final.stages] == ["failed", "pending"]
    assert "a CSV with a header row" in final.reason
    assert store.file_exists("demo", f"agents/extractor/runs/{state.run_id}/partial.csv")
    report = store.read_file(
        "demo", f"agents/extractor/runs/{state.run_id}/run-report.md"
    ).text
    assert "(FAILED)" in report


async def test_resuming_restarts_at_the_failed_stage_and_adds_a_second_section(world):
    store, config, _ = world
    failing = ScriptedModel([fail("nothing worked", "a different input")])
    runner = manager(store, config, failing)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    succeeding = ScriptedModel(
        [finish([], "Worked this time."), finish([], "And the second stage.")]
    )
    runner._models = OneModel(succeeding)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert final.stages[0].attempts == 2
    report = store.read_file(
        "demo", f"agents/extractor/runs/{state.run_id}/run-report.md"
    ).text
    # The failure and the retry are both on the record.
    assert report.count("## Stage 10 —") == 2
    assert "attempt 2" in report.lower()


async def test_a_copied_project_resumes_its_own_run_not_the_original(world):
    """Security I-3: a project folder is portable (SPEC §3), and a copy's
    run.json still names the original. The folder the route names is the
    run's identity; the copy is what runs, and the log says the record
    disagreed."""
    store, config, tmp_path = world
    runner = manager(store, config, ScriptedModel([fail("nothing worked", "a different input")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    projects = tmp_path / "projects"
    shutil.copytree(projects / "demo", projects / "demo-copy")
    run_json = f"agents/extractor/runs/{state.run_id}/run.json"
    original_before = (projects / "demo" / run_json).read_bytes()
    original_report = (projects / "demo" / run_json).with_name("run-report.md").read_bytes()

    runner._models = OneModel(ScriptedModel([finish([], "Worked."), finish([], "And again.")]))
    resumed = await runner.resume("demo-copy", "extractor", state.run_id, USER)
    assert (resumed.project, resumed.agent) == ("demo-copy", "extractor")
    await settle(runner)

    assert (projects / "demo" / run_json).read_bytes() == original_before
    assert (projects / "demo" / run_json).with_name("run-report.md").read_bytes() == original_report
    copy = store.read_run("demo-copy", "extractor", state.run_id, live=set())
    assert copy.status == "finished" and copy.project == "demo-copy"
    log = store.read_file("demo-copy", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert f"[resume] record named demo/extractor/{state.run_id}; running as demo-copy/extractor/{state.run_id}" in log
    # The original's own resume writes no such line: the names agree.
    runner._models = OneModel(ScriptedModel([finish([], "Worked."), finish([], "And again.")]))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)
    assert "record named" not in store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text


async def test_a_finished_run_cannot_be_resumed(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    with pytest.raises(PathError) as exc:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert exc.value.code == "name_conflict"


async def test_a_resume_that_fails_after_its_claim_leaves_nothing_held(world):
    """The claim of `resume` is the run's key in `_kinds`; a refusal after it
    gives the key back, so the project is not busy and the status is not
    `running` for a run that never started."""
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([fail("nothing worked", "a different input")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert runner.busy("demo") is None and runner.held_run_keys() == set()
    # The failed stage is gone since the run failed: the resume is refused
    # after the claim, when it looks for the stage.
    shutil.rmtree(store.project_root("demo") / "agents/extractor/workflow/10-extract")
    with pytest.raises(PathError) as exc:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert exc.value.code == "not_found" and "10-extract" in exc.value.message
    assert runner._kinds == {}
    assert runner.held_run_keys() == set()
    assert runner.busy("demo") is None
    runner.assert_no_live_run("demo", "extractor")


async def test_a_second_run_for_the_same_agent_is_refused_while_one_is_live(world):
    store, config, _ = world
    gate = asyncio.Event()

    class Blocking:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            await gate.wait()
            return finish([], "done")

    runner = manager(store, config, Blocking())
    await runner.start("demo", "extractor", USER)
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "run_in_progress"
    gate.set()
    await settle(runner)


async def test_a_missing_model_refuses_the_run_before_anything_is_created(world):
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model=None, budgets={}), USER
    )
    runner = manager(store, config, ScriptedModel([]))
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "model_not_configured"
    assert store.list_runs("demo", "extractor") == []


async def test_an_unproduced_upstream_refuses_the_run_and_creates_no_folder(world):
    """The run must not leave a half-made folder behind when it refuses."""
    store, config, _ = world
    scanner = await store.apply(
        CreateAgent(project="demo", name="scanner", position=Position(x=0, y=0)), USER
    )
    await store.apply(
        UpdateAgentSettings(project="demo", agent="scanner", outputs=[{"name": "pages.csv"}]),
        USER,
    )
    view = store.get_project("demo")
    extractor = next(n for n in view.canvas.nodes if n.path == "agents/extractor")
    await store.apply(
        Connect(
            project="demo",
            source=output_id(scanner.node_id, "pages.csv"),
            target=extractor.id,
            type="chain",
        ),
        USER,
    )
    runner = manager(store, config, ScriptedModel([]))
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "upstream_not_produced"
    assert "'scanner'" in exc.value.message and "pages.csv" in exc.value.message
    assert store.list_runs("demo", "extractor") == []


async def test_an_infrastructure_failure_fails_the_run_with_the_cause_named(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([boom("unreachable", "provider is down")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "unreachable" in final.reason.lower()


async def test_a_budget_breach_ends_the_run_loudly(world):
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            model="fake",
            budgets={"stage_token_budget": 20, "max_iterations": 50},
        ),
        USER,
    )
    runner = manager(
        store, config, ScriptedModel([say("thinking", prompt=15, completion=10)] * 3)
    )
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "budget" in final.reason.lower() or "token" in final.reason.lower()


async def test_cancelling_a_run_records_it_as_cancelled(world):
    store, config, _ = world
    started = asyncio.Event()
    release = asyncio.Event()

    class Hanging:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            started.set()
            await release.wait()
            return finish([], "never reached")

    runner = manager(store, config, Hanging())
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)
    cancelled = await runner.cancel("demo", "extractor", state.run_id)
    assert cancelled.status == "cancelled"
    release.set()
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "cancelled"
    assert runner.active_run_for("demo", "extractor") is None


async def test_every_status_change_is_emitted(world):
    store, config, _ = world
    events: list[tuple[str, str, str]] = []
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]), events)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    statuses = [status for _, run_id, status in events if run_id == state.run_id]
    assert statuses[0] == "running"
    assert statuses[-1] == "finished"


async def test_the_run_log_records_the_loop(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert "[iteration]" in log
    assert "[tool_call]" in log
    assert log.endswith("\n")


async def test_every_write_a_run_makes_is_authored_by_the_run_not_the_user(world):
    """Found by review. SPEC §7 decides undoability from the author: files an
    agent produced are records and are not undoable. Recorded as `user`, Phase
    4 would offer to undo an agent's output — and fixing it then would mean
    reopening Phase 2, which is exactly what the constraint existed to stop."""
    store, config, _ = world
    seen: list[tuple[str, str]] = []

    async def spy(project_id: str, info: dict) -> None:
        seen.append((info["command"], info["author"]["kind"]))

    store.on_change = spy
    runner = manager(store, config, ScriptedModel([finish([], "a"), finish([], "b")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    assert seen, "no store mutations were observed during the run"
    assert {kind for _, kind in seen} == {"agent_run"}
    assert any(command == "CreateRunFolder" for command, _ in seen)
    assert any(command == "WriteRunState" for command, _ in seen)
    assert state.run_id


async def test_an_internal_error_fails_the_run_loudly_instead_of_leaving_it_running(world):
    """Found by review. Anything escaping the stage loop used to leave
    run.json saying "running", which then reads back as "interrupted" with a
    reason about a backend that never stopped — a record that lies."""
    store, config, _ = world

    class Exploding:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            raise RuntimeError("something in Wocai broke")

    runner = manager(store, config, Exploding())
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "RuntimeError" in final.reason
    assert "something in Wocai broke" in final.reason
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "(FAILED)" in report


async def test_a_run_never_writes_the_canvas_and_its_output_resolves_once_it_succeeds(world):
    """SPEC §5 step 5, R6: a failed run leaves the template Output a
    placeholder; the resume that succeeds resolves it — and neither run
    touches canvas.json."""
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "out.csv"}]),
        USER,
    )
    canvas_before = (store.project_root("demo") / "canvas.json").read_bytes()
    failing = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/out.csv", text="x\n")),
            with_run_folder(lambda run: finish([f"{run}/out.csv"], "Stage 10 done.")),
            fail("stage 20 could not run", "a fix"),
        ]
    )
    runner = manager(store, config, failing)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    output = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert output.status == "placeholder"

    runner._models = OneModel(ScriptedModel([finish([], "Stage 20 done on the retry.")]))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    output = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert output.status == "ok"
    assert output.resolved_path == f"agents/extractor/runs/{state.run_id}/out.csv"
    assert (store.project_root("demo") / "canvas.json").read_bytes() == canvas_before


async def test_every_stage_is_told_the_agents_deliverables(world):
    """SPEC §5: the stage context names the output template's entries, so the
    agent knows what it must produce and where."""
    store, config, _ = world
    await store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[{"name": "report.md", "description": "The requirements report."}],
        ),
        USER,
    )
    seen: list[str] = []

    def reply(messages):
        seen.append(messages[1].content or "")
        return finish([], "done")

    runner = manager(store, config, ScriptedModel([reply, reply]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert len(seen) == 2
    line = f"agents/extractor/runs/{state.run_id}/report.md — The requirements report."
    assert all(line in opening for opening in seen)


async def test_agent_settings_is_read_once_per_stage_not_twice(world, monkeypatch):
    """TASK-052 review finding: `_drive` already reads the agent's settings
    for the stage's budget; `_run_stage` used to read them again for the
    deliverables manifest. One stage must be driven by one read, so the two
    can never disagree if a template edit lands mid-run."""
    store, config, _ = world
    calls: list[str] = []
    original = store.agent_settings

    def spy(project_id, agent):
        calls.append(agent)
        return original(project_id, agent)

    monkeypatch.setattr(store, "agent_settings", spy)
    model = ScriptedModel(
        [with_run_folder(lambda run: finish([], "one")), with_run_folder(lambda run: finish([], "two"))]
    )
    runner = manager(store, config, model)
    await runner.start("demo", "extractor", USER)
    await settle(runner)
    # Two reads in `_preflight` (the cheap check before the environment
    # check, and the one with the claim after it), then exactly one per
    # stage (2 stages here) — not two per stage, which is what a second,
    # redundant read would show.
    assert calls == ["extractor"] * 4


async def test_a_stage_that_succeeds_on_retry_does_not_keep_the_old_failure_reason(world):
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([fail("nothing worked", "a different input")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    runner._models = OneModel(ScriptedModel([finish([], "Worked."), finish([], "And stage 20.")]))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.stages[0].status == "finished"
    assert final.stages[0].reason is None


async def test_a_cancelled_run_says_so_in_its_report(world):
    """The report is the trail (SPEC §5.4). A run that stops and leaves only a
    header does not say what happened."""
    store, config, _ = world
    started = asyncio.Event()
    release = asyncio.Event()

    class Hanging:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            started.set()
            await release.wait()
            return finish([], "never reached")

    runner = manager(store, config, Hanging())
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)
    await runner.cancel("demo", "extractor", state.run_id)
    release.set()
    await settle(runner)

    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "(CANCELLED)" in report


class SlowModel(ScriptedModel):
    """Answers after a pause, so a test can observe a run mid-flight."""

    def __init__(self, script, delay_s: float) -> None:
        super().__init__(script)
        self._delay_s = delay_s

    async def complete(self, messages, tools):
        await asyncio.sleep(self._delay_s)
        return await super().complete(messages, tools)


async def test_wait_returns_the_run_when_it_ends_or_when_the_timeout_passes(world):
    """Phase 3's wait_for_run tool. A timeout returns the run as it stands
    and does NOT cancel it — the Assistant asked to look, not to stop."""
    store, config, _ = world
    model = SlowModel([finish([], "first"), finish([], "second")], delay_s=0.3)
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)

    early = await runner.wait("demo", "extractor", state.run_id, timeout_s=0.05)
    assert early.status == "running"
    # BUG-028: qualified by agent, not the bare run id — unique only within it.
    assert f"extractor/{state.run_id}" in runner.live_run_ids("demo")
    assert runner.live_run_ids("demo") == runner.live_run_ids("demo", "extractor")

    done = await runner.wait("demo", "extractor", state.run_id, timeout_s=10)
    assert done.status == "finished"
    assert runner.live_run_ids("demo") == set()


async def test_wait_on_a_run_that_is_not_live_reads_it_from_disk(world):
    store, config, _ = world
    model = ScriptedModel([finish([], "a"), finish([], "b")])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = await runner.wait("demo", "extractor", state.run_id, timeout_s=1)
    assert final.status == "finished"


async def test_a_late_workspace_write_belongs_to_the_run_and_is_not_a_disk_edit_later(world):
    """A script's write straight into the workspace — no Tx, no entry of its
    own — is reconciled by the run on exit under the run's author, so the
    watcher's later event for it is an echo, never a reversible disk edit."""
    store, config, _ = world
    started = asyncio.Event()
    gate = asyncio.Event()

    class Held:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            started.set()
            await gate.wait()
            return finish([], "done")

    runner = manager(store, config, Held())
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)
    workspace = store.project_root("demo") / "agents" / "extractor" / "workspace"
    (workspace / "scratch.py").write_bytes(b"print(1)\n")
    gate.set()
    await settle(runner)
    entry = next(
        e for e in store.history("demo").entries if "agents/extractor/workspace/scratch.py" in e.paths
    )
    assert entry.author == Author(kind="agent_run", id=state.run_id)
    assert not entry.reversible
    # What the watcher would do next with that file: nothing.
    echo = await store.apply(
        ReconcileDiskChange(project="demo", paths=["agents/extractor/workspace/scratch.py"]),
        Author(kind="disk_edit", id="watcher"),
    )
    assert echo.noop
    assert not any(e.author.kind == "disk_edit" for e in store.history("demo").entries)


async def test_a_resumed_stage_is_told_how_the_last_attempt_ended_and_what_it_left(world):
    """BUG-033: a resumed attempt started from an empty context and did the
    finished work again. It is now told its attempt number, how the last
    attempt ended, and what the run folder holds."""
    store, config, _ = world
    first = ScriptedModel(
        [
            with_run_folder(
                lambda run: tool("write_file", path=f"{run}/index.md", text="# index\n")
            ),
            fail("the checker would not run", "a checker that runs"),
        ]
    )
    runner = manager(store, config, first)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    second = ScriptedModel([finish([], "index.md was already there."), finish([], "Stage 20.")])
    runner._models = OneModel(second)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    opening = second.calls[0][1].content
    run_folder = f"agents/extractor/runs/{state.run_id}"
    assert "This is attempt 2 at this stage." in opening
    assert "Attempt 1 ended because the agent called fail_stage (ended_by: fail_stage)" in opening
    assert "Needed: a checker that runs" in opening
    assert f"  {run_folder}/index.md   (from a script: index.md)" in opening
    assert "Check what already exists before you do any work again." in opening
    # The next stage of the same resume is a first attempt: no resume facts.
    assert "This is attempt" not in second.calls[1][1].content


async def test_the_run_folder_list_in_the_context_is_capped_and_says_so(world):
    store, config, _ = world
    names = [f"extracted/part-{n:03}.txt" for n in range(RUN_FILES_CAP + 10)]
    seen: list[str] = []

    def write_many(run):
        return batch(*[("write_file", {"path": f"{run}/{name}", "text": "x"}) for name in names])

    def look(messages):
        seen.append(messages[1].content)
        return finish([], "done")

    model = ScriptedModel([with_run_folder(write_many), finish([], "wrote them"), look])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    listing = seen[0].split("Already in this run's folder:")[1].split("In your workspace")[0]
    entries = [line for line in listing.splitlines() if "(from a script:" in line]
    assert len(entries) == RUN_FILES_CAP
    # Breadth first: the folder and the run's own files come before the
    # folder's contents.
    run_folder = f"agents/extractor/runs/{state.run_id}"
    assert entries[0].startswith(f"  {run_folder}/extracted/   ")
    assert "the list stops here" in listing


async def test_each_section_gives_the_attempts_own_figures_and_the_stage_total(world):
    """BUG-033: attempt 2's closing line used to give the stage total as if
    it were the attempt's own. run.json stays cumulative per stage, with the
    latest attempt's own figures beside the totals."""
    store, config, _ = world
    model = ScriptedModel(
        [
            say("thinking", prompt=100, completion=10),
            say("still thinking", prompt=100, completion=10),
            fail("tried", "needed"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    runner._models = OneModel(
        ScriptedModel(
            [
                tool("finish_stage", outputs=[], report="done", prompt=7, completion=3),
                finish([], "two"),
            ]
        )
    )
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert (
        "this attempt: 3 iterations, 210 prompt / 25 completion tokens; "
        "stage total: 3 iterations, 210 prompt / 25 completion tokens"
    ) in report
    assert (
        "this attempt: 1 iterations, 7 prompt / 3 completion tokens; "
        "stage total: 4 iterations, 217 prompt / 28 completion tokens"
    ) in report
    stage = store.read_run("demo", "extractor", state.run_id, live=set()).stages[0]
    assert (stage.iterations, stage.usage.total) == (4, 245)
    assert (stage.attempt_iterations, stage.attempt_usage.total) == (1, 10)


def hanging_model(started: asyncio.Event, *, until: asyncio.Event | None = None):
    """A model call that never returns. With `until`, a cancellation is held
    off until that event is set — the case the bounded wait exists for."""

    class Hanging:
        label = "fake"
        max_tokens = None
        send_reasoning = False

        async def complete(self, messages, tools):
            started.set()
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                if until is not None:
                    await until.wait()
                raise

    return Hanging()


async def test_stopping_the_backend_cancels_a_live_run_and_leaves_it_interrupted(world):
    """BUG-027: a run in flight at shutdown is cancelled and says so in
    run.log; its run.json is not rewritten, because `interrupted` is derived
    on read (SPEC §5), and the run resumes like a failed one."""
    store, config, _ = world
    started = asyncio.Event()
    runner = manager(store, config, hanging_model(started))
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)

    await runner.stop(timeout_s=5)

    assert runner.live_run_ids("demo") == set()
    folder = f"agents/extractor/runs/{state.run_id}"
    log = store.read_file("demo", f"{folder}/run.log").text
    assert log.rstrip().endswith("[stop] backend stopped during 10-extract; run interrupted")
    on_disk = RunState.model_validate_json(store.read_file("demo", f"{folder}/run.json").text)
    assert on_disk.status == "running"
    assert on_disk.stages[0].status == "running"
    assert "(CANCELLED)" not in store.read_file("demo", f"{folder}/run-report.md").text
    assert store.read_run("demo", "extractor", state.run_id, live=set()).status == "interrupted"


async def test_stopping_waits_a_bounded_time_for_a_run_that_does_not_end(world):
    store, config, _ = world
    started = asyncio.Event()
    release = asyncio.Event()
    runner = manager(store, config, hanging_model(started, until=release))
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)

    loop = asyncio.get_running_loop()
    began = loop.time()
    await runner.stop(timeout_s=0.2)
    assert loop.time() - began < 2
    assert f"extractor/{state.run_id}" in runner.live_run_ids("demo")

    release.set()
    await settle(runner)
    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert "[stop] backend stopped during 10-extract; run interrupted" in log


async def test_a_run_stopped_before_its_first_step_still_logs_the_stop(world):
    """A task cancelled before its first step never runs its own except arm,
    so the supervisor, never cancelled itself, writes the line."""
    store, config, _ = world
    runner = manager(store, config, hanging_model(asyncio.Event()))
    state = await runner.start("demo", "extractor", USER)
    await runner.stop(timeout_s=5)  # before the supervisor has run at all

    assert runner.live_run_ids("demo") == set()
    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert "[stop] backend stopped before its next stage began; run interrupted" in log
    assert store.read_run("demo", "extractor", state.run_id, live=set()).status == "interrupted"


async def test_a_resume_after_a_stop_before_the_first_attempt_writes_no_interrupted_section(world):
    """P18: a stage that the stop left with no attempt gets no (INTERRUPTED)
    section at resume. "The backend stopped during this attempt after 0
    iterations" would tell of an attempt that never started."""
    store, config, _ = world
    runner = manager(store, config, hanging_model(asyncio.Event()))
    state = await runner.start("demo", "extractor", USER)
    await runner.stop(timeout_s=5)
    stopped = store.read_run("demo", "extractor", state.run_id, live=set())
    assert stopped.stages[0].status == "pending" and stopped.stages[0].attempts == 0

    again = manager(store, config, ScriptedModel([finish([], "one"), finish([], "two")]))
    await again.resume("demo", "extractor", state.run_id, USER)
    await settle(again)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished" and final.stages[0].attempts == 1
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "(INTERRUPTED)" not in report
    assert "The backend stopped during this attempt" not in report


async def test_no_run_starts_or_resumes_once_the_backend_is_stopping(world):
    """W3: an Assistant turn still in flight could start a run after stop();
    nothing would cancel it, and it would fail when the model client closed."""
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([fail("tried", "needed")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    await runner.stop()

    with pytest.raises(PathError) as started:
        await runner.start("demo", "extractor", USER)
    assert started.value.code == "backend_stopping"
    with pytest.raises(PathError) as resumed:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert resumed.value.code == "backend_stopping"
    assert len(store.list_runs("demo", "extractor")) == 1


async def test_a_resume_after_a_cancel_reports_the_cancel_not_an_older_failure(world):
    """W2: `reason` belongs to the latest attempt. A cancelled attempt used to
    inherit attempt 1's "Tried … Needed …", and the next resume reported it
    as the cancel's message."""
    store, config, _ = world
    runner = manager(store, config, ScriptedModel([fail("the old approach", "an old need")]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    started = asyncio.Event()
    runner._models = OneModel(hanging_model(started))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await asyncio.wait_for(started.wait(), timeout=5)
    await runner.cancel("demo", "extractor", state.run_id)

    third = ScriptedModel([finish([], "done"), finish([], "two")])
    runner._models = OneModel(third)
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    resume = third.calls[0][1].content.split("This is attempt")[1]
    assert (
        "Attempt 2 ended because the run was cancelled (ended_by: cancelled). "
        "Its message: Cancelled by the user"
    ) in resume
    assert "an old need" not in resume


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symlinks")
async def test_the_run_folder_list_does_not_enter_a_symlinked_folder(world):
    """Security L-4: a symlink in the run folder to another scope would put
    that scope's file names in the prompt. It is listed, never entered."""
    store, config, _ = world
    seen: list[str] = []

    def look(messages):
        seen.append(messages[1].content)
        return finish([], "done")

    def link_then_finish(run):
        root = store.project_root("demo")
        os.symlink(root / "files", root / run / "elsewhere", target_is_directory=True)
        return finish([], "linked")

    runner = manager(store, config, ScriptedModel([with_run_folder(link_then_finish), look]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    listing = seen[0].split("Already in this run's folder:")[1].split("In your workspace")[0]
    # Listed by its own name, without the folder mark: the store does not
    # look through a link to see what it points at (security C1).
    assert f"agents/extractor/runs/{state.run_id}/elsewhere " in listing
    assert f"agents/extractor/runs/{state.run_id}/elsewhere/" not in listing
    assert "input.csv" not in listing


async def test_a_worker_failure_fails_the_run_as_infrastructure_and_a_working_worker_finishes(world):
    """Phase 8B: a script call that gets no usable answer from the worker
    fails the run as infrastructure — never the agent's mistake — and the
    same kind of run finishes once the worker is reachable again."""
    store, config, tmp_path = world
    broken = manager(
        store, config, ScriptedModel([with_run_folder(lambda run: tool("run_script", path=f"{run}/x.py"))])
    )
    broken._executor = WorkerClient(socket=tmp_path / "gone.sock")
    state = await broken.start("demo", "extractor", USER)
    await settle(broken)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    stage = final.stages[0]
    assert final.status == "failed"
    assert stage.ended_by == "infrastructure"
    assert stage.reason.startswith("script worker unavailable (") and "gone.sock" in stage.reason

    working = manager(
        store,
        config,
        ScriptedModel(
            [
                with_run_folder(lambda run: tool("run_script", path=f"{run}/x.py")),
                with_run_folder(lambda run: finish([], "ran a script")),
                finish([], "stage two done"),
            ]
        ),
    )
    working._executor = worker_client()
    state2 = await working.start("demo", "extractor", USER)
    await settle(working)

    final2 = store.read_run("demo", "extractor", state2.run_id, live=set())
    assert final2.status == "finished"


async def test_a_key_a_script_prints_never_reaches_the_model_or_the_log(world):
    """Phase 8B security I-4: a script that echoes the configured model's own
    key must not hand it back to the model on a later call, and must not
    land in run.log or run-report.md — the loop's redaction covers a run the
    same as it covers the Assistant. The stage's own `finish_stage` report
    (fix round 1, F2) is made to hold the key too, so the report path into
    run-report.md is exercised for real, not only the tool-result path."""
    store, config, _ = world
    config.save_model(
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY)
    )
    leak_script = "import sys\n" f"print({KEY!r})\n" f"print({KEY!r}, file=sys.stderr)\n"
    model = ScriptedModel(
        [
            with_run_folder(
                lambda run: tool("write_file", path=f"{run}/leak.py", text=leak_script)
            ),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/leak.py")),
            with_run_folder(lambda run: finish([], f"printed {KEY} and moved on")),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    run_log_text = store.read_file(
        "demo", f"agents/extractor/runs/{state.run_id}/run.log"
    ).text
    assert KEY not in run_log_text
    run_report_text = store.read_file(
        "demo", f"agents/extractor/runs/{state.run_id}/run-report.md"
    ).text
    assert KEY not in run_report_text
    assert "[redacted]" in run_report_text

    # calls[2] is the call right after run_script's result was appended;
    # calls[3] is stage 20's fresh context. Neither may carry the key.
    for conversation in model.calls[2:]:
        for message in conversation:
            assert KEY not in (message.content or "")
    tool_message = next(m for m in reversed(model.calls[2]) if m.role == "tool")
    assert "[redacted]" in (tool_message.content or "")


# -- Phase 8B final review: redact the whole text first, then cut ------------

CUT = KEY[:12]
"""The part of KEY a cut leaves in view: long enough to be a real leak."""


def _tool_messages(model) -> list[str]:
    return [m.content or "" for call in model.calls for m in call if m.role == "tool"]


def _spelled(key: str) -> str:
    """A Python expression that makes `key` at run time. The loop redacts a
    tool call's arguments, so a script that holds the key literally would
    only ever print "[redacted]"."""
    half = len(key) // 2
    return f"{key[:half]!r} + {key[half:]!r}"


async def test_a_key_cut_by_the_read_window_never_reaches_the_model(world):
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    # On disk before the run: a tool call's arguments are redacted, so the
    # model could not write the key itself.
    await store.apply(
        WriteFile(
            project="demo",
            path="agents/extractor/workspace/wide.txt",
            text="x" * (READ_CAP_CHARS - len(CUT)) + KEY + "\n",
        ),
        USER,
    )
    model = ScriptedModel(
        [
            tool("read_file", path="agents/extractor/workspace/wide.txt"),
            finish([], "read it"),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert all(CUT not in content for content in _tool_messages(model))


async def test_a_key_cut_by_the_script_output_limit_never_reaches_the_model(world):
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    pad = SCRIPT_OUTPUT_IN_RESULT - len(CUT)
    script = f"import sys\nprint('x' * {pad} + {_spelled(KEY)})\nprint('err', file=sys.stderr)\n"
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/cut.py", text=script)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/cut.py")),
            finish([], "ran it"),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert all(CUT not in content for content in _tool_messages(model))


async def test_a_key_cut_by_the_worker_output_cap_never_reaches_the_model(world):
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    cap = 1_000
    config.save_app_settings(
        config.app_settings().model_copy(
            update={
                "defaults": config.app_settings().defaults.model_copy(
                    update={"script_output_cap_bytes": cap}
                )
            }
        )
    )
    script = f"print('x' * {cap - len(CUT)} + {_spelled(KEY)})\n"
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/cap.py", text=script)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/cap.py")),
            finish([], "ran it"),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    await runner.start("demo", "extractor", USER)
    await settle(runner)
    contents = _tool_messages(model)
    assert any("output truncated" in content for content in contents)
    assert all(CUT not in content for content in contents)


async def test_a_key_in_a_model_error_is_not_stored_in_the_run_records(world):
    """`ModelError.message` can hold the provider's response body."""
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    model = ScriptedModel([boom("bad_response", f"the provider echoed {KEY} back")])
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "failed"
    assert "[redacted]" in (final.reason or "")
    run_folder = store.project_root("demo") / "agents" / "extractor" / "runs" / state.run_id
    for name in ("run.json", "run.log", "run-report.md"):
        if (run_folder / name).exists():
            assert KEY not in (run_folder / name).read_text(encoding="utf-8"), name


async def test_a_worker_refusal_says_so_in_the_report(world):
    """Phase 8B final review: a refusal is not an absence. The report says
    the worker refused, and the reason names the code."""
    store, config, _ = world

    class Refusing:
        socket = Path("/run/wocai/worker.sock")

        async def run(self, **_):
            raise WorkerRefused("path_outside_projects")

    runner = manager(
        store, config, ScriptedModel([with_run_folder(lambda run: tool("run_script", path=f"{run}/x.py"))])
    )
    runner._executor = Refusing()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.stages[0].ended_by == "infrastructure"
    assert final.stages[0].reason == "script worker refused (path_outside_projects)"
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    assert "The script worker refused the request." in report
    assert "was not available" not in report


# -- Phase 9, R4: the streams of a script in run.log -------------------------

EVENT_LINE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z \[[a-z_]+\] ")


async def test_a_crashing_scripts_streams_are_in_run_log_redacted_and_the_agent_recovers(world):
    """R4 under the fake LLM. The agent's script crashes. Its traceback is in
    run.log under the result line as `stderr |` lines, and the last line of
    the traceback is the last of them. A key that the script prints is
    `[redacted]` there. The agent fixes the script and the run finishes."""
    store, config, _ = world
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    crash = (
        f"print('token:', {_spelled(KEY)})\n"
        "raise ValueError('deliberate crash for the run log')\n"
    )
    fixed = "print('fixed')\n"
    model = ScriptedModel(
        [
            with_run_folder(lambda run: tool("write_file", path=f"{run}/job.py", text=crash)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/job.py")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/job.py", text=fixed)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/job.py")),
            finish([], "The first script crashed. I fixed it and ran it again."),
            finish([], "stage 20 done"),
        ]
    )
    runner = manager(store, config, model)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    assert model.saw_tool_result_containing("ValueError: deliberate crash for the run log")

    log = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run.log").text
    assert KEY not in log
    lines = log.splitlines()
    # Each line is an event line or a continuation line: the Console's format.
    assert all(
        EVENT_LINE.match(line) or line.startswith(("    stdout | ", "    stderr | "))
        for line in lines
    )

    results = [
        index for index, line in enumerate(lines)
        if "[tool_result]" in line and " run_script: " in line
    ]
    assert len(results) == 2
    crashed, rerun = results
    assert "run_script: error" in lines[crashed]
    assert lines[crashed + 1] == "    stdout | token: [redacted]"
    assert lines[crashed + 2] == "    stderr | Traceback (most recent call last):"
    stderr = [line for line in lines[crashed + 1 : rerun] if line.startswith("    stderr | ")]
    assert stderr[-1] == "    stderr | ValueError: deliberate crash for the run log"
    # The second run: one stdout line, no stderr line, then the next event.
    assert lines[rerun + 1] == "    stdout | fixed"
    assert EVENT_LINE.match(lines[rerun + 2])
