"""Assistant turns through Copilot, end to end through the HTTP API
(copilot-local design §8.3).

Real: the app (`create_app`) under uvicorn (`live_app`), its routes and its
error mapping, the store, the file watcher, the run manager, the Assistant
service and toolset, the Copilot runner and its Job Object, the `wocai`
command and the exchange of each turn, real subprocesses and real files. Not real: Copilot (the fake
Copilot). The projects root has a space and non-ASCII letters in its name
(Review Focus 3).
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from tests.copilot_helpers import (
    WOCAI_EXE,
    attempt_folders,
    final,
    finish_stage,
    live_app,
    queue_runs,
    shell,
    use_fake_copilot,
    write,
)
from tests.test_copilot_runner import alive
from wocai.copilot.runner import SANDBOX_FLAGS
from wocai.main import create_app
from wocai.store.attempts import AttemptStore
from wocai.store.config import AppSettings, ConfigStore, Defaults

SOUL = "# Extractor\n\nYou read PDF files and list the requirements in them.\n"
ATTACHMENT = "raport ştiinţific.txt"


def build_actions() -> list[dict]:
    return [
        shell("wocai", "add-node", "--type", "agent", "--name", "extractor"),
        write("agents/extractor/soul.md", SOUL),
        shell("wocai", "add-node", "--type", "stage", "--agent", "extractor", "--name", "extract"),
        final("Done."),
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
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            created = await http.post("/api/projects", json={"name": "demo"})
            assert created.status_code == 200, created.text
            yield http, script, projects / "demo"
            # No turn or run may outlive the test: the server stops next.
            await wait_idle(http)


async def wait_idle(http: httpx.AsyncClient) -> None:
    for _ in range(600):
        turns = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
        if all(turn["status"] != "running" for turn in turns):
            return
        await asyncio.sleep(0.05)


async def start_turn(http: httpx.AsyncClient, text: str, attachments: list[str] | None = None) -> str:
    started = await http.post(
        "/api/projects/demo/assistant/turns", json={"text": text, "attachments": attachments or []}
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    return started.json()["turn_id"]


async def wait_turn(http: httpx.AsyncClient, turn_id: str, seconds: float = 60) -> dict:
    deadline = time.monotonic() + seconds
    while True:
        turns = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
        turn = next(t for t in turns if t["turn_id"] == turn_id)
        if turn["status"] != "running":
            return turn
        assert time.monotonic() < deadline, f"turn {turn_id} did not end in {seconds} s"
        await asyncio.sleep(0.05)


async def history(http: httpx.AsyncClient) -> list[dict]:
    return (await http.get("/api/projects/demo/history")).json()["entries"]


def tree(root: Path) -> dict[str, bytes]:
    """The files of the project that a turn can change: all but the store's
    own (history/, assistant/) and the fake's own pid file."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.relative_to(root).parts[0] not in ("history", "assistant")
    }


def node_paths(project: dict) -> list[str]:
    return sorted(node["path"] for node in project["canvas"]["nodes"])


async def test_turn_builds_an_agent(world):
    http, script, root = world
    queue_runs(script, [build_actions()])
    turn_id = await start_turn(http, "Make an extractor agent.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert turn["reply_text"] == "Done."
    project = (await http.get("/api/projects/demo")).json()
    assert "agents/extractor" in node_paths(project)
    assert "agents/extractor/workflow/10-extract" in node_paths(project)
    assert (root / "agents/extractor/soul.md").read_text(encoding="utf-8") == SOUL
    # The changes are the toolset's and the turn's direct edit.
    # In the order that Copilot worked: the soul before the stage.
    commands = [change["command"] for change in turn["changes"]]
    assert commands == ["CreateAgent", "WriteFile", "CreateStage"]
    assert turn["changes"][1]["paths"] == ["agents/extractor/soul.md"]
    assert turn["changelog"] == "added Agent 'extractor' + 1 stage, wrote soul.md"
    # Each Copilot event is a line of assistant.log, after the turn's id.
    trail = (root / "assistant/assistant.log").read_text(encoding="utf-8")
    assert f"[start] {turn_id} Make an extractor agent." in trail
    assert f"[output] {turn_id} shell:" in trail
    assert f"[message] {turn_id} Done." in trail
    assert f"[end] {turn_id} finished" in trail


async def test_undo_turn_removes_all(world):
    http, script, root = world
    before_tree = tree(root)
    before_nodes = node_paths((await http.get("/api/projects/demo")).json())
    queue_runs(script, [build_actions()])
    turn_id = await start_turn(http, "Make an extractor agent.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    undone = await http.post("/api/projects/demo/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert node_paths((await http.get("/api/projects/demo")).json()) == before_nodes
    assert not (root / "agents/extractor/soul.md").exists()
    assert tree(root) == before_tree


async def test_direct_edit_has_turn_author(world):
    http, script, _root = world
    queue_runs(script, [build_actions()])
    turn_id = await start_turn(http, "Make an extractor agent.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    entries = await history(http)
    soul = [e for e in entries if "agents/extractor/soul.md" in e["paths"] and e["command"] == "ReconcileDiskChange"]
    assert len(soul) == 1, entries
    assert soul[0]["author"] == {"kind": "assistant", "id": turn_id}
    assert soul[0]["reversible"] is True
    # A `wocai` call of the turn carries the turn's author too (the token's).
    created = [e for e in entries if e["command"] == "CreateAgent"]
    assert len(created) == 1
    assert created[0]["author"]["kind"] == "assistant"
    assert created[0]["author"]["id"] == turn_id


async def test_run_workspace_edit_is_the_run(world, tmp_path):
    http, script, root = world
    release = tmp_path / "release-the-stage"
    await http.post("/api/projects/demo/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    await http.post("/api/projects/demo/agents/a/stages", json={"name": "only"})
    queue_runs(
        script,
        [
            [
                write("{prompt_dir}/started.txt", "yes"),
                {"wait_for": str(release)},
                *finish_stage(report="Waited."),
            ],
            [write("agents/a/workspace/x.txt", "from the turn\n"), final("Wrote x.txt.")],
        ],
    )
    run_id = (await http.post("/api/projects/demo/agents/a/runs")).json()["run_id"]
    started = root / "agents/a/runs" / run_id / "10-only" / "started.txt"
    for _ in range(600):
        if started.exists():
            break
        await asyncio.sleep(0.05)
    assert started.exists(), "the stage's Copilot did not start"
    turn_id = await start_turn(http, "Put a note in the workspace of a.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    entries = [e for e in await history(http) if "agents/a/workspace/x.txt" in e["paths"]]
    try:
        assert len(entries) == 1, entries
        assert entries[0]["author"] == {"kind": "agent_run", "id": run_id}
    finally:
        release.write_text("go", encoding="utf-8")
        for _ in range(1200):
            run = (await http.get(f"/api/projects/demo/agents/a/runs/{run_id}")).json()
            if run["status"] not in ("running", "pending"):
                break
            await asyncio.sleep(0.05)
    assert run["status"] == "finished", run["reason"]


async def test_turn_copilot_error(world):
    http, script, _root = world
    message = "Error: You are not logged in. Run copilot and use /login."
    queue_runs(script, [[{"stderr": "Starting Copilot CLI"}, {"stderr": message}, {"exit": 1}]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert turn["reason"] == message


async def test_turn_copilot_not_installed(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(["no-such-copilot-here"]))
    app = create_app()
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Hello.")
            turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert turn["reason"].startswith("Copilot CLI was not found (no-such-copilot-here).")
    assert attempt_folders(AttemptStore(tmp_path / "config")) == []


async def test_turn_time_limit(tmp_path: Path, monkeypatch):
    projects = tmp_path / "Ana Maria" / "Wocai ş"
    projects.mkdir(parents=True)
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    use_fake_copilot(monkeypatch, tmp_path, [[{"sleep": 120}]])
    app = create_app()
    # The shortest limit of the settings is one minute; the test uses 1 s.
    monkeypatch.setattr(app.state.assistant, "_time_limit_s", lambda defaults: 1)
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Hello.")
            turn = await wait_turn(http, turn_id, seconds=30)
    assert turn["status"] == "failed"
    assert turn["reason"] == "The turn passed its time limit of 1 s."


async def test_turn_stop(world):
    http, script, root = world
    queue_runs(script, [[{"child_sleep": 30}, {"sleep": 30}]])
    turn_id = await start_turn(http, "Work for a long time.")
    pid_file = root / "child.pid"
    for _ in range(300):
        if pid_file.exists():
            break
        await asyncio.sleep(0.05)
    pid = int(pid_file.read_text())
    assert alive(pid)
    began = time.monotonic()
    stopped = await http.post(f"/api/projects/demo/assistant/turns/{turn_id}/cancel")
    assert stopped.status_code == 200, stopped.text
    turn = await wait_turn(http, turn_id, seconds=5)
    assert time.monotonic() - began < 5
    assert turn["status"] == "cancelled"
    assert not alive(pid)


async def test_turn_prompt_has_history(world):
    http, script, root = world
    queue_runs(script, [[final("Alpha is ready.")], [final("It ran.")]])
    first = await start_turn(http, "Make an agent named alpha.")
    assert (await wait_turn(http, first))["status"] == "finished"
    second = await start_turn(http, "Now run it.")
    assert (await wait_turn(http, second))["status"] == "finished"
    prompt = (root / "assistant/turns" / f"{second}.md").read_text(encoding="utf-8")
    assert "Make an agent named alpha." in prompt
    assert "Alpha is ready." in prompt
    assert "Now run it." in prompt
    # The first turn's prompt has no earlier turn, and is kept.
    assert "Alpha is ready." not in (root / "assistant/turns" / f"{first}.md").read_text(encoding="utf-8")


async def test_attachment_paths_in_prompt(world):
    http, script, root = world
    imported = await http.post(
        "/api/projects/demo/files",
        data={"x": "0", "y": "0"},
        files={"uploads": (ATTACHMENT, "text\n".encode(), "text/plain")},
    )
    assert imported.status_code == 200, imported.text
    queue_runs(script, [[final("I read it.")]])
    turn_id = await start_turn(http, "Read the attached file.", [f"files/{ATTACHMENT}"])
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "finished"
    assert turn["attachments"] == [f"files/{ATTACHMENT}"]
    prompt = (root / "assistant/turns" / f"{turn_id}.md").read_text(encoding="utf-8")
    assert f"files/{ATTACHMENT}" in prompt


def turn_record(root: Path) -> dict:
    """What the fake got in sandbox mode (`sandbox.json` of the fake)."""
    return json.loads((root / "assistant/turns/sandbox.json").read_text(encoding="utf-8"))


async def test_turn_args(world):
    """Sandbox mode: the flags of the sandbox and no folder flag; the
    project folder is the working folder; no --model when Settings name
    none."""
    http, script, root = world
    queue_runs(script, [[final("ok")]])
    turn_id = await start_turn(http, "Hello.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    argv = json.loads((root / "assistant/turns/argv.json").read_text(encoding="utf-8"))
    for flag in SANDBOX_FLAGS:
        assert flag in argv
    assert "--add-dir" not in argv and "--deny-tool" not in argv
    assert "--model" not in argv
    # Sandbox mode: Copilot writes the session in the attempt folder, and
    # the store copies it with the policy into assistant/turns (SPEC §6).
    share = Path(argv[argv.index("--share") + 1])
    assert share.name == "session.md" and share.parent.parent.name == "attempts"
    assert (root / "assistant/turns" / f"{turn_id}-session.md").read_text(encoding="utf-8").startswith(
        "# Fake Copilot session"
    )
    assert json.loads((root / "assistant/turns" / f"{turn_id}-sandbox-fake0001.json").read_text(encoding="utf-8"))[
        "filesystem"
    ]["deniedPaths"] == []
    assert not any(entry["command"] == "WriteCopilotRecord" for entry in await history(http))


async def test_the_policy_of_a_turn(world):
    """SPEC §6: files and agents are read-write, with the turn's calls and
    tmp; read-only are the fixed roots, canvas.json, the assistant folder,
    and each agent's agent.json and runs. The project folder is not
    read-write, and history is on no list."""
    http, script, root = world
    queue_runs(script, [build_actions(), [final("ok")]])
    first = await start_turn(http, "Make an extractor agent.")
    assert (await wait_turn(http, first))["status"] == "finished"
    second = await start_turn(http, "Hello.")
    assert (await wait_turn(http, second))["status"] == "finished"
    filesystem = turn_record(root)["settings"]["sandbox"]["userPolicy"]["filesystem"]
    folder = root.resolve()
    readwrite = filesystem["readwritePaths"]
    assert readwrite[:2] == [str(folder / "files"), str(folder / "agents")]
    assert [Path(path).name for path in readwrite[2:]] == ["calls", "tmp"]
    assert filesystem["readonlyPaths"][3:] == [
        str(folder / "assistant"),
        str(folder / "agents/extractor/runs"),
        str(folder / "canvas.json"),
        str(folder / "agents/extractor/agent.json"),
    ]
    assert filesystem["deniedPaths"] == []
    every = [*readwrite, *filesystem["readonlyPaths"]]
    assert str(folder) not in every
    assert not any(Path(path).name == "history" for path in every)


async def test_a_turn_makes_a_missing_runs_folder_first(world):
    """An agent made by hand has no runs folder: the turn makes it, as a
    record that "Undo this turn" does not revert, and lists it read-only."""
    http, script, root = world
    (root / "agents/handmade/workspace").mkdir(parents=True)
    (root / "agents/handmade/agent.json").write_text("{}", encoding="utf-8")
    queue_runs(script, [[final("ok")]])
    turn_id = await start_turn(http, "Hello.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    assert (root / "agents/handmade/runs").is_dir()
    readonly = turn_record(root)["settings"]["sandbox"]["userPolicy"]["filesystem"]["readonlyPaths"]
    assert str(root.resolve() / "agents/handmade/runs") in readonly
    made = [entry for entry in await history(http) if entry["command"] == "CreateRunsFolders"]
    assert len(made) == 1 and made[0]["reversible"] is False


async def test_a_turn_with_a_runs_folder_that_is_a_junction_fails_before_copilot(world):
    """Stop 2: a path of the lists goes through no link or junction."""
    from tests.junctions import make_junction

    http, script, root = world
    outside = root.parent.parent / "outside"
    outside.mkdir()
    (root / "agents/linked").mkdir(parents=True)
    make_junction(root / "agents/linked/runs", outside)
    queue_runs(script, [[final("never")]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert "agents/linked/runs" in turn["reason"]
    assert not (root / "assistant/turns/argv.json").exists()


async def test_a_turn_with_a_junction_named_agent_json_fails_before_copilot(world):
    """Stop 2 (re-review Low-1): an entry named agent.json, in any case and
    of any kind, is on the read-only list, so a junction fails its check."""
    from tests.junctions import make_junction

    http, script, root = world
    outside = root.parent.parent / "outside settings"
    outside.mkdir()
    (root / "agents/linked/runs").mkdir(parents=True)
    make_junction(root / "agents/linked/Agent.json", outside)
    queue_runs(script, [[final("never")]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert turn["reason"].startswith("Sandbox stop (the lists): ")
    assert "agents/linked/Agent.json" in turn["reason"]
    assert not (root / "assistant/turns/argv.json").exists()


async def test_a_settings_file_of_copilot_in_the_project_folder_stops_the_turn(world):
    """Stop 2: the working folder of a turn is the project folder."""
    http, script, root = world
    (root / ".github").mkdir()
    queue_runs(script, [[final("never")]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert ".github" in turn["reason"] and "its own settings" in turn["reason"]
    assert not (root / "assistant/turns/argv.json").exists()


async def test_a_turn_with_no_files_folder_fails_before_copilot(world):
    """Stop 2: each path of the lists must exist."""
    import shutil

    http, script, root = world
    shutil.rmtree(root / "files")
    queue_runs(script, [[final("never")]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert turn["reason"].startswith("Sandbox stop (the lists): ") and "files" in turn["reason"]
    assert not (root / "assistant/turns/argv.json").exists()


async def test_turn_args_in_mode_off(tmp_path: Path, monkeypatch):
    """Mode off (`"sandbox": false` in app.json, temporary): the project
    folder is the one --add-dir; the deny rules are absolute."""
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/app.json").write_text(json.dumps({"defaults": {"sandbox": False}}), encoding="utf-8")
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    use_fake_copilot(monkeypatch, tmp_path, [[final("ok")]])
    app = create_app()
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Hello.")
            assert (await wait_turn(http, turn_id))["status"] == "finished"
    root = projects / "demo"
    argv = json.loads((root / "assistant/turns/argv.json").read_text(encoding="utf-8"))
    folder = str(root.resolve())
    assert "--no-sandbox" in argv and "--sandbox" not in argv
    add_dirs = [argv[i + 1] for i, part in enumerate(argv) if part == "--add-dir"]
    assert add_dirs == [folder]
    denied = [argv[i + 1] for i, part in enumerate(argv) if part == "--deny-tool"]
    assert denied == [
        f"write({folder}\\canvas.json)",
        f"write({folder}\\history)",
        f"write({folder}\\assistant\\transcript.jsonl)",
        f"write({folder}\\assistant\\transcript.md)",
        f"write({folder}\\assistant\\assistant.log)",
        f"write({folder}\\agents\\*\\agent.json)",
        f"write({folder}\\agents\\*\\runs)",
    ]
    # Copilot writes its session in assistant/turns/: no rule names it.
    assert not any("turns" in rule for rule in denied)
    assert not (root / "assistant/turns/sandbox.json").exists()


async def test_the_assistant_model_of_the_settings_is_passed(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    ConfigStore(config_root=tmp_path / "config").save_app_settings(
        AppSettings(defaults=Defaults(assistant_model="claude-sonnet-4.5"))
    )
    use_fake_copilot(monkeypatch, tmp_path, [[final("ok")]])
    app = create_app()
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Hello.")
            turn = await wait_turn(http, turn_id)
    assert turn["model"] == "claude-sonnet-4.5"
    argv = json.loads((projects / "demo/assistant/turns/argv.json").read_text(encoding="utf-8"))
    assert argv[argv.index("--model") + 1] == "claude-sonnet-4.5"


async def test_the_exchange_of_a_turn_ends_with_it(world):
    """After the turn, its calls folder is gone: a late `wocai` with the
    turn's environment is exit 3, and the environment has no address and
    no token of the app."""
    http, script, root = world
    keep = (
        "import json, os; json.dump({k: v for k, v in os.environ.items() if k.startswith('WOCAI_')}"
        ", open('wocai-env.json', 'w'))"
    )
    queue_runs(script, [[shell("python", "-c", keep), final("ok")]])
    turn_id = await start_turn(http, "Hello.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    kept = json.loads((root / "wocai-env.json").read_text(encoding="utf-8"))
    assert kept["WOCAI_PROJECT"] == "demo"
    assert "WOCAI_URL" not in kept and "WOCAI_TOKEN" not in kept
    assert not Path(kept["WOCAI_CALLS"]).exists()
    late = subprocess.run(
        [str(WOCAI_EXE), "tools"], env={**os.environ, **kept}, capture_output=True, encoding="utf-8", timeout=60
    )
    assert late.returncode == 3, late.stderr
    assert "has ended" in late.stderr


async def test_the_turns_tools_are_the_structure_and_run_commands(world):
    http, script, root = world
    listing = "import subprocess; open('tools.txt', 'w').write(subprocess.run(['wocai', 'tools'], capture_output=True, text=True).stdout)"
    queue_runs(script, [[shell("python", "-c", listing), final("ok")]])
    turn_id = await start_turn(http, "Hello.")
    assert (await wait_turn(http, turn_id))["status"] == "finished"
    names = sorted(line.split()[0] for line in (root / "tools.txt").read_text().splitlines() if line.strip())
    # Sandbox mode: twelve tools, no run-script (SPEC §6).
    assert names == [
        "add-node", "connect", "delete-stage", "disconnect", "get-canvas", "get-run-status",
        "move-node", "remove-node", "resume-run", "start-run", "update-node", "wait-for-run",
    ]


async def build_three_stages(http: httpx.AsyncClient) -> dict[str, str]:
    """An agent `a` with the stages 10-one, 20-two and 30-three, made by the
    user: the node id of each stage folder."""
    await http.post("/api/projects/demo/agents", json={"name": "a", "position": {"x": 0, "y": 0}})
    for name in ("one", "two", "three"):
        made = await http.post("/api/projects/demo/agents/a/stages", json={"name": name})
        assert made.status_code == 200, made.text
    project = (await http.get("/api/projects/demo")).json()
    return {n["path"].rsplit("/", 1)[1]: n["id"] for n in project["canvas"]["nodes"] if n["type"] == "stage"}


async def stages_of_a_new_run(http: httpx.AsyncClient, script: Path, count: int) -> list[str]:
    """Start a run of agent `a`, each stage finished by the fake, and give
    the stages that ran."""
    queue_runs(script, [finish_stage(report="Done.") for _ in range(count)])
    started = await http.post("/api/projects/demo/agents/a/runs")
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]
    deadline = time.monotonic() + 60
    while True:
        run = (await http.get(f"/api/projects/demo/agents/a/runs/{run_id}")).json()
        if run["status"] not in ("pending", "running"):
            break
        assert time.monotonic() < deadline, "the run did not end"
        await asyncio.sleep(0.05)
    assert run["status"] == "finished", run["reason"]
    return [stage["folder"] for stage in run["stages"]]


def disk_files(root: Path) -> dict[str, bytes]:
    """`tree` without canvas.json: an undo appends a removed node at the end
    of the file (`_reverse_canvas_op`), so `graph` compares the canvas."""
    return {path: data for path, data in tree(root).items() if path != "canvas.json"}


def graph(root: Path) -> dict[str, list]:
    """The nodes and the edges of canvas.json, in no special order."""
    canvas = json.loads((root / "canvas.json").read_text(encoding="utf-8"))
    return {key: sorted(canvas[key], key=lambda item: item["id"]) for key in ("nodes", "edges")}


def save_canvas(name: str) -> dict:
    """A fake Copilot action: save what `wocai get-canvas` gives in a file."""
    code = (
        "import subprocess; "
        "out = subprocess.run(['wocai', 'get-canvas'], capture_output=True, encoding='utf-8').stdout; "
        f"open({name!r}, 'w', encoding='utf-8').write(out)"
    )
    return shell("python", "-c", code)


async def test_a_turn_deletes_a_stage_whose_node_is_gone_and_undo_restores_it(world):
    """BUG-050, as it happened at work: the node is gone, the folder stays,
    and the stage still runs. The Assistant sees the folder, deletes it with
    `wocai delete-stage`, and the stage does not run. "Undo this turn" brings
    the folder back, with its rules, and the stage runs again."""
    http, script, root = world
    nodes = await build_three_stages(http)
    rules = root / "agents/a/workflow/20-two/rules.md"
    text = rules.read_bytes()
    removed = await http.delete(f"/api/projects/demo/nodes/{nodes['20-two']}")
    assert removed.status_code == 200, removed.text
    assert await stages_of_a_new_run(http, script, 3) == ["10-one", "20-two", "30-three"]

    queue_runs(
        script,
        [
            [
                save_canvas("before-delete.json"),
                shell("wocai", "delete-stage", "--agent", "a", "--folder", "20-two"),
                save_canvas("after-delete.json"),
                final("Deleted the stage 20-two."),
            ]
        ],
    )
    turn_id = await start_turn(http, "Remove the stage 20-two.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert "DeleteStage" in [change["command"] for change in turn["changes"]]
    assert "deleted stage 20-two of 'a'" in turn["changelog"]
    seen = json.loads((root / "before-delete.json").read_text(encoding="utf-8"))["agents"]["a"]
    assert seen["stages"] == ["10-one", "20-two", "30-three"]
    assert seen["stages_not_on_canvas"] == ["20-two"]
    seen = json.loads((root / "after-delete.json").read_text(encoding="utf-8"))["agents"]["a"]
    assert seen["stages"] == ["10-one", "30-three"]
    assert seen["stages_not_on_canvas"] == []
    assert not (root / "agents/a/workflow/20-two").exists()
    # The stage does not run, and the earlier run and its files stay.
    assert await stages_of_a_new_run(http, script, 2) == ["10-one", "30-three"]
    runs = (await http.get("/api/projects/demo/agents/a/runs")).json()["runs"]
    assert any("20-two" in [stage["folder"] for stage in run["stages"]] for run in runs)

    undone = await http.post("/api/projects/demo/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert rules.read_bytes() == text
    assert (root / "agents/a/workflow/20-two/scripts").is_dir()
    # The undo restores what the turn removed: a folder with no node.
    project = (await http.get("/api/projects/demo")).json()
    assert "agents/a/workflow/20-two" not in node_paths(project)
    assert await stages_of_a_new_run(http, script, 3) == ["10-one", "20-two", "30-three"]


async def test_undo_of_a_turn_restores_the_stage_its_node_and_the_direct_edit(world):
    """One turn stays one transaction: `wocai delete-stage` and an edit with
    Copilot's file tool are undone together, and redo does both again."""
    http, script, root = world
    nodes = await build_three_stages(http)
    await http.post(
        "/api/projects/demo/scripts",
        json={"owner": "agents/a/workflow/20-two/scripts", "name": "tool", "position": {"x": 300, "y": 0}},
    )
    project = (await http.get("/api/projects/demo")).json()
    script_id = next(n["id"] for n in project["canvas"]["nodes"] if n["type"] == "script")
    wired = await http.post(
        "/api/projects/demo/edges", json={"source": script_id, "target": nodes["20-two"], "type": "attach"}
    )
    assert wired.status_code == 200, wired.text
    before = disk_files(root)
    canvas_before = graph(root)
    queue_runs(
        script,
        [
            [
                write("agents/a/soul.md", SOUL),
                shell("wocai", "delete-stage", "--agent", "a", "--folder", "20-two"),
                final("Deleted the stage."),
            ]
        ],
    )
    turn_id = await start_turn(http, "Delete the stage 20-two.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "finished", turn["reason"]
    assert [change["command"] for change in turn["changes"]] == ["WriteFile", "DeleteStage"]
    gone = (await http.get("/api/projects/demo")).json()
    assert "agents/a/workflow/20-two" not in node_paths(gone) and gone["canvas"]["edges"] == []
    after = disk_files(root)

    undone = await http.post("/api/projects/demo/history/undo-turn", json={"turn_id": turn_id})
    assert undone.status_code == 200, undone.text
    assert disk_files(root) == before
    assert graph(root) == canvas_before

    redone = await http.post("/api/projects/demo/history/redo", json={})
    assert redone.status_code == 200, redone.text
    assert disk_files(root) == after


async def test_the_turn_ends_after_a_wocai_call_that_is_still_in_flight(tmp_path: Path, monkeypatch):
    """Ruling R34, F12: the time limit ends Copilot while its `wocai
    add-node` call still runs in the app. The turn waits for the call, so
    the change that the call records is in the turn's changes."""
    from wocai.assistant.tools import AssistantToolset

    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    use_fake_copilot(
        monkeypatch, tmp_path, [[shell("wocai", "add-node", "--type", "agent", "--name", "slow"), final("Done.")]]
    )
    original = AssistantToolset._tool_add_node

    async def slow_add_node(self, arguments):
        await asyncio.sleep(4)
        return await original(self, arguments)

    monkeypatch.setattr(AssistantToolset, "_tool_add_node", slow_add_node)
    app = create_app()
    monkeypatch.setattr(app.state.assistant, "_time_limit_s", lambda defaults: 2)
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Add an agent slowly.")
            turn = await wait_turn(http, turn_id, seconds=30)
    assert turn["status"] == "failed"
    assert turn["reason"] == "The turn passed its time limit of 2 s."
    assert [change["command"] for change in turn["changes"]] == ["CreateAgent"]


async def test_a_turn_live_when_the_app_stops_reads_back_interrupted(tmp_path: Path, monkeypatch):
    """Ruling R34, F13: the stop of the app ends Copilot's process tree, and
    the turn is not "cancelled by the user": its record stays `running`, so
    it reads back as `interrupted`."""
    from wocai.store.store import ProjectStore

    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(projects))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    use_fake_copilot(monkeypatch, tmp_path, [[{"child_sleep": 60}, {"sleep": 60}]])
    app = create_app()
    began = None
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            await http.post("/api/projects", json={"name": "demo"})
            turn_id = await start_turn(http, "Work for a long time.")
            pid_file = projects / "demo" / "child.pid"
            for _ in range(300):
                if pid_file.exists():
                    break
                await asyncio.sleep(0.05)
            pid = int(pid_file.read_text())
            assert alive(pid)
            began = time.monotonic()
    assert time.monotonic() - began < 10
    assert not alive(pid)
    [turn] = ProjectStore(projects_root=projects).list_turns("demo")
    assert turn.turn_id == turn_id
    assert turn.status == "interrupted"
    trail = (projects / "demo/assistant/assistant.log").read_text(encoding="utf-8")
    assert f"[end] {turn_id} interrupted: the backend stopped" in trail
    assert "Cancelled" not in trail



async def test_a_sandbox_stop_ends_a_turn(world):
    """Stop 5 in a turn: a shell command with no sandbox fails the turn."""
    http, script, root = world
    unsandboxed = {
        "emit": {
            "type": "tool.execution_complete",
            "data": {"toolCallId": "call_x", "toolName": "powershell", "result": {"content": "ran"}},
        }
    }
    queue_runs(script, [[unsandboxed, {"sleep": 60}, final("never")]])
    turn_id = await start_turn(http, "Hello.")
    turn = await wait_turn(http, turn_id)
    assert turn["status"] == "failed"
    assert turn["reason"].startswith("Sandbox stop (the shell): ")
