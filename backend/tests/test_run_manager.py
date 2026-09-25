import asyncio
import re
import shutil
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, boom, fail, finish, say, tool
from wocai.models.types import Usage
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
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
    WriteRunState,
)
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStore

USER = Author()


class OneModel:
    """A ModelManager stand-in returning the same scripted adapter every time."""

    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def with_run_folder(make_reply):
    """A scripted reply that needs the run folder, which only exists once the
    manager has minted a run id. The folder is stated in the system message, so
    the reply reads it back from the conversation it is handed."""

    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[0].content or "")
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
        ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="k")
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
            files=[ImportedFile(name="input.csv", content=b"a,b\n1,2\n")],
            position=Position(x=0, y=0),
        ),
        USER,
    )
    return store, config, tmp_path


def manager(store, config, model, events=None) -> RunManager:
    async def emit(project: str, state) -> None:
        if events is not None:
            events.append((project, state.run_id, state.status))

    return RunManager(
        store=store,
        config=config,
        models=OneModel(model),
        executor=ScriptExecutor(),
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

    run = RunManager(
        store=store, config=config, models=OneModel(model),
        executor=ScriptExecutor(), emit=emit,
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
        run_id=run_id, project="demo", agent="extractor", status="running",
        created_at="2026-09-18T09:00:00Z", model={"label": "fake", "name": "fake-1"},
        stages=[
            StageState(folder="10-extract", status="running", attempts=1, iterations=2,
                       usage=Usage(prompt_tokens=40, completion_tokens=6)),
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
    assert "## Stage 10 — " in report and "(INTERRUPTED)" in report
    assert "The backend stopped during this attempt after 2 iterations." in report
    assert "40 prompt / 6 completion tokens" in report
    log = (folder / "run.log").read_text(encoding="utf-8")
    assert "[resume] 10-extract attempt 2 after interrupted:" in log
    final = store.read_run("demo", "extractor", run_id)
    assert final.status == "finished"
    assert final.stages[0].attempts == 2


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


async def test_a_second_run_for_the_same_agent_is_refused_while_one_is_live(world):
    store, config, _ = world
    gate = asyncio.Event()

    class Blocking:
        label = "fake"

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
        seen.append(messages[0].content or "")
        return finish([], "done")

    runner = manager(store, config, ScriptedModel([reply, reply]))
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert len(seen) == 2
    line = f"agents/extractor/runs/{state.run_id}/report.md — The requirements report."
    assert all(line in system for system in seen)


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
    # One read in `_preflight`, then exactly one per stage (2 stages here) —
    # not two per stage, which is what a second, redundant read would show.
    assert calls == ["extractor"] * 3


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
