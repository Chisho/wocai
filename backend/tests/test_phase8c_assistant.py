"""Phase 8C: the Assistant's run_script and sync_environment, under the fake LLM.

The real app, store, run manager, environment manager and script worker;
the model is the only stand-in. The first test is the user flow: edit
requirements.in, sync, write a script, run it, read its output — then undo
the turn. No token is spent.
"""

import json
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, from_last_result, say, tool
from tests.phase_harness import drain, make_world, settle
from wocai.runtime.worker_client import WorkerUnavailable
from wocai.store.author import Author
from wocai.store.layout import DEFAULT_REQUIREMENTS, ENV_IN, ENV_TXT

PROJECT = "phase8c"
SCRIPT = (
    "from tinyprint import VERSION\nprint('v', VERSION)\n"
    "import sys\nsys.stderr.write('e' * 9000)\n"
)


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    async for http, app, adapters, root in make_world(tmp_path, monkeypatch, PROJECT):
        created = await http.post(f"/api/projects/{PROJECT}/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
        assert created.status_code == 200, created.text
        yield http, app, adapters, root


def on_disk(root: Path, relpath: str) -> str:
    return (root / "projects" / PROJECT / relpath).read_text(encoding="utf-8")


def tool_results(model: ScriptedModel, name: str) -> list[str]:
    """The content of every result of tool `name` the model received, in order."""
    conversation = model.calls[-1]
    names = {call.id: call.name for m in conversation if m.role == "assistant" for call in m.tool_calls}
    return [m.content or "" for m in conversation if m.role == "tool" and names.get(m.tool_call_id) == name]


async def run_turn(http, app, text: str) -> dict:
    queue = app.state.hub.subscribe(PROJECT)
    started = await http.post(f"/api/projects/{PROJECT}/assistant/turns", json={"text": text})
    assert started.status_code == 200, started.text
    await settle(app)
    frames = drain(queue)
    app.state.hub.unsubscribe(PROJECT, queue)
    turn_id = started.json()["turn_id"]
    turns = (await http.get(f"/api/projects/{PROJECT}/assistant/turns")).json()["turns"]
    turn = next(t for t in turns if t["turn_id"] == turn_id)
    assert turn["status"] == "finished", turn["reason"]
    last = [f for f in frames if f["type"] == "assistant.changed"][-1]["payload"]
    turn["steps"] = last["steps"]
    return turn


def result_step(turn: dict, name: str) -> dict:
    return next(s for s in turn["steps"] if s["kind"] == "tool_result" and s["tool"] == name)


async def test_the_assistant_edits_syncs_runs_and_reads_the_output(world):
    http, app, adapters, root = world
    pins_before = on_disk(root, ENV_TXT)
    assistant = ScriptedModel(
        [
            tool("write_file", path=ENV_IN, text="tinyprint\n"),
            tool("sync_environment"),
            tool("write_file", path="agents/a/workspace/v.py", text=SCRIPT),
            tool("run_script", path="agents/a/workspace/v.py"),
            from_last_result(lambda run: tool("read_file", path=run["stdout_path"])),
            say("Done."),
        ]
    )
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "use tinyprint")

    sync = json.loads(tool_results(assistant, "sync_environment")[0])
    assert sync["state"] == "ready" and sync["ok"] is True
    assert "added tinyprint==2.0" in sync["pins_diff"]
    assert sync["log_path"].startswith("environment/logs/")
    assert 0 < len(sync["log_tail"]) <= 4000

    run = json.loads(tool_results(assistant, "run_script")[0])
    assert run["status"] == "finished" and run["ended"] == "exit"
    assert run["exit_code"] == 0 and run["stdout_tail"] == "v 2.0\n"
    assert len(run["stderr_tail"]) == 4000
    folder = f"agents/a/runs/{run['run_id']}"
    assert run["stdout_path"] == f"{folder}/stdout.txt"
    assert run["stderr_path"] == f"{folder}/stderr.txt"
    assert run["made"] == []
    assert "v 2.0" in tool_results(assistant, "read_file")[0]
    assert on_disk(root, run["stdout_path"]) == "v 2.0\n"

    assert "synced the environment" in turn["changelog"]
    assert "ran agents/a/workspace/v.py" in turn["changelog"]

    undone = await http.post(f"/api/projects/{PROJECT}/history/undo-turn", json={"turn_id": turn["turn_id"]})
    assert undone.status_code == 200, undone.text
    assert on_disk(root, ENV_IN) == DEFAULT_REQUIREMENTS
    assert on_disk(root, ENV_TXT) == pins_before
    # The script run's output is the run's record, not the turn's: it stays.
    assert on_disk(root, f"{folder}/stdout.txt") == "v 2.0\n"


async def test_run_script_on_a_path_outside_an_agent_is_a_tool_error(world):
    http, app, adapters, _ = world
    assistant = ScriptedModel([tool("run_script", path="files/x.py"), say("It is not an agent's script.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "run files/x.py")
    assert result_step(turn, "run_script")["is_error"]
    assert "run_script runs a .py file under agents/<agent>/." in tool_results(assistant, "run_script")[0]
    assert not (await http.get(f"/api/projects/{PROJECT}/agents/a/runs")).json()["runs"]


async def test_sync_environment_during_a_run_is_a_tool_error_naming_the_run(world):
    http, app, adapters, _ = world
    slow = "agents/a/workspace/slow.py"
    written = await http.put(f"/api/projects/{PROJECT}/file?path={slow}", json={"text": "import time\ntime.sleep(3)\n"})
    assert written.status_code == 200, written.text
    state = await app.state.runs.start_script(PROJECT, "a", slow, [], Author())
    assistant = ScriptedModel([tool("sync_environment"), say("A run holds the project.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "sync")
    assert result_step(turn, "sync_environment")["is_error"]
    content = tool_results(assistant, "sync_environment")[0]
    assert f"a/{state.run_id}" in content and "in progress" in content
    assert "synced the environment" not in turn["changelog"]


async def test_a_worker_failure_is_a_tool_error_not_a_failed_turn(world, monkeypatch):
    http, app, adapters, _ = world
    script = "agents/a/workspace/ok.py"
    written = await http.put(f"/api/projects/{PROJECT}/file?path={script}", json={"text": "print('ok')\n"})
    assert written.status_code == 200, written.text

    async def down(**kwargs):
        raise WorkerUnavailable("connection refused")

    monkeypatch.setattr(app.state.runs._executor, "run", down)
    assistant = ScriptedModel([tool("run_script", path=script), say("The worker is down.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "run ok.py")  # asserts the turn finished
    assert result_step(turn, "run_script")["is_error"]
    content = tool_results(assistant, "run_script")[0]
    assert "The script worker is not available" in content and "connection refused" in content
