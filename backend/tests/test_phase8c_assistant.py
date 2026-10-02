"""Phase 8C: the Assistant's run_script and sync_environment, under the fake LLM.

The real app, store, run manager, environment manager and script worker;
the model is the only stand-in. The first test is the user flow: edit
requirements.in, sync, write a script, run it, read its output — then undo
the turn. No token is spent.
"""

import asyncio
import json
from pathlib import Path

import pytest

from tests.fake_llm import ScriptedModel, from_last_result, say, tool
from tests.phase_harness import SECRET, drain, make_world, settle
from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ToolCall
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


HELD_SCRIPT = (
    "import pathlib, time\n"
    "while not pathlib.Path('go').exists():\n"
    "    time.sleep(0.05)\n"
)
"""A script that runs until the test makes the file `go` in its run folder."""


async def test_sync_environment_during_a_run_is_a_tool_error_naming_the_run(world):
    http, app, adapters, root = world
    held = "agents/a/workspace/held.py"
    written = await http.put(f"/api/projects/{PROJECT}/file?path={held}", json={"text": HELD_SCRIPT})
    assert written.status_code == 200, written.text
    state = await app.state.runs.start_script(PROJECT, "a", held, [], Author())
    go = root / "projects" / PROJECT / "agents" / "a" / "runs" / state.run_id / "go"

    def release_then_answer(messages):
        # The sync was refused while the script ran: now let it end, so
        # the turn's settle does not wait for the script's time limit.
        go.write_text("")
        return say("A run holds the project.")

    assistant = ScriptedModel([tool("sync_environment"), release_then_answer])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "sync")
    assert result_step(turn, "sync_environment")["is_error"]
    content = tool_results(assistant, "sync_environment")[0]
    assert f"a/{state.run_id}" in content and "in progress" in content
    assert "synced the environment" not in turn["changelog"]
    done = await app.state.runs.wait(PROJECT, "a", state.run_id, timeout_s=60)
    assert done.status == "finished"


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
    assert "agents/a/workspace/ok.py did not run" in turn["changelog"]
    assert "ran agents/a/workspace/ok.py" not in turn["changelog"]


async def test_a_cancelled_turn_does_not_cancel_the_sync_it_waits_for(world, monkeypatch):
    """Fix round 1: the sync is shielded from the turn that waits for it, so
    it still writes its pins, its log and its last view. The sync is held
    until the cancel has landed."""
    http, app, adapters, root = world
    environments = app.state.environments
    logs_before = len((await environments.view(PROJECT)).logs)
    gate = hold_the_sync(app, monkeypatch)
    assistant = ScriptedModel(
        [tool("write_file", path=ENV_IN, text="tinyprint\n"), tool("sync_environment"), say("unreachable")]
    )
    adapters["fake-assistant"] = assistant
    started = await http.post(f"/api/projects/{PROJECT}/assistant/turns", json={"text": "use tinyprint"})
    assert started.status_code == 200, started.text
    await wait_for_live_sync(environments)
    assert environments.live_mode(PROJECT) == "sync"
    cancelled = await app.state.assistant.cancel(PROJECT, started.json()["turn_id"], Author())
    assert cancelled.status == "cancelled"
    assert environments.live_mode(PROJECT) == "sync" and not gate.is_set()
    gate.set()
    await environments.wait_idle(PROJECT)
    assert environments.live_mode(PROJECT) is None
    view = await environments.view(PROJECT)
    assert view.state == "ready"
    assert len(view.logs) == logs_before + 1 and view.logs[0].ok
    assert "tinyprint==2.0" in on_disk(root, ENV_TXT)


async def test_a_sync_with_no_change_records_its_log_and_not_the_pins(world):
    http, app, adapters, _ = world
    assistant = ScriptedModel([tool("sync_environment"), say("Nothing changed.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "sync")
    sync = json.loads(tool_results(assistant, "sync_environment")[0])
    assert sync["pins_diff"] == "no change"
    change = next(c for c in turn["changes"] if c["command"] == "sync_environment")
    assert change["paths"] == [sync["log_path"]]


async def test_the_main_flow_records_the_pins_and_the_log_of_the_sync(world):
    http, app, adapters, _ = world
    assistant = ScriptedModel(
        [tool("write_file", path=ENV_IN, text="tinyprint\n"), tool("sync_environment"), say("Synced.")]
    )
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "use tinyprint")
    sync = json.loads(tool_results(assistant, "sync_environment")[0])
    change = next(c for c in turn["changes"] if c["command"] == "sync_environment")
    assert change["paths"] == [sync["log_path"], ENV_TXT]


async def test_a_key_in_the_arguments_is_a_tool_error_and_starts_no_run(world):
    """The loop redacts a key in a tool call's arguments before dispatch, so
    through a turn the script gets `[redacted]`. The tool refuses a key that
    reaches it by another way: called here without the loop."""
    http, app, adapters, root = world
    script = "agents/a/workspace/args.py"
    await http.put(f"/api/projects/{PROJECT}/file?path={script}", json={"text": "import sys\nprint(sys.argv[1:])\n"})
    toolset = AssistantToolset(
        store=app.state.store, config=app.state.config, user_config=app.state.user_config,
        user="local", runs=app.state.runs,
        environments=app.state.environments, project=PROJECT,
        author=Author(kind="assistant", id="t1"), redact=lambda text: text,
    )
    result = await toolset.dispatch(
        ToolCall(id="c1", name="run_script", arguments=json.dumps({"path": script, "args": [SECRET]}))
    )
    assert result.is_error
    assert "may not hold an API key" in result.content and SECRET not in result.content
    assert not (await http.get(f"/api/projects/{PROJECT}/agents/a/runs")).json()["runs"]
    assert toolset.changes == []

    # Through a turn: the loop redacts the key before the tool sees it.
    assistant = ScriptedModel([tool("run_script", path=script, args=[SECRET]), say("Ran.")])
    adapters["fake-assistant"] = assistant
    await run_turn(http, app, "run it with my key")
    run = json.loads(tool_results(assistant, "run_script")[0])
    assert run["stdout_tail"] == "['[redacted]']\n"
    for path in (root / "projects").rglob("*"):
        if path.is_file():
            assert SECRET not in path.read_text(errors="ignore")


async def test_a_stale_environment_is_a_tool_error_that_names_sync(world):
    http, app, adapters, _ = world
    script = "agents/a/workspace/ok.py"
    await http.put(f"/api/projects/{PROJECT}/file?path={script}", json={"text": "print('ok')\n"})
    await http.put(f"/api/projects/{PROJECT}/file?path={ENV_IN}", json={"text": "tinyprint\n"})
    assert (await app.state.environments.view(PROJECT)).state == "stale"
    assistant = ScriptedModel([tool("run_script", path=script), say("Sync first.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "run ok.py")
    assert result_step(turn, "run_script")["is_error"]
    assert "Sync" in tool_results(assistant, "run_script")[0]
    assert not (await http.get(f"/api/projects/{PROJECT}/agents/a/runs")).json()["runs"]


async def test_a_script_still_running_after_the_wait_comes_back_with_a_note(world, monkeypatch):
    http, app, adapters, root = world
    script = "agents/a/workspace/held.py"
    await http.put(f"/api/projects/{PROJECT}/file?path={script}", json={"text": HELD_SCRIPT})
    # No wait at all: the run is still running when the tool answers.
    monkeypatch.setattr("wocai.assistant.tools.SCRIPT_WAIT_MARGIN_S", -1_000_000)

    def release_then_answer(run):
        (root / "projects" / PROJECT / "agents" / "a" / "runs" / run["run_id"] / "go").write_text("")
        return say("It runs on.")

    assistant = ScriptedModel([tool("run_script", path=script), from_last_result(release_then_answer)])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "run slow.py")
    run = json.loads(tool_results(assistant, "run_script")[0])
    assert run["status"] == "running" and run["exit_code"] is None
    assert run["note"] == "The script is still running. Call get_run_status later."
    assert f"started {script}" in turn["changelog"] and f"ran {script}" not in turn["changelog"]


def hold_the_sync(app, monkeypatch) -> asyncio.Event:
    """Make every sync wait for the returned event before it asks the
    worker, so a test can act while the sync is live."""
    gate = asyncio.Event()
    worker = app.state.environments._worker
    real = worker.sync

    async def held(*args, **kwargs):
        await gate.wait()
        return await real(*args, **kwargs)

    monkeypatch.setattr(worker, "sync", held)
    return gate


async def wait_for_live_sync(environments) -> None:
    for _ in range(1000):
        if environments.live_mode(PROJECT) is not None:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("no sync started")


async def test_undo_turn_waits_for_the_sync_a_cancelled_turn_left(world, monkeypatch):
    """Fix round 2: while the sync of a stopped turn runs, the undo of that
    turn is refused; after it, one undo reverts the whole turn."""
    http, app, adapters, root = world
    environments = app.state.environments
    pins_before = on_disk(root, ENV_TXT)
    logs_before = [log.name for log in (await environments.view(PROJECT)).logs]
    gate = hold_the_sync(app, monkeypatch)
    adapters["fake-assistant"] = ScriptedModel(
        [tool("write_file", path=ENV_IN, text="tinyprint\n"), tool("sync_environment"), say("unreachable")]
    )
    started = await http.post(f"/api/projects/{PROJECT}/assistant/turns", json={"text": "use tinyprint"})
    turn_id = started.json()["turn_id"]
    await wait_for_live_sync(environments)
    cancelled = await app.state.assistant.cancel(PROJECT, turn_id, Author())
    assert cancelled.status == "cancelled"
    assert "started to sync the environment (it continues after the stop)" in cancelled.changelog

    refused = await http.post(f"/api/projects/{PROJECT}/history/undo-turn", json={"turn_id": turn_id})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "environment_busy"
    assert on_disk(root, ENV_IN) == "tinyprint\n"

    gate.set()
    await environments.wait_idle(PROJECT)
    assert "tinyprint==2.0" in on_disk(root, ENV_TXT)
    undone = await http.post(f"/api/projects/{PROJECT}/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert on_disk(root, ENV_IN) == DEFAULT_REQUIREMENTS
    assert on_disk(root, ENV_TXT) == pins_before
    # A sync log is a record (NEVER_UNDOABLE): the undo leaves it.
    logs_after = [log.name for log in (await environments.view(PROJECT)).logs]
    assert len(logs_after) == len(logs_before) + 1 and set(logs_before) <= set(logs_after)
    turn_range = (await http.get(f"/api/projects/{PROJECT}/history/turns/{turn_id}")).json()
    assert turn_range["undone"] is True


async def test_undo_and_redo_of_an_environment_edit_are_refused_during_a_users_sync(world, monkeypatch):
    """requirements.in is what the live sync reads: an undo or a redo that
    changes a file under environment/ waits for the sync to end."""
    http, app, _, _ = world
    for text in ("needsdep\n", "tinyprint\n"):
        put = await http.put(f"/api/projects/{PROJECT}/file?path={ENV_IN}", json={"text": text})
        assert put.status_code == 200, put.text
    assert (await http.post(f"/api/projects/{PROJECT}/history/undo", json={})).status_code == 200
    gate = hold_the_sync(app, monkeypatch)
    synced = await http.post(f"/api/projects/{PROJECT}/environment/sync", json={"update": False})
    assert synced.status_code == 200, synced.text
    await wait_for_live_sync(app.state.environments)
    for route in ("undo", "redo"):
        refused = await http.post(f"/api/projects/{PROJECT}/history/{route}", json={})
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "environment_busy", route
    gate.set()
    await app.state.environments.wait_idle(PROJECT)
    assert (await http.post(f"/api/projects/{PROJECT}/history/undo", json={})).status_code == 200


async def test_an_unrelated_undo_and_redo_are_allowed_during_the_sync_of_a_new_project(world, monkeypatch):
    """The Sync that creating a project starts can take minutes. An undo
    of an edit outside environment/, by the user, does not wait for it."""
    http, app, _, _ = world
    gate = hold_the_sync(app, monkeypatch)
    created = await http.post("/api/projects", json={"name": "fresh"})
    assert created.status_code == 200, created.text
    environments = app.state.environments
    assert environments.live_mode("fresh") == "sync"
    agent = await http.post("/api/projects/fresh/agents", json={"name": "b", "position": {"x": 0, "y": 0}})
    assert agent.status_code == 200, agent.text
    for route in ("undo", "redo"):
        allowed = await http.post(f"/api/projects/fresh/history/{route}", json={})
        assert allowed.status_code == 200, (route, allowed.text)
    assert environments.live_mode("fresh") == "sync"
    gate.set()
    await environments.wait_idle("fresh")


async def test_an_undo_of_the_turn_that_started_the_live_sync_is_refused(world, monkeypatch):
    """The turn's entries outside environment/ are refused too: the sync
    writes the pins with the turn's author when it ends, and an undo before
    that would split the turn into two undo steps."""
    http, app, adapters, _ = world
    environments = app.state.environments
    gate = hold_the_sync(app, monkeypatch)
    adapters["fake-assistant"] = ScriptedModel(
        [tool("write_file", path="files/notes.md", text="notes\n"), tool("sync_environment"), say("unreachable")]
    )
    started = await http.post(f"/api/projects/{PROJECT}/assistant/turns", json={"text": "notes, then sync"})
    turn_id = started.json()["turn_id"]
    await wait_for_live_sync(environments)
    assert environments.live_author(PROJECT) == Author(kind="assistant", id=turn_id)
    cancelled = await app.state.assistant.cancel(PROJECT, turn_id, Author())
    assert cancelled.status == "cancelled"
    for route, body in (("undo", {}), ("undo-turn", {"turn_id": turn_id})):
        refused = await http.post(f"/api/projects/{PROJECT}/history/{route}", json=body)
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "environment_busy", route
    gate.set()
    await environments.wait_idle(PROJECT)
    undone = await http.post(f"/api/projects/{PROJECT}/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text



async def test_run_script_arguments_over_the_caps_are_a_tool_error(world):
    http, app, adapters, _ = world
    script = "agents/a/workspace/ok.py"
    await http.put(f"/api/projects/{PROJECT}/file?path={script}", json={"text": "print('ok')\n"})
    assistant = ScriptedModel([tool("run_script", path=script, args=["a"] * 257), say("Too many.")])
    adapters["fake-assistant"] = assistant
    turn = await run_turn(http, app, "run ok.py with many arguments")
    assert result_step(turn, "run_script")["is_error"]
    assert "at most 256 arguments" in tool_results(assistant, "run_script")[0]
    assert not (await http.get(f"/api/projects/{PROJECT}/agents/a/runs")).json()["runs"]
