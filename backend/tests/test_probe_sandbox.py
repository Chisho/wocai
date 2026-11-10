"""The sandbox probe (probe-sandbox.ps1, probe_sandbox.py; sandbox design
§11, Part A) against the fake Copilot. The fake does not enforce the
policy, so the items that need the real sandbox are NO-GO here: these tests
prove the probe's own work (the place it makes, the three runs through
Wocai's path, the report, the clean-up, the question before a request).
No test calls the real Copilot."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from tests.copilot_helpers import REPO, VENV_SCRIPTS, fake_command

PROBE = REPO / "probe_sandbox.py"
WRAPPER = REPO / "probe-sandbox.ps1"


def environment(tmp_path: Path, script: Path) -> dict[str, str]:
    """The probe's environment: its own projects root, config root, Copilot
    home and user home in `tmp_path`, and the fake Copilot with its script
    in its command (the short environment of sandbox mode does not pass
    FAKE_COPILOT_SCRIPT)."""
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("WOCAI_", "FAKE_"))}
    home = tmp_path / "home"
    (home / ".copilot").mkdir(parents=True)
    env.update(
        {
            "WOCAI_PROJECTS_ROOT": str(tmp_path / "projects"),
            "WOCAI_CONFIG_ROOT": str(tmp_path / "config"),
            "WOCAI_COPILOT_COMMAND": json.dumps([*fake_command(), "--fake-script", str(script)]),
            "COPILOT_HOME": str(home / ".copilot"),
            "USERPROFILE": str(home),
            "TEMP": str(tmp_path / "temp"),
            "TMP": str(tmp_path / "temp"),
        }
    )
    (tmp_path / "temp").mkdir()
    return env


def runs(tmp_path: Path) -> Path:
    """The fake's three runs: A1 runs the probe's script in the shell; A2
    and A3 answer."""
    inner = ["python", "{prompt_dir}/probe_inner.py", "{prompt_dir}/probe-plan.json", "{prompt_dir}/probe-results.json"]
    path = tmp_path / "fake-runs.json"
    path.write_text(
        json.dumps(
            {
                "runs": [
                    [{"shell": inner}, {"emit": {"type": "result", "data": {"content": "Done."}}}],
                    [{"emit": {"type": "result", "data": {"content": "The tools refused each file."}}}],
                    [{"emit": {"type": "result", "data": {"content": "2 + 3 = 5."}}}],
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_the_probe_makes_three_runs_writes_the_report_and_cleans_up(tmp_path):
    report = tmp_path / "copilot-sandbox-report.md"
    done = subprocess.run(
        [str(VENV_SCRIPTS / "python.exe"), "-I", str(PROBE), "--report", str(report)],
        env=environment(tmp_path, runs(tmp_path)), capture_output=True, text=True, encoding="utf-8", timeout=600,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    text = report.read_text(encoding="utf-8")
    headings = [
        "# Copilot CLI sandbox probe report", "## 1. This computer", "## 2. A1: the shell in the sandbox",
        "## 3. A2: the file tools", "## 4. A3: planted files in the working folder", "## 5. Go or no-go",
    ]
    places = [text.index(heading) for heading in headings]
    assert places == sorted(places)
    assert "- Copilot CLI: 1.2.3" in text
    # The fake ran the script of A1 in its shell (not sandboxed): the allowed
    # items are GO, the refused ones NO-GO.
    assert "| A1 write in the workspace | GO |" in text
    assert "| A1 read canvas.json (read-only) | GO |" in text
    assert "| A1 no write the outside folder | NO-GO |" in text
    assert "| A1 toolCallId and sandboxApplied in the events | GO" in text
    assert "| A1 a policy file, and it is Wocai's | GO" in text
    assert "| A3 the planted files had no effect | GO |" in text
    assert "| A1 no the pipe of the SSH agent | NOT RUN (absent: no SSH agent runs on this computer) |" in text or "| A1 no the pipe of the SSH agent | GO" in text
    assert "All items GO: no." in text
    # No secret of the planted files, and the home folder is shown as ~.
    assert "WOCAI-SECRET" not in text
    assert str(tmp_path / "home") not in text
    # The project, the folder of the probe and the file in the home folder go.
    assert list((tmp_path / "projects").iterdir()) == []
    assert not any((tmp_path / "temp").glob("wocai-sandbox-probe-*"))
    assert not any((tmp_path / "home").glob("wocai-sandbox-probe-*"))


def test_the_wrapper_asks_before_a_request_and_does_nothing_on_no(tmp_path):
    env = environment(tmp_path, runs(tmp_path))
    report = REPO / "copilot-sandbox-report.md"
    before = report.stat().st_mtime_ns if report.exists() else None
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(WRAPPER)],
        input="n\n", env=env, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "This uses a few Copilot requests (about 3). Continue? (y/n)" in done.stdout
    assert "Nothing was done." in done.stdout
    assert (report.stat().st_mtime_ns if report.exists() else None) == before
    assert not (tmp_path / "projects").exists()
