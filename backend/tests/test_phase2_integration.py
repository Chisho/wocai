"""Phase 2's exit criterion, minus the live model (SPEC §13, §15).

Everything here is the real thing — the API, the store, canvas.json, the run
manager, the loop, the toolset, the scope gate, the script worker, real
subprocesses, real files on disk. The model is scripted, which is what makes
the run deterministic and free.
"""

import asyncio
import re
from pathlib import Path

import httpx
import pytest

from tests.env_helpers import created_env
from tests.fake_llm import ScriptedModel, fail, finish, tool
from wocai.main import create_app
from wocai.models.manager import ModelManager
from wocai.store.config import ConfigStore, ModelEntry

BROKEN = "rows = ['a', 'b']\nopen('10-items.csv', 'w').write(rows)\n"
FIXED = (
    "import sys\nrows = ['a', 'b']\nopen('10-items.csv', 'w').write('\\n'.join(rows) + '\\n')\n"
    "print(sys.prefix)\n"
)


def with_run_folder(make_reply):
    def reply(messages):
        found = re.search(r"run folder for this run is (\S+)", messages[1].content or "")
        assert found, "the stage context no longer names the run folder"
        return make_reply(found.group(1).rstrip("."))

    return reply


class OneModel(ModelManager):
    def __init__(self, config, adapter):
        super().__init__(config=config)
        self._adapter = adapter

    def adapter_for(self, label: str):
        return self._adapter


@pytest.fixture
def script() -> ScriptedModel:
    return ScriptedModel(
        [
            # Stage 10: write a script, run it, watch it crash, fix it, rerun,
            # finish. This is SPEC §5's self-recovery, played out for real.
            with_run_folder(lambda run: tool("write_file", path=f"{run}/build.py", text=BROKEN)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/build.py")),
            with_run_folder(lambda run: tool("write_file", path=f"{run}/build.py", text=FIXED)),
            with_run_folder(lambda run: tool("run_script", path=f"{run}/build.py")),
            with_run_folder(
                lambda run: finish(
                    [f"{run}/10-items.csv"],
                    "Wrote the item list. The first build script passed a list to "
                    "write(); I fixed it to join the rows and reran.",
                )
            ),
            # Stage 20: read what stage 10 produced, write the report.
            with_run_folder(lambda run: tool("read_file", path=f"{run}/10-items.csv")),
            with_run_folder(
                lambda run: tool(
                    "write_file", path=f"{run}/report.md", text="# Report\n\n2 items.\n"
                )
            ),
            with_run_folder(lambda run: finish([f"{run}/report.md"], "Reported on 2 items.")),
        ]
    )


@pytest.fixture
async def app_client(tmp_path: Path, monkeypatch, script):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(ModelEntry(label="fake", base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890"))
    app = create_app(model_manager=OneModel(config, script))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
    async with http:
        yield http, app, tmp_path


async def settle(app) -> None:
    await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def test_a_multi_stage_run_recovers_from_a_crash_and_lands_on_the_canvas(app_client, script):
    http, app, tmp_path = app_client

    # 1. Build the project the way a user would: through the API.
    await http.post("/api/projects", json={"name": "smoke"})
    await created_env(app, "smoke")
    agent = await http.post(
        "/api/projects/smoke/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
    )
    agent_id = agent.json()["node_id"]
    for name in ("extract", "report"):
        assert (
            await http.post("/api/projects/smoke/agents/extractor/stages", json={"name": name})
        ).status_code == 200
    imported = await http.post(
        "/api/projects/smoke/files",
        data={"x": "0", "y": "200"},
        files={"uploads": ("source.csv", b"a\nb\n", "text/csv")},
    )
    input_id = next(
        node["id"]
        for node in imported.json()["project"]["canvas"]["nodes"]
        if node["type"] == "input"
    )
    assert (
        await http.post(
            "/api/projects/smoke/edges",
            json={"source": input_id, "target": agent_id, "type": "data_in"},
        )
    ).status_code == 200
    settings = await http.patch(
        "/api/projects/smoke/agents/extractor/settings",
        json={
            "model": "fake",
            "budgets": {"stage_token_budget": None, "max_iterations": None},
            "outputs": [{"name": "report.md", "description": "The report.", "pin": None}],
        },
    )
    assert settings.status_code == 200, settings.text
    output_id = f"out:{agent_id}:report.md"

    # The Output exists before any run, as a placeholder (SPEC §2).
    nodes = {n["id"]: n for n in (await http.get("/api/projects/smoke")).json()["canvas"]["nodes"]}
    assert nodes[output_id]["status"] == "placeholder"
    canvas_before = (tmp_path / "projects/smoke/canvas.json").read_bytes()

    # 2. Run it.
    started = await http.post("/api/projects/smoke/agents/extractor/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    await settle(app)

    # 3. The run finished, both stages ran, and the crash genuinely happened.
    final = (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished", final["reason"]
    assert [stage["status"] for stage in final["stages"]] == ["finished", "finished"]
    assert script.saw_tool_result_containing("TypeError"), (
        "the deliberately broken script did not crash, so this test proved nothing "
        "about self-recovery"
    )
    # The agent's script ran in the project's environment (Phase 8C).
    assert script.saw_tool_result_containing("/venvs/")

    # 4. The failed attempt is still on disk. That trail is the point (SPEC §5).
    run_folder = tmp_path / "projects/smoke/agents/extractor/runs" / run_id
    assert (run_folder / "build.py").read_text() == FIXED
    assert (run_folder / "10-items.csv").read_text() == "a\nb\n"

    # 5. The report reads truthfully, in the house style.
    report = (run_folder / "run-report.md").read_text()
    assert "## Stage 10 —" in report and "## Stage 20 —" in report
    assert "passed a list to write()" in report  # the agent's own account, verbatim
    assert "iterations" in report

    # 6. run.log recorded the loop, and the crash's traceback under its
    #    result line (R4).
    log = (run_folder / "run.log").read_text()
    assert "[tool_call]" in log and "[iteration]" in log
    assert "    stderr | TypeError: write() argument must be str, not list" in log.splitlines()

    # 7. The canvas tells the truth, and the run never wrote it. The docked
    #    Output resolved to this run's file. The other DECLARED output is a
    #    stage output — on the run's stage state, not a node. The build script
    #    the agent wrote along the way is in Not declared in the Files panel, so nothing that
    #    happened is hidden.
    assert (tmp_path / "projects/smoke/canvas.json").read_bytes() == canvas_before
    view = (await http.get("/api/projects/smoke")).json()
    nodes = {n["id"]: n for n in view["canvas"]["nodes"]}
    assert nodes[output_id]["resolved_path"] == f"agents/extractor/runs/{run_id}/report.md"
    assert nodes[output_id]["status"] == "ok"
    assert [n["type"] for n in view["canvas"]["nodes"]].count("output") == 1
    assert final["stages"][0]["outputs"] == [f"agents/extractor/runs/{run_id}/10-items.csv"]
    assert f"agents/extractor/runs/{run_id}/10-items.csv" not in view["not_declared"]
    assert f"agents/extractor/runs/{run_id}/build.py" in view["not_declared"]

    # 8. No secret anywhere in the project folder (SPEC §3, §8).
    for path in (tmp_path / "projects").rglob("*"):
        if path.is_file():
            assert "api_key" not in path.read_text(errors="ignore")


async def test_the_same_run_resumed_after_a_failure_completes(app_client):
    """SPEC §5: "re-running after a failure resumes from the failed stage".
    Driven through the API, on the same run folder."""
    http, app, tmp_path = app_client

    await http.post("/api/projects", json={"name": "smoke"})
    await created_env(app, "smoke")
    await http.post(
        "/api/projects/smoke/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
    )
    for name in ("extract", "report"):
        await http.post("/api/projects/smoke/agents/extractor/stages", json={"name": name})
    await http.patch(
        "/api/projects/smoke/agents/extractor/settings",
        json={"model": "fake", "budgets": {"stage_token_budget": None, "max_iterations": None}},
    )

    app.state.models._adapter = ScriptedModel([fail("no usable input", "a source file")])
    run_id = (await http.post("/api/projects/smoke/agents/extractor/runs")).json()["run_id"]
    await settle(app)
    assert (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()[
        "status"
    ] == "failed"

    app.state.models._adapter = ScriptedModel(
        [finish([], "Recovered."), finish([], "Second stage.")]
    )
    resumed = await http.post(f"/api/projects/smoke/agents/extractor/runs/{run_id}/resume")
    assert resumed.status_code == 200, resumed.text
    await settle(app)

    final = (await http.get(f"/api/projects/smoke/agents/extractor/runs/{run_id}")).json()
    assert final["status"] == "finished"
    assert final["stages"][0]["attempts"] == 2
    report = (
        tmp_path / "projects/smoke/agents/extractor/runs" / run_id / "run-report.md"
    ).read_text()
    # Both attempts on the record — the failure is not erased by the success.
    assert report.count("## Stage 10 —") == 2
    assert "(FAILED)" in report
