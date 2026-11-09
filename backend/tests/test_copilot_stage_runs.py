"""Agent runs through Copilot, end to end through the HTTP API
(copilot-local design §8.2; the Phase 2 exit criterion, with the fake
Copilot in place of the model).

Real: the API, the store, the run manager, the stage prompt, the Copilot
runner and its Job Object, the `wocai` command and the exchange of each
attempt, real subprocesses and real files. Not real: Copilot (the fake
Copilot). In most tests the app runs on the test's event loop (an ASGI
transport), and so does the exchange. The last test runs one stage through
the real app under uvicorn with its lifespan (`live_app`).
The projects root has a space and non-ASCII letters in its name, and so has
the wired input (Review Focus 3).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import (
    WOCAI_EXE,
    fail_stage,
    finish_stage,
    queue_runs,
    say,
    shell,
    live_app,
    use_fake_copilot,
    write,
)
from wocai.copilot import runner as runner_module
from wocai.copilot.exchange import Exchange
from wocai.main import create_app
from wocai.store.attempts import AttemptStore

BROKEN = "import sys\nrows = ['a', 'b']\nopen(sys.argv[1] + '/10-items.csv', 'w').write(rows)\n"
FIXED = (
    "import sys\nrows = ['a', 'b']\n"
    "open(sys.argv[1] + '/10-items.csv', 'w', encoding='utf-8').write('\\n'.join(rows) + '\\n')\n"
    "print(sys.prefix)\n"
)
REPORT = (
    "import sys\nrows = open(sys.argv[1], encoding='utf-8').read().split()\n"
    "open(sys.argv[2], 'w', encoding='utf-8').write(f'# Report\\n\\n{len(rows)} items.\\n')\n"
)
INPUT_NAME = "raport ştiinţific.csv"


def stage_10() -> list[dict]:
    """Write a script, run it, see it crash, fix it, run it again, finish:
    SPEC §5's self-recovery, done by the fake Copilot."""
    return [
        say("I write the build script."),
        write("build.py", BROKEN),
        shell("python", "build.py", "{run_dir}"),
        write("build.py", FIXED),
        shell("python", "build.py", "{run_dir}"),
        *finish_stage(
            "{run_dir}/10-items.csv",
            report="Wrote the item list. The first build script passed a list to write(); "
            "I fixed it to join the rows and ran it again.",
        ),
    ]


def stage_20() -> list[dict]:
    """Read what stage 10 made, write the report, finish."""
    return [
        shell("python", "-c", REPORT, "{run_dir}/10-items.csv", "{run_dir}/report.md"),
        *finish_stage("{run_dir}/report.md", report="Reported on 2 items."),
    ]


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "Ana Maria" / "Wocai ş"
    projects.mkdir(parents=True)
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    script = use_fake_copilot(monkeypatch, tmp_path)
    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        agent = await http.post(
            "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
        )
        agent_id = agent.json()["node_id"]
        for name in ("extract", "report"):
            done = await http.post("/api/projects/demo/agents/extractor/stages", json={"name": name})
            assert done.status_code == 200, done.text
        imported = await http.post(
            "/api/projects/demo/files",
            data={"x": "0", "y": "200"},
            files={"uploads": (INPUT_NAME, b"a\nb\n", "text/csv")},
        )
        input_id = next(
            node["id"] for node in imported.json()["project"]["canvas"]["nodes"] if node["type"] == "input"
        )
        edge = await http.post(
            "/api/projects/demo/edges", json={"source": input_id, "target": agent_id, "type": "data_in"}
        )
        assert edge.status_code == 200, edge.text
        settings = await http.patch(
            "/api/projects/demo/agents/extractor/settings",
            json={
                "model": "gpt-test",
                "time_limit_minutes": 5,
                "outputs": [{"name": "report.md", "description": "The report."}],
            },
        )
        assert settings.status_code == 200, settings.text
        yield http, app, script, projects / "demo", agent_id


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def read_run(http, run_id: str) -> dict:
    return (await http.get(f"/api/projects/demo/agents/extractor/runs/{run_id}")).json()


async def test_a_two_stage_run_recovers_from_a_crash_and_its_output_resolves(world):
    http, app, script, root, agent_id = world
    queue_runs(script, [stage_10(), stage_20()])
    canvas_before = (root / "canvas.json").read_bytes()

    started = await http.post("/api/projects/demo/agents/extractor/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    assert started.json()["model"] == "gpt-test"
    await settle(app)

    final = await read_run(http, run_id)
    assert final["status"] == "finished", final["reason"]
    assert [stage["status"] for stage in final["stages"]] == ["finished", "finished"]
    assert [stage["ended_by"] for stage in final["stages"]] == ["finish_stage", "finish_stage"]
    assert [stage["time_limit_s"] for stage in final["stages"]] == [300, 300]
    assert final["stages"][0]["outputs"] == [f"agents/extractor/runs/{run_id}/10-items.csv"]
    run_folder = root / "agents/extractor/runs" / run_id

    # The crash happened, it reached the log, and the fixed script ran with
    # the venv's Python.
    log = (run_folder / "run.log").read_text(encoding="utf-8")
    assert "TypeError" in log
    assert ".venv" in log
    assert "[message] 10-extract I write the build script." in log
    assert "[output] 10-extract shell:" in log
    assert (root / "agents/extractor/workspace/build.py").read_text(encoding="utf-8") == FIXED
    assert (run_folder / "10-items.csv").read_text(encoding="utf-8") == "a\nb\n"

    # Each stage folder holds what the stage was told and Copilot's session.
    for stage in ("10-extract", "20-report"):
        assert (run_folder / stage / "prompt.md").is_file()
        assert (run_folder / stage / "copilot-session.md").is_file()
    assert [stage["session_file"] for stage in final["stages"]] == [
        "10-extract/copilot-session.md",
        "20-report/copilot-session.md",
    ]
    first_prompt = (run_folder / "10-extract/prompt.md").read_text(encoding="utf-8")
    assert str(root / "files" / INPUT_NAME) in first_prompt
    second_prompt = (run_folder / "20-report/prompt.md").read_text(encoding="utf-8")
    assert str(run_folder / "10-items.csv") in second_prompt

    # The model of the agent reached Copilot.
    argv = json.loads((run_folder / "20-report" / "argv.json").read_text(encoding="utf-8"))
    assert argv[argv.index("--model") + 1] == "gpt-test"

    # The report reads truthfully: both sections, the agent's own words, how
    # each stage ended, no spend.
    report = (run_folder / "run-report.md").read_text(encoding="utf-8")
    assert "## Stage 10 —" in report and "## Stage 20 —" in report
    assert "passed a list to write()" in report
    assert "ended: the agent ran wocai finish-stage" in report
    assert "Copilot model: gpt-test" in report
    assert "tokens" not in report and "iterations" not in report

    # The run never wrote the canvas; the Output resolves to this run's file.
    assert (root / "canvas.json").read_bytes() == canvas_before
    view = (await http.get("/api/projects/demo")).json()
    nodes = {node["id"]: node for node in view["canvas"]["nodes"]}
    output = nodes[f"out:{agent_id}:report.md"]
    assert output["status"] == "ok"
    assert output["resolved_path"] == f"agents/extractor/runs/{run_id}/report.md"


async def test_the_stage_exchange_and_the_run_records_carry_the_runs_author(world, monkeypatch):
    """Carried from Task 4. The stage toolset writes nothing and so makes no
    history entry: finish_stage and fail_stage only give the run its result,
    which the run manager writes to run.json (a trail write, which has no
    history entry either). So the test checks the three places where the
    author shows: the grant of the attempt's exchange is the run's author,
    the run's own writes (the prompt files) are history entries of the run
    that cannot be undone, and run.json carries the stage's result."""
    http, app, script, root, _ = world
    grants = []

    class Spy(Exchange):
        def __init__(self, attempts, folder, grant, **options) -> None:
            grants.append(grant)
            super().__init__(attempts, folder, grant, **options)

    monkeypatch.setattr(runner_module, "Exchange", Spy)
    queue_runs(script, [[write("{run_dir}/a.md", "a"), *finish_stage("{run_dir}/a.md")], stage_20()])
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)

    assert [(grant.kind, grant.author.kind, grant.author.id) for grant in grants] == [
        ("stage", "agent_run", run_id),
        ("stage", "agent_run", run_id),
    ]
    prompts = [
        entry
        for entry in app.state.store.history("demo").entries
        if any(path.endswith("/prompt.md") for path in entry.paths)
    ]
    assert len(prompts) == 2
    assert {(entry.author.kind, entry.author.id) for entry in prompts} == {("agent_run", run_id)}
    assert not any(entry.reversible for entry in prompts)
    final = await read_run(http, run_id)
    assert final["stages"][0]["outputs"] == [f"agents/extractor/runs/{run_id}/a.md"]
    assert final["stages"][0]["ended_by"] == "finish_stage"


async def test_a_resume_after_fail_stage_runs_only_the_failed_stage(world):
    http, app, script, root, _ = world
    queue_runs(script, [stage_10(), fail_stage("read the items", "a longer item list")])
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    failed = await read_run(http, run_id)
    assert failed["status"] == "failed"
    assert failed["stages"][1]["ended_by"] == "fail_stage"
    assert "a longer item list" in failed["reason"]

    queue_runs(script, [stage_20()])
    resumed = await http.post(f"/api/projects/demo/agents/extractor/runs/{run_id}/resume")
    assert resumed.status_code == 200, resumed.text
    await settle(app)

    final = await read_run(http, run_id)
    assert final["status"] == "finished", final["reason"]
    assert [stage["attempts"] for stage in final["stages"]] == [1, 2]
    assert json.loads(script.read_text(encoding="utf-8"))["runs"] == []
    run_folder = root / "agents/extractor/runs" / run_id
    again = (run_folder / "20-report/prompt-2.md").read_text(encoding="utf-8")
    assert "This is attempt 2 at this stage." in again
    assert "a longer item list" in again
    # The first attempt's files stay: that trail is the point.
    assert (run_folder / "20-report/prompt.md").is_file()
    assert final["stages"][1]["session_file"] == "20-report/copilot-session-2.md"
    report = (run_folder / "run-report.md").read_text(encoding="utf-8")
    assert report.count("## Stage 20 —") == 2
    assert "(FAILED)" in report


async def test_a_stage_that_ends_without_finish_stage_fails_the_run(world):
    """Review Focus 1, through the run manager: never "finished"."""
    http, app, script, root, _ = world
    queue_runs(script, [[say("All done!")]])
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    final = await read_run(http, run_id)
    assert final["status"] == "failed"
    assert final["stages"][0]["ended_by"] == "no_result"
    assert "All done!" in final["reason"]
    assert final["stages"][1]["status"] == "pending"


async def test_a_copilot_error_fails_the_run_with_its_text(world):
    """Review Focus 4, through the run manager."""
    http, app, script, root, _ = world
    queue_runs(script, [[{"stderr": "Error: not logged in"}, {"exit": 1}]])
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    final = await read_run(http, run_id)
    assert final["status"] == "failed"
    assert final["stages"][0]["ended_by"] == "copilot_error"
    assert final["reason"] == "Error: not logged in"


async def test_a_stage_run_copies_the_earlier_results_and_runs_one_stage(world):
    http, app, script, root, _ = world
    queue_runs(script, [stage_10(), stage_20()])
    source = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    assert (await read_run(http, source))["status"] == "finished"

    queue_runs(script, [stage_20()])
    started = await http.post("/api/projects/demo/agents/extractor/stage-runs", json={"stage": "20-report"})
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    await settle(app)

    final = await read_run(http, run_id)
    assert final["status"] == "finished", final["reason"]
    assert final["kind"] == "stage"
    assert final["stage_run"]["source"] == source
    run_folder = root / "agents/extractor/runs" / run_id
    assert (run_folder / "10-items.csv").read_text(encoding="utf-8") == "a\nb\n"
    prompt = (run_folder / "20-report/prompt.md").read_text(encoding="utf-8")
    assert "This is a stage run" in prompt
    assert f"copied from run {source}" in prompt
    assert str(run_folder / "10-items.csv") in prompt


async def test_one_stage_through_the_real_app_under_uvicorn(tmp_path: Path, monkeypatch):
    """The whole app with its lifespan: a refusal of the toolset is exit 1
    with its message, a good call finishes the stage, and a call with the
    stage's environment after the stage ended is exit 3: the attempt folder
    is gone. The environment has no address and no token of the app."""
    projects = tmp_path / "Ana Maria" / "Wocai ş"
    projects.mkdir(parents=True)
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    keep = (
        "import json, os; json.dump({k: v for k, v in os.environ.items() if k.startswith('WOCAI_')}"
        ", open('wocai-env.json', 'w'))"
    )
    use_fake_copilot(
        monkeypatch,
        tmp_path,
        [[
            shell("python", "-c", keep),
            *finish_stage("{run_dir}/out.md", report="First try."),
            write("{run_dir}/out.md", "# Out\n"),
            *finish_stage("{run_dir}/out.md", report="Wrote out.md."),
        ]],
    )
    app = create_app()
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=30) as http:
            await http.post("/api/projects", json={"name": "demo"})
            await http.post("/api/projects/demo/agents", json={"name": "x", "position": {"x": 0, "y": 0}})
            await http.post("/api/projects/demo/agents/x/stages", json={"name": "only"})
            run_id = (await http.post("/api/projects/demo/agents/x/runs")).json()["run_id"]
            final: dict = {}
            for _ in range(1200):
                final = (await http.get(f"/api/projects/demo/agents/x/runs/{run_id}")).json()
                if final["status"] not in ("running", "pending"):
                    break
                await asyncio.sleep(0.05)
            kept = json.loads((projects / "demo/agents/x/workspace/wocai-env.json").read_text(encoding="utf-8"))
            late = subprocess.run(
                [str(WOCAI_EXE), "finish-stage", "--report", "Late."],
                env={**os.environ, **kept},
                capture_output=True,
                encoding="utf-8",
                timeout=60,
            )
    assert final["status"] == "finished", final["reason"]
    assert final["stages"][0]["outputs"] == [f"agents/x/runs/{run_id}/out.md"]
    assert "WOCAI_URL" not in kept and "WOCAI_TOKEN" not in kept
    assert Path(kept["WOCAI_CALLS"]).parent.parent == (tmp_path / "config" / "attempts").absolute()
    assert kept["WOCAI_PROJECT"] == "demo"
    assert AttemptStore(tmp_path / "config").folders() == []
    log = (projects / "demo/agents/x/runs" / run_id / "run.log").read_text(encoding="utf-8")
    assert "is not on disk" in log
    assert "Wrote out.md." in (projects / "demo/agents/x/runs" / run_id / "run-report.md").read_text(encoding="utf-8")
    assert late.returncode == 3, late.stderr
    assert "ended" in late.stderr
