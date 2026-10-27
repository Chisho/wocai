"""The run manager (SPEC §5; copilot-local design §8.2), with the fake
Copilot as each stage attempt and a real `wocai` command against a call
server. No test calls the real Copilot."""

import asyncio
import json
import re
import shutil
from pathlib import Path

import pytest

from tests.copilot_helpers import (
    VENV_SCRIPTS,
    call_server,
    fail_stage,
    finish_stage,
    queue_runs,
    say,
    shell,
    write,
)
from tests.local_runs import run_manager
from wocai.copilot.runner import CopilotRunner
from wocai.copilot.stage import StageOutcome
from wocai.copilot.tokens import TokenRegistry
from wocai.runtime import runs as runs_module
from wocai.runtime.runs import RUN_FILES_CAP, RunManager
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
KEY = "sk-run-manager-leak-0123456789"


def finished(name: str = "out.md", report: str = "Done.") -> list[dict]:
    """A stage that writes one file in the run folder and finishes with it."""
    return [write("{run_dir}/" + name, "x\n"), *finish_stage("{run_dir}/" + name, report=report)]


def hanging(note: str = "working") -> list[dict]:
    """A stage that says one thing, then works for a minute."""
    return [say(note), {"sleep": 60}]


class World:
    def __init__(self, store, config, tmp_path, tokens, url, script) -> None:
        self.store: ProjectStore = store
        self.config: ConfigStore = config
        self.tmp_path: Path = tmp_path
        self.tokens: TokenRegistry = tokens
        self.url: str = url
        self.script: Path = script

    def queue(self, *runs: list[dict]) -> None:
        queue_runs(self.script, list(runs))

    def manager(self, events: list | None = None, emit=None, runner: CopilotRunner | None = None) -> RunManager:
        async def record(project: str, state) -> None:
            if events is not None:
                events.append((project, state.run_id, state.status))

        return run_manager(
            store=self.store, config=self.config, tokens=self.tokens, base_url=self.url,
            emit=emit or record, runner=runner,
        )

    def folder(self, run_id: str) -> str:
        return f"agents/extractor/runs/{run_id}"

    def text(self, run_id: str, name: str) -> str:
        return self.store.read_file("demo", f"{self.folder(run_id)}/{name}").text

    def read(self, run_id: str) -> RunState:
        return self.store.read_run("demo", "extractor", run_id, live=set())

    def argv(self, run_id: str, stage: str) -> list[str]:
        """The command line that the fake Copilot of `stage` got."""
        return json.loads(self.text(run_id, f"{stage}/argv.json"))

    async def log_has(self, run_id: str, text: str, timeout_s: float = 30) -> None:
        """Wait until run.log holds `text`: the fake Copilot is then running."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while loop.time() < deadline:
            if self.store.file_exists("demo", f"{self.folder(run_id)}/run.log") and text in self.text(run_id, "run.log"):
                return
            await asyncio.sleep(0.05)
        raise AssertionError(f"run.log never held {text!r}")

    def set_defaults(self, **changes) -> None:
        current = self.config.app_settings()
        self.config.save_app_settings(
            current.model_copy(update={"defaults": current.defaults.model_copy(update=changes)})
        )


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(CreateStage(project="demo", agent="extractor", name="report"), USER)
    await store.apply(
        ImportFiles(
            project="demo",
            files=[ImportedFile(path="input.csv", content=b"a,b\n1,2\n")],
            place=Position(x=0, y=0),
        ),
        USER,
    )
    script = tmp_path / "fake-copilot-runs.json"
    script.write_text('{"runs": []}', encoding="utf-8")
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(script))
    tokens = TokenRegistry()
    with call_server(tokens) as url:
        yield World(store, config, tmp_path, tokens, url, script)


async def settle(run: RunManager) -> None:
    """Wait for every live run to finish. Runs are background tasks by design —
    starting one returns immediately so the UI can render "running"."""
    await asyncio.gather(*list(run._tasks.values()), return_exceptions=True)


async def test_a_two_stage_run_finishes_and_leaves_a_report(world):
    world.queue(finished("10-items.csv", "Extracted one row."), finished("report.md", "Reported."))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = world.read(state.run_id)
    assert final.status == "finished"
    assert [stage.status for stage in final.stages] == ["finished", "finished"]
    assert final.stages[0].outputs == [f"{world.folder(state.run_id)}/10-items.csv"]
    report = world.text(state.run_id, "run-report.md")
    assert "## Stage 10 —" in report and "## Stage 20 —" in report
    assert "Extracted one row." in report
    assert "Copilot model: the default of Copilot" in report


async def test_the_model_and_the_time_limit_are_read_at_every_stage_start(world):
    """BUG-006: an edit of agent.json applies to the next stage of a run in
    flight; run.json records what each stage ran under."""
    edit = (
        "import json, pathlib; p = pathlib.Path('../agent.json'); s = json.loads(p.read_text()); "
        "s.update(model='second-model', time_limit_minutes=3); p.write_text(json.dumps(s))"
    )
    world.queue([shell("python", "-c", edit), *finished()], finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = world.read(state.run_id)
    assert final.status == "finished", final.reason
    assert [stage.time_limit_s for stage in final.stages] == [1200, 180]
    assert final.model is None
    assert "--model" not in world.argv(state.run_id, "10-extract")
    argv = world.argv(state.run_id, "20-report")
    assert argv[argv.index("--model") + 1] == "second-model"


async def test_the_app_default_model_is_used_when_the_agent_names_none(world):
    world.set_defaults(agent_model="default-model", stage_time_limit_minutes=7)
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = world.read(state.run_id)
    assert final.model == "default-model"
    assert [stage.time_limit_s for stage in final.stages] == [420, 420]
    argv = world.argv(state.run_id, "20-report")
    assert argv[argv.index("--model") + 1] == "default-model"


async def test_no_model_anywhere_gives_copilot_no_model_flag(world):
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert "--model" not in world.argv(state.run_id, "10-extract")


async def test_each_way_a_stage_ends_is_recorded(world):
    cases = [
        (fail_stage("everything", "a miracle"), "fail_stage", "a miracle"),
        ([say("All done!")], "no_result", "All done!"),
        ([{"stderr": "Error: not logged in"}, {"exit": 1}], "copilot_error", "Error: not logged in"),
    ]
    runner = world.manager()
    for actions, ended_by, said in cases:
        world.queue(actions)
        state = await runner.start("demo", "extractor", USER)
        await settle(runner)
        final = world.read(state.run_id)
        assert final.status == "failed"
        assert final.stages[0].ended_by == ended_by
        assert said in final.reason
        assert final.stages[1].status == "pending"


async def test_a_stage_that_passed_its_time_limit_fails_the_run_and_says_so(world, monkeypatch):
    """The runner stops the process tree at the limit (Task 3's test, and
    test_copilot_stage's); here, how the run manager records it."""

    async def timed_out(**kwargs):
        return StageOutcome(
            status="failed", ended_by="time_limit", reason="The stage passed its time limit of 20 min."
        )

    monkeypatch.setattr(runs_module, "run_copilot_stage", timed_out)
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = world.read(state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "time_limit"
    assert final.reason == "The stage passed its time limit of 20 min."
    report = world.text(state.run_id, "run-report.md")
    assert "ended: the stage passed its time limit" in report
    assert "(limit 20 min)" in report


async def test_copilot_that_is_not_installed_fails_the_run_as_a_copilot_error(world):
    runner = world.manager(
        runner=CopilotRunner(command=("wocai-no-such-copilot",), venv_scripts=VENV_SCRIPTS)
    )
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = world.read(state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "copilot_error"
    assert "was not found" in final.reason
    assert world.tokens.live_count() == 0


async def test_resume_of_an_interrupted_run_writes_the_missing_section_and_a_log_line(world):
    run_id = "20260918-090000"
    await world.store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), USER)
    state = RunState(
        run_id=run_id, project="demo", agent="extractor", kind="agent", status="running",
        created_at="2026-09-18T09:00:00Z",
        stages=[
            StageState(
                folder="10-extract", status="running", attempts=2,
                started_at="2026-09-18T09:00:01Z", time_limit_s=1200,
            ),
            StageState(folder="20-report"),
        ],
    )
    await world.store.apply(WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state), USER)
    world.queue(finished(), finished())
    runner = world.manager()
    await runner.resume("demo", "extractor", run_id, USER)
    await settle(runner)
    report = world.text(run_id, "run-report.md")
    assert "## Stage 10 — " in report and "(INTERRUPTED) — attempt 2" in report
    assert "The backend stopped during this attempt." in report
    assert "ended: the backend stopped during the attempt; time: not measured (limit 20 min)" in report
    log = world.text(run_id, "run.log")
    assert "[resume] 10-extract attempt 3 after interrupted:" in log
    # The resumed stage is told that a backend stop ended the attempt before.
    assert "Attempt 2 ended because the backend stopped during the attempt" in world.text(run_id, "10-extract/prompt-3.md")
    final = world.read(run_id)
    assert final.status == "finished"
    assert final.stages[0].attempts == 3


async def test_a_failed_stage_halts_the_run_and_keeps_what_was_produced(world):
    """SPEC §5: a failed run halts at its stage and keeps every file produced
    so far, including failed attempts — that trail is the point."""
    world.queue([write("{run_dir}/partial.csv", "id\n"), *fail_stage("parsed it three ways", "a CSV with a header row")])
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = world.read(state.run_id)
    assert final.status == "failed"
    assert [stage.status for stage in final.stages] == ["failed", "pending"]
    assert "a CSV with a header row" in final.reason
    assert world.store.file_exists("demo", f"{world.folder(state.run_id)}/partial.csv")
    report = world.text(state.run_id, "run-report.md")
    assert "(FAILED)" in report
    assert "Tried: parsed it three ways" in report


async def test_resuming_restarts_at_the_failed_stage_and_adds_a_second_section(world):
    world.queue(fail_stage("nothing worked", "a different input"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    world.queue(finished(report="Worked this time."), finished(report="And the second stage."))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = world.read(state.run_id)
    assert final.status == "finished"
    assert final.stages[0].attempts == 2
    report = world.text(state.run_id, "run-report.md")
    # The failure and the retry are both on the record.
    assert report.count("## Stage 10 —") == 2
    assert "attempt 2" in report.lower()
    # And so are the files of both attempts.
    assert world.store.file_exists("demo", f"{world.folder(state.run_id)}/10-extract/prompt.md")
    assert world.store.file_exists("demo", f"{world.folder(state.run_id)}/10-extract/prompt-2.md")


async def test_a_copied_project_resumes_its_own_run_not_the_original(world):
    """Security I-3: a project folder is portable (SPEC §3), and a copy's
    run.json still names the original. The folder the route names is the
    run's identity; the copy is what runs, and the log says the record
    disagreed."""
    world.queue(fail_stage("nothing worked", "a different input"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    projects = world.tmp_path / "projects"
    shutil.copytree(projects / "demo", projects / "demo-copy")
    run_json = f"{world.folder(state.run_id)}/run.json"
    original_before = (projects / "demo" / run_json).read_bytes()
    original_report = (projects / "demo" / run_json).with_name("run-report.md").read_bytes()

    world.queue(finished(), finished())
    resumed = await runner.resume("demo-copy", "extractor", state.run_id, USER)
    assert (resumed.project, resumed.agent) == ("demo-copy", "extractor")
    await settle(runner)

    assert (projects / "demo" / run_json).read_bytes() == original_before
    assert (projects / "demo" / run_json).with_name("run-report.md").read_bytes() == original_report
    copy = world.store.read_run("demo-copy", "extractor", state.run_id, live=set())
    assert copy.status == "finished" and copy.project == "demo-copy"
    log = world.store.read_file("demo-copy", f"{world.folder(state.run_id)}/run.log").text
    assert f"[resume] record named demo/extractor/{state.run_id}; running as demo-copy/extractor/{state.run_id}" in log
    # The original's own resume writes no such line: the names agree.
    world.queue(finished(), finished())
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)
    assert "record named" not in world.text(state.run_id, "run.log")


async def test_a_finished_run_cannot_be_resumed(world):
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    with pytest.raises(PathError) as exc:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert exc.value.code == "name_conflict"


async def test_a_resume_that_fails_after_its_claim_leaves_nothing_held(world):
    """The claim of `resume` is the run's key in `_kinds`; a refusal after it
    gives the key back, so the project is not busy and the status is not
    `running` for a run that never started."""
    world.queue(fail_stage("nothing worked", "a different input"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    assert runner.busy("demo") is None and runner.held_run_keys() == set()
    # The failed stage is gone since the run failed: the resume is refused
    # after the claim, when it looks for the stage.
    shutil.rmtree(world.store.project_root("demo") / "agents/extractor/workflow/10-extract")
    with pytest.raises(PathError) as exc:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert exc.value.code == "not_found" and "10-extract" in exc.value.message
    assert runner._kinds == {}
    assert runner.held_run_keys() == set()
    assert runner.busy("demo") is None
    runner.assert_no_live_run("demo", "extractor")


async def test_a_second_run_for_the_same_agent_is_refused_while_one_is_live(world):
    world.queue(hanging())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "run_in_progress"
    await world.log_has(state.run_id, "[message] 10-extract working")
    await runner.cancel("demo", "extractor", state.run_id)
    await settle(runner)


async def test_an_unproduced_upstream_refuses_the_run_and_creates_no_folder(world):
    """The run must not leave a half-made folder behind when it refuses."""
    store = world.store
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
    runner = world.manager()
    with pytest.raises(PathError) as exc:
        await runner.start("demo", "extractor", USER)
    assert exc.value.code == "upstream_not_produced"
    assert "'scanner'" in exc.value.message and "pages.csv" in exc.value.message
    assert store.list_runs("demo", "extractor") == []


async def test_cancelling_a_run_records_it_as_cancelled(world):
    world.queue(hanging())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await world.log_has(state.run_id, "[message] 10-extract working")
    cancelled = await runner.cancel("demo", "extractor", state.run_id)
    assert cancelled.status == "cancelled"
    await settle(runner)
    final = world.read(state.run_id)
    assert final.status == "cancelled"
    assert final.stages[0].ended_by == "cancelled"
    assert runner.active_run_for("demo", "extractor") is None
    assert world.tokens.live_count() == 0
    assert "(CANCELLED)" in world.text(state.run_id, "run-report.md")


async def test_every_status_change_is_emitted(world):
    events: list[tuple[str, str, str]] = []
    world.queue(finished(), finished())
    runner = world.manager(events)
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    statuses = [status for _, run_id, status in events if run_id == state.run_id]
    assert statuses[0] == "running"
    assert statuses[-1] == "finished"


async def test_the_run_log_records_what_copilot_did(world):
    world.queue([say("Reading the input."), *finished()], finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    log = world.text(state.run_id, "run.log")
    assert "[stage] 10-extract attempt 1 started; Copilot model the default of Copilot; time limit 20 min" in log
    assert "[message] 10-extract Reading the input." in log
    assert "[output] 10-extract shell: The stage is finished." in log
    assert "[stage] 10-extract attempt 1 ended: finish_stage" in log
    assert log.endswith("\n")
    event = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z \[[a-z_]+\] ")
    assert all(event.match(line) for line in log.splitlines())


async def test_every_write_a_run_makes_is_authored_by_the_run_not_the_user(world):
    """Found by review. SPEC §7 decides undoability from the author: files an
    agent produced are records and are not undoable. Recorded as `user`, Phase
    4 would offer to undo an agent's output."""
    seen: list[tuple[str, str]] = []

    async def spy(project_id: str, info: dict) -> None:
        seen.append((info["command"], info["author"]["kind"]))

    world.store.on_change = spy
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    assert seen, "no store mutations were observed during the run"
    assert {kind for _, kind in seen} == {"agent_run"}
    assert any(command == "CreateRunFolder" for command, _ in seen)
    assert any(command == "WriteRunState" for command, _ in seen)
    assert any(command == "WriteFile" for command, _ in seen)  # the prompt files
    assert state.run_id


async def test_an_internal_error_fails_the_run_loudly_instead_of_leaving_it_running(world, monkeypatch):
    """Found by review. Anything escaping the stage loop used to leave
    run.json saying "running", which then reads back as "interrupted" with a
    reason about a backend that never stopped — a record that lies."""

    async def exploding(**kwargs):
        raise RuntimeError("something in Wocai broke")

    monkeypatch.setattr(runs_module, "run_copilot_stage", exploding)
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    final = world.read(state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "internal_error"
    assert "RuntimeError" in final.reason
    assert "something in Wocai broke" in final.reason
    assert "(FAILED)" in world.text(state.run_id, "run-report.md")


async def test_a_run_never_writes_the_canvas_and_its_output_resolves_once_it_succeeds(world):
    """SPEC §5 step 5, R6: a failed run leaves the template Output a
    placeholder; the resume that succeeds resolves it — and neither run
    touches canvas.json."""
    store = world.store
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", outputs=[{"name": "out.csv"}]),
        USER,
    )
    canvas_before = (store.project_root("demo") / "canvas.json").read_bytes()
    world.queue(finished("out.csv", "Stage 10 done."), fail_stage("stage 20 could not run", "a fix"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    output = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert output.status == "placeholder"

    world.queue(finished("report.md", "Stage 20 done on the retry."))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    output = next(n for n in store.get_project("demo").canvas.nodes if n.type == "output")
    assert output.status == "ok"
    assert output.resolved_path == f"{world.folder(state.run_id)}/out.csv"
    assert (store.project_root("demo") / "canvas.json").read_bytes() == canvas_before


async def test_every_stage_is_told_the_agents_deliverables(world):
    """SPEC §5: the stage prompt names the output template's entries, so the
    agent knows what it must make and where."""
    await world.store.apply(
        UpdateAgentSettings(
            project="demo",
            agent="extractor",
            outputs=[{"name": "report.md", "description": "The requirements report."}],
        ),
        USER,
    )
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    root = world.store.project_root("demo")
    line = f"{root / world.folder(state.run_id) / 'report.md'} — The requirements report."
    for stage in ("10-extract", "20-report"):
        assert line in world.text(state.run_id, f"{stage}/prompt.md")


async def test_agent_settings_is_read_once_per_stage_not_twice(world, monkeypatch):
    """TASK-052 review finding: `_drive` reads the agent's settings for the
    stage's time limit and model, and `_run_stage` uses that one read for the
    deliverables. One stage must be driven by one read, so the two can never
    disagree if a template edit lands mid-run."""
    calls: list[str] = []
    original = world.store.agent_settings

    def spy(project_id, agent):
        calls.append(agent)
        return original(project_id, agent)

    monkeypatch.setattr(world.store, "agent_settings", spy)
    world.queue(finished(), finished())
    runner = world.manager()
    await runner.start("demo", "extractor", USER)
    await settle(runner)
    # Two reads at the start (`_preflight`, and the run's model for run.json),
    # then exactly one per stage (2 stages here).
    assert calls == ["extractor"] * 4


async def test_a_stage_that_succeeds_on_retry_does_not_keep_the_old_failure_reason(world):
    world.queue(fail_stage("nothing worked", "a different input"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    world.queue(finished(), finished())
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    final = world.read(state.run_id)
    assert final.stages[0].status == "finished"
    assert final.stages[0].reason is None


async def test_wait_returns_the_run_when_it_ends_or_when_the_timeout_passes(world):
    """Phase 3's wait_for_run tool. A timeout returns the run as it stands
    and does NOT cancel it — the Assistant asked to look, not to stop."""
    world.queue([{"sleep": 1}, *finished()], finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)

    early = await runner.wait("demo", "extractor", state.run_id, timeout_s=0.05)
    assert early.status == "running"
    # BUG-028: qualified by agent, not the bare run id — unique only within it.
    assert f"extractor/{state.run_id}" in runner.live_run_ids("demo")
    assert runner.live_run_ids("demo") == runner.live_run_ids("demo", "extractor")

    done = await runner.wait("demo", "extractor", state.run_id, timeout_s=60)
    assert done.status == "finished"
    assert runner.live_run_ids("demo") == set()


async def test_wait_on_a_run_that_is_not_live_reads_it_from_disk(world):
    world.queue(finished(), finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = await runner.wait("demo", "extractor", state.run_id, timeout_s=1)
    assert final.status == "finished"


async def test_a_workspace_write_of_copilot_belongs_to_the_run_and_is_not_a_disk_edit_later(world):
    """Copilot writes straight into the workspace — no Tx, no entry of its
    own. The run reconciles the workspace on exit under the run's author, so
    the watcher's later event for it is an echo, never a reversible disk
    edit."""
    world.queue([write("scratch.py", "print(1)\n"), *finished()], finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    store = world.store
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
    """BUG-033: a resumed attempt started with no knowledge of the finished
    work and did it again. It is told its attempt number, how the last
    attempt ended, and what the run folder holds."""
    world.queue([write("{run_dir}/index.md", "# index\n"), *fail_stage("the checker would not run", "a checker that runs")])
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    world.queue(finished(report="index.md was already there."), finished())
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    opening = world.text(state.run_id, "10-extract/prompt-2.md")
    root = world.store.project_root("demo")
    assert "This is attempt 2 at this stage." in opening
    assert "Attempt 1 ended because the agent ran wocai fail-stage (ended_by: fail_stage)" in opening
    assert "Needed: a checker that runs" in opening
    assert f"- {root / world.folder(state.run_id) / 'index.md'}" in opening
    assert "Look at what exists before you do any work again." in opening
    # The next stage of the same resume is a first attempt: no resume facts.
    assert "This is attempt" not in world.text(state.run_id, "20-report/prompt.md")


async def test_the_run_folder_list_in_the_prompt_is_capped_and_says_so(world):
    many = (
        "import pathlib, sys; d = pathlib.Path(sys.argv[1]) / 'extracted'; d.mkdir(); "
        f"[(d / f'part-{{n:03}}.txt').write_text('x') for n in range({RUN_FILES_CAP + 10})]"
    )
    world.queue([shell("python", "-c", many, "{run_dir}"), *finished()], finished())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    prompt = world.text(state.run_id, "20-report/prompt.md")
    listing = prompt.split("### Already in this run's folder")[1].split("### In your workspace")[0]
    entries = [line for line in listing.splitlines() if line.startswith("- ") and "(the list stops" not in line]
    assert len(entries) == RUN_FILES_CAP
    # Breadth first: the folders and the run's own files come before the
    # folders' contents.
    root = world.store.project_root("demo")
    assert f"- {root / world.folder(state.run_id) / 'extracted'}\\" in entries
    assert "the list stops here" in listing


async def test_each_section_gives_how_the_attempt_ended_its_time_and_the_limit(world):
    world.queue(fail_stage("tried", "needed"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    world.queue(finished(report="done"), finished())
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    report = world.text(state.run_id, "run-report.md")
    sections = re.findall(r"outputs: [^\n]*", report)
    assert re.fullmatch(
        r"outputs: none; ended: the agent ran wocai fail-stage; time: \d+ s \(limit 20 min\)", sections[0]
    )
    assert re.fullmatch(
        r"outputs: out\.md; ended: the agent ran wocai finish-stage; time: \d+ s \(limit 20 min\)", sections[1]
    )
    assert "Copilot session: 10-extract/copilot-session-2.md" in report
    assert "tokens" not in report and "iterations" not in report


async def test_stopping_the_backend_cancels_a_live_run_and_leaves_it_interrupted(world):
    """BUG-027: a run in flight at shutdown is cancelled and says so in
    run.log; its run.json is not rewritten, because `interrupted` is derived
    on read (SPEC §5), and the run resumes like a failed one."""
    world.queue(hanging())
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await world.log_has(state.run_id, "[message] 10-extract working")

    await runner.stop(timeout_s=20)

    assert runner.live_run_ids("demo") == set()
    log = world.text(state.run_id, "run.log")
    assert log.rstrip().endswith("[stop] backend stopped during 10-extract; run interrupted")
    on_disk = RunState.model_validate_json(world.text(state.run_id, "run.json"))
    assert on_disk.status == "running"
    assert on_disk.stages[0].status == "running"
    assert "(CANCELLED)" not in world.text(state.run_id, "run-report.md")
    assert world.read(state.run_id).status == "interrupted"
    assert world.tokens.live_count() == 0


async def test_stopping_waits_a_bounded_time_for_a_run_that_does_not_end(world, monkeypatch):
    """The bound of `stop`: a stage that holds off its cancel (here a stand-in
    for `run_copilot_stage`) does not hold the stop."""
    started = asyncio.Event()
    release = asyncio.Event()

    async def stubborn(**kwargs):
        started.set()
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            await release.wait()
            raise

    monkeypatch.setattr(runs_module, "run_copilot_stage", stubborn)
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await asyncio.wait_for(started.wait(), timeout=5)

    loop = asyncio.get_running_loop()
    began = loop.time()
    await runner.stop(timeout_s=0.2)
    assert loop.time() - began < 2
    assert f"extractor/{state.run_id}" in runner.live_run_ids("demo")

    release.set()
    await settle(runner)
    assert "[stop] backend stopped during 10-extract; run interrupted" in world.text(state.run_id, "run.log")


async def test_a_run_stopped_before_its_first_step_still_logs_the_stop(world):
    """A task cancelled before its first step never runs its own except arm,
    so the supervisor, never cancelled itself, writes the line."""
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await runner.stop(timeout_s=5)  # before the supervisor has run at all

    assert runner.live_run_ids("demo") == set()
    log = world.text(state.run_id, "run.log")
    assert "[stop] backend stopped before its next stage began; run interrupted" in log
    assert world.read(state.run_id).status == "interrupted"


async def test_a_resume_after_a_stop_before_the_first_attempt_writes_no_interrupted_section(world):
    """P18: a stage that the stop left with no attempt gets no (INTERRUPTED)
    section at resume: it would tell of an attempt that never started."""
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await runner.stop(timeout_s=5)
    stopped = world.read(state.run_id)
    assert stopped.stages[0].status == "pending" and stopped.stages[0].attempts == 0

    world.queue(finished(), finished())
    again = world.manager()
    await again.resume("demo", "extractor", state.run_id, USER)
    await settle(again)
    final = world.read(state.run_id)
    assert final.status == "finished" and final.stages[0].attempts == 1
    report = world.text(state.run_id, "run-report.md")
    assert "(INTERRUPTED)" not in report
    assert "The backend stopped during this attempt" not in report


async def test_no_run_starts_or_resumes_once_the_backend_is_stopping(world):
    """W3: an Assistant turn still in flight could start a run after stop();
    nothing would cancel it."""
    world.queue(fail_stage("tried", "needed"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    await runner.stop()

    with pytest.raises(PathError) as started:
        await runner.start("demo", "extractor", USER)
    assert started.value.code == "backend_stopping"
    with pytest.raises(PathError) as resumed:
        await runner.resume("demo", "extractor", state.run_id, USER)
    assert resumed.value.code == "backend_stopping"
    assert len(world.store.list_runs("demo", "extractor")) == 1


async def test_a_resume_after_a_cancel_reports_the_cancel_not_an_older_failure(world):
    """W2: `reason` belongs to the latest attempt. A cancelled attempt used to
    inherit attempt 1's "Tried … Needed …", and the next resume reported it
    as the cancel's message."""
    world.queue(fail_stage("the old approach", "an old need"))
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    world.queue(hanging("second attempt"))
    await runner.resume("demo", "extractor", state.run_id, USER)
    await world.log_has(state.run_id, "[message] 10-extract second attempt")
    await runner.cancel("demo", "extractor", state.run_id)

    world.queue(finished(), finished())
    await runner.resume("demo", "extractor", state.run_id, USER)
    await settle(runner)

    resume = world.text(state.run_id, "10-extract/prompt-3.md").split("This is attempt")[1]
    assert (
        "Attempt 2 ended because the run was cancelled (ended_by: cancelled). "
        "Its message: Cancelled by the user"
    ) in resume
    assert "an old need" not in resume


async def test_a_key_that_copilot_prints_never_reaches_the_log_or_the_report(world):
    """Phase 8B security I-4, for Copilot: a configured key in a message of
    Copilot, in a command's output and in the stage's own report is
    `[redacted]` in run.log and in run-report.md."""
    world.config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    world.queue(
        [
            say(f"I found {KEY} in a file."),
            shell("python", "-c", f"print({KEY!r})"),
            *finished(report=f"printed {KEY} and moved on"),
        ],
        finished(),
    )
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)

    assert world.read(state.run_id).status == "finished"
    log = world.text(state.run_id, "run.log")
    report = world.text(state.run_id, "run-report.md")
    assert KEY not in log and KEY not in report
    assert "[redacted]" in log and "[redacted]" in report


async def test_a_key_in_copilots_error_is_not_stored_in_the_run_records(world):
    world.config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key=KEY))
    world.queue([{"stderr": f"Error: the server echoed {KEY} back"}, {"exit": 1}])
    runner = world.manager()
    state = await runner.start("demo", "extractor", USER)
    await settle(runner)
    final = world.read(state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "copilot_error"
    assert "[redacted]" in (final.reason or "")
    for name in ("run.json", "run.log", "run-report.md"):
        assert KEY not in world.text(state.run_id, name), name
