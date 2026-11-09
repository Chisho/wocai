"""The backend of the browser tests (tests/e2e_backend.py) and the policy of
the fake Copilot that it uses (tests/fake_copilot.py `policy_actions`).

The policy reads the prompts that the app writes, so these tests build the
prompts with the app's own functions (`stage_prompt`, `turn_prompt`): a
change of a prompt that the policy cannot read fails here, before the
browser tests. The last two tests run the app with the e2e environment, the
policy and the real `wocai` command, in a folder whose name has a space and
non-ASCII letters (Review Focus 3).
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from tests import e2e_backend
from tests.copilot_helpers import live_app
from tests.fake_copilot import POLICY_REPLY, policy_actions
from wocai.assistant.prompt import INSTRUCTIONS, turn_prompt
from wocai.copilot.stage import Manifest, stage_prompt
from wocai.main import create_app
from wocai.settings import REPO


def test_the_e2e_backend_refuses_a_relative_root(tmp_path):
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(Path("e2e") / "projects", tmp_path / "config")
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(tmp_path / "projects", Path("config"))


@pytest.mark.parametrize("name", ["config", "config-copilot", "projects"])
def test_the_e2e_backend_refuses_the_real_roots_of_the_repo(tmp_path, name):
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(tmp_path / "projects", REPO / name)
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(REPO / name / "e2e", tmp_path / "config")
    # Windows does not compare the case of names: an upper-case spelling is the same folder.
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(Path(str(REPO / name).upper()) / "e2e")
    # A path through `..` is checked as it resolves.
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(REPO / "backend" / ".." / name)


def test_the_e2e_backend_refuses_the_default_projects_root(tmp_path):
    from wocai.settings import DEFAULT_PROJECTS_ROOT

    with pytest.raises(SystemExit):
        e2e_backend.check_roots(DEFAULT_PROJECTS_ROOT / "e2e", tmp_path / "config")


def test_the_e2e_backend_accepts_temporary_roots(tmp_path):
    e2e_backend.check_roots(tmp_path / "projects", tmp_path / "config", tmp_path / "exports")
    # A folder of the repo whose name only starts with a real root's name is not in it.
    e2e_backend.check_roots(REPO / "projects-e2e")


def test_the_e2e_environment_points_into_its_folder_and_at_the_fake(tmp_path):
    env = e2e_backend.e2e_environment(tmp_path)
    for name in e2e_backend.ROOT_VARIABLES:
        assert Path(env[name]).parent == tmp_path
    assert env["WOCAI_PORT"] == "8701"
    assert env["WOCAI_STATIC_ROOT"] == ""
    assert env["FAKE_COPILOT_POLICY"] == "prompt"
    python, fake = json.loads(env["WOCAI_COPILOT_COMMAND"])
    assert Path(python) == REPO / ".venv" / "Scripts" / "python.exe"
    assert Path(python).is_file()
    assert Path(fake) == Path(e2e_backend.__file__).with_name("fake_copilot.py")


def test_the_e2e_backend_removes_the_variables_of_a_developers_shell():
    names = [
        "WOCAI_VENV_SCRIPTS",
        "WOCAI_ALLOWED_HOSTS",
        "WOCAI_PORT",
        "WOCAI_STATIC_ROOT",
        "wocai_watch_poll_ms",
        "FAKE_COPILOT_SCRIPT",
        "PATH",
        "TEMP",
        "COPILOT_GITHUB_TOKEN",
    ]
    assert e2e_backend.foreign_variables(names) == names[:6]


def _stage_prompt(run_folder: Path) -> str:
    return stage_prompt(
        soul="# Extractor",
        rules="# Stage 10 — Extract",
        agent="extractor",
        stage_folder="10-extract",
        position=(1, 1),
        run_folder=str(run_folder),
        manifest=Manifest(workspace=str(run_folder.parent.parent / "workspace")),
        previous=None,
        attempt=1,
        sandbox=True,
    )


def test_the_policy_writes_out_md_and_finishes_a_stage():
    run_folder = Path("D:/Users/Ana Maria/Wocai ş/demo/agents/extractor/runs/r1")
    actions = policy_actions(_stage_prompt(run_folder))
    out = str(run_folder / "out.md")
    report = str(run_folder / "10-extract" / "report.md")
    writes = {action["write"]: action["text"] for action in actions if "write" in action}
    assert set(writes) == {out, report}
    assert writes[out].startswith("# Out")
    shells = [action["shell"] for action in actions if "shell" in action]
    assert shells == [["wocai", "finish-stage", "--outputs", out, "--report", f"@{report}"]]
    assert actions[-1] == {"emit": {"type": "result", "data": {"content": "The stage is done."}}}


def _turn_prompt(text: str) -> str:
    return turn_prompt(
        instructions=INSTRUCTIONS, snapshot={"canvas": {}}, prior=[], user_text=text, attachments=[],
        time_limit_s=900,
    )


def test_the_policy_adds_the_stage_that_a_turn_asks_for():
    actions = policy_actions(_turn_prompt("Add a stage review to extractor"))
    assert actions[0] == {
        "shell": ["wocai", "add-node", "--type", "stage", "--agent", "extractor", "--name", "review"]
    }
    assert actions[-1]["emit"]["data"]["content"] == "Added the stage review to the agent extractor."


def test_the_policy_answers_another_turn_with_its_reply():
    assert policy_actions(_turn_prompt("Say hi")) == [{"emit": {"type": "result", "data": {"content": POLICY_REPLY}}}]


def test_the_policy_knows_no_other_prompt():
    assert policy_actions("# Something else\n") is None


@pytest.fixture
async def e2e_world(tmp_path: Path, monkeypatch):
    """The app with the variables of the e2e backend (not its port: the app
    runs on a free port of `live_app`)."""
    base = tmp_path / "Ana Maria ş"
    base.mkdir()
    env = e2e_backend.e2e_environment(base)
    for name in e2e_backend.ROOT_VARIABLES:
        Path(env[name]).mkdir()
    env.pop("WOCAI_PORT")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("FAKE_COPILOT_SCRIPT", raising=False)
    app = create_app()
    with live_app(app) as url:
        async with httpx.AsyncClient(base_url=url, timeout=60) as http:
            assert (await http.post("/api/projects", json={"name": "demo"})).status_code == 200
            made = await http.post(
                "/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}}
            )
            assert made.status_code == 200, made.text
            yield http, Path(env["WOCAI_PROJECTS_ROOT"]) / "demo"
            await asyncio.gather(*list(app.state.runs._tasks.values()), return_exceptions=True)


async def _until(read, done, seconds: float = 60):
    deadline = time.monotonic() + seconds
    while True:
        value = await read()
        if done(value):
            return value
        assert time.monotonic() < deadline, f"no end in {seconds} s: {value}"
        await asyncio.sleep(0.05)


async def test_a_run_of_the_e2e_backend_makes_out_md(e2e_world):
    http, root = e2e_world
    stage = await http.post("/api/projects/demo/agents/extractor/stages", json={"name": "extract"})
    assert stage.status_code == 200, stage.text
    settings = await http.patch(
        "/api/projects/demo/agents/extractor/settings", json={"outputs": [{"name": "out.md"}]}
    )
    assert settings.status_code == 200, settings.text
    run_id = (await http.post("/api/projects/demo/agents/extractor/runs")).json()["run_id"]

    async def read():
        return (await http.get(f"/api/projects/demo/agents/extractor/runs/{run_id}")).json()

    run = await _until(read, lambda view: view["status"] not in ("pending", "running"))
    assert run["status"] == "finished", run["reason"]
    assert run["stages"][0]["ended_by"] == "finish_stage"
    run_folder = root / "agents" / "extractor" / "runs" / run_id
    assert (run_folder / "out.md").read_text(encoding="utf-8").startswith("# Out")
    assert "Wrote out.md." in (run_folder / "run-report.md").read_text(encoding="utf-8")


async def test_a_turn_of_the_e2e_backend_adds_a_stage(e2e_world):
    http, root = e2e_world
    started = await http.post(
        "/api/projects/demo/assistant/turns", json={"text": "Add a stage review to extractor", "attachments": []}
    )
    assert started.status_code == 200, started.text
    turn_id = started.json()["turn_id"]

    async def read():
        turns = (await http.get("/api/projects/demo/assistant/turns")).json()["turns"]
        return next(turn for turn in turns if turn["turn_id"] == turn_id)

    turn = await _until(read, lambda view: view["status"] != "running")
    assert turn["status"] == "finished", turn["reason"]
    assert turn["reply_text"] == "Added the stage review to the agent extractor."
    assert (root / "agents" / "extractor" / "workflow" / "10-review" / "rules.md").is_file()
