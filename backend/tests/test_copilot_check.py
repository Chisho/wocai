"""The Copilot check of Settings (copilot-local design §9.1), against the
fake Copilot and small stand-ins. No test calls the real Copilot, and the
check never sends a prompt."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from pathlib import Path

import httpx

from tests.copilot_helpers import VENV_SCRIPTS, fake_command
from wocai.copilot.check import check_copilot
from wocai.copilot.runner import CopilotRunner
from wocai.main import create_app

PYTHON = str(VENV_SCRIPTS / "python.exe")


def stand_in(tmp_path: Path, code: str) -> tuple[str, ...]:
    """A command that runs `code` with the venv's Python in place of Copilot."""
    script = tmp_path / "stand_in.py"
    script.write_text(code, encoding="utf-8")
    return (PYTHON, str(script))


def alive(pid: int) -> bool:
    listing = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True, check=True
    ).stdout
    return f'"{pid}"' in listing


async def test_found():
    check = await check_copilot(fake_command())
    assert check.found is True
    assert check.version == "1.2.3"
    assert check.path is not None and Path(check.path).name.lower() == "python.exe"
    assert "1.2.3" in check.message


async def test_the_check_runs_only_version(tmp_path: Path):
    """The check gives `--version` and nothing else: never `-p`, so it never
    spends a Copilot request."""
    argv_file = tmp_path / "argv.json"
    command = stand_in(
        tmp_path,
        "import json, sys\n"
        f"open({str(argv_file)!r}, 'w', encoding='utf-8').write(json.dumps(sys.argv[1:]))\n"
        "print('9.8.7')\n",
    )
    check = await check_copilot(command)
    assert check.found and check.version == "9.8.7"
    assert json.loads(argv_file.read_text(encoding="utf-8")) == ["--version"]


async def test_not_found(tmp_path: Path):
    check = await check_copilot((str(tmp_path / "no-such-copilot.exe"),))
    assert check.found is False
    assert check.path is None and check.version is None
    assert "winget install GitHub.Copilot" in check.message
    assert "npm install -g @github/copilot" in check.message


async def test_hangs(tmp_path: Path):
    """A Copilot that does not answer is stopped with its whole process tree."""
    pid_file = tmp_path / "pid.txt"
    command = stand_in(
        tmp_path,
        "import os, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(60)\n",
    )
    started = time.monotonic()
    check = await check_copilot(command, timeout_s=1)
    assert time.monotonic() - started < 15
    assert check.found is False and check.version is None
    assert "did not answer in 1 s" in check.message
    assert check.path is not None
    child = int(pid_file.read_text())
    assert not alive(child)


async def test_an_error_exit_gives_its_stderr(tmp_path: Path):
    """A Copilot that is there but fails (Review Focus 4) says what is wrong."""
    command = stand_in(
        tmp_path, "import sys\nprint('Error: the policy blocks this program', file=sys.stderr)\nsys.exit(3)\n"
    )
    check = await check_copilot(command)
    assert check.found is False and check.version is None
    assert "Error: the policy blocks this program" in check.message


async def test_two_checks_at_the_same_time_start_one_process(tmp_path: Path, monkeypatch):
    """A call that comes while a check runs gets the result of that check
    (one `--version` process); a call after it starts a new check."""
    starts = tmp_path / "starts.txt"
    command = stand_in(
        tmp_path,
        "import time\n"
        f"open({str(starts)!r}, 'a', encoding='utf-8').write('start\\n')\n"
        "time.sleep(1)\n"
        "print('4.5.6')\n",
    )
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(command)))
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        first, second = await asyncio.gather(http.post("/api/copilot/check"), http.post("/api/copilot/check"))
        assert starts.read_text(encoding="utf-8").splitlines() == ["start"]
        assert first.json() == second.json()
        assert first.json()["version"] == "4.5.6"
        await http.post("/api/copilot/check")
    assert starts.read_text(encoding="utf-8").splitlines() == ["start", "start"]


async def test_the_route_uses_the_path_of_the_settings(tmp_path: Path, monkeypatch):
    """With no WOCAI_COPILOT_COMMAND, the path in Settings is the Copilot
    that the check (and the next start of Copilot) uses (ruling R5)."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_COPILOT_COMMAND", raising=False)
    missing = str(tmp_path / "missing-copilot.exe")
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["copilot_path"] = missing
        assert (await http.put("/api/config/app", json=current)).status_code == 200
        body = (await http.post("/api/copilot/check")).json()
    assert body["found"] is False
    assert "missing-copilot.exe" in body["message"]
    runner: CopilotRunner = app.state.runner
    assert runner.configured_command() == (missing,)


async def test_the_command_of_the_environment_comes_before_the_settings(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        current = (await http.get("/api/config/app")).json()
        current["defaults"]["copilot_path"] = str(tmp_path / "missing-copilot.exe")
        assert (await http.put("/api/config/app", json=current)).status_code == 200
        body = (await http.post("/api/copilot/check")).json()
    assert body["found"] is True and body["version"] == "1.2.3"
