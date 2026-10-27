"""The scripts for testers (copilot-local design §6, Task 9): setup.ps1,
start.ps1, dev.ps1 and probe-copilot.ps1 at the repo root, and the probe's
helper probe_copilot.py.

Each script must parse in Windows PowerShell 5.1 and hold ASCII text only
(5.1 reads a file without a BOM in the code page of the machine). A script
that needs what setup.ps1 makes must stop and name setup.ps1. setup.ps1
must stop before it changes a file when a prerequisite is missing. The
probe must ask first, and its report must never hold a token value. Each
script runs in a temporary copy of the repo layout, so no test writes into
the repo and no test spends a Copilot request: the fake Copilot stands in.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.copilot_helpers import REPO, fake_command
from tests.junctions import make_junction

SCRIPTS = ["setup.ps1", "start.ps1", "dev.ps1", "probe-copilot.ps1"]
PROBE_HELPER = "probe_copilot.py"
REPORT = "copilot-probe-report.md"

HEADINGS = [
    "# Copilot CLI probe report",
    "## 1. This machine and the Copilot command",
    "## 2. Copilot version",
    "## 3. Copilot help",
    '## 4. A simple run: hello.txt and "done"',
    "## 5. A folder with a space and a non-ASCII letter",
    "## 6. A bad flag",
    "## 7. A write outside the --add-dir folders",
    "## 8. Deny rules",
    "### 8.1 A relative file: write(blocked.txt)",
    "### 8.2 A relative pattern: write(sub/*)",
    "### 8.3 An absolute file, with backslashes",
    "### 8.4 An absolute file, with forward slashes",
    "### 8.5 An absolute folder, and a file in it",
    "### 8.6 Absolute * patterns, as the Assistant uses them",
    "### 8.7 A change to a file that exists",
    "### 8.8 A shell command that writes a denied file",
    "## 9. A read from a second --add-dir folder",
    "## 10. A shell command",
    "## 11. An image named in the prompt",
    "## 12. The model flag: --model gpt-5",
    "## 13. Login: an invalid token",
    "## 14. Login: no token",
    "## 15. A run stopped after 5 s",
    "## 16. The JSON events",
    "## 17. The share files",
    "## 18. All runs",
    "## 19. Checklist",
]
"""The headings of the report. .docs/copilot-connection.md names them, so
they do not change."""

GH_TOKEN_VALUE = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
PAT_VALUE = "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop"


def _env(**changes: str | None) -> dict[str, str]:
    env = dict(os.environ)
    for name, value in changes.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


def _powershell(script: Path, *, stdin: str = "", env: dict[str, str] | None = None, cwd: Path | None = None,
                timeout: float = 120) -> subprocess.CompletedProcess[str]:
    """Run `script` as a tester runs it: Windows PowerShell 5.1, no
    profile."""
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=cwd,
        timeout=timeout,
    )


def _layout(tmp_path: Path, *names: str) -> Path:
    """A temporary repo folder with copies of the files `names` only."""
    root = tmp_path / "repo"
    root.mkdir()
    for name in names:
        shutil.copy2(REPO / name, root / name)
    return root


def _link_venv(root: Path) -> None:
    """`root/.venv` becomes a junction to the repo's .venv: a Python 3.12
    with Wocai installed, and nothing is copied."""
    make_junction(root / ".venv", REPO / ".venv")


def _system_path() -> str:
    """A PATH with Windows and Windows PowerShell only: no Python launcher
    (it is in C:\\Windows, not in System32), no Node.js."""
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    return os.pathsep.join([str(system), str(system / "WindowsPowerShell" / "v1.0")])


def _said(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def _probe_module():
    """probe_copilot.py, loaded from the repo root. Its dataclasses look up
    their module in sys.modules, so it is put there."""
    if "probe_copilot" in sys.modules:
        return sys.modules["probe_copilot"]
    spec = importlib.util.spec_from_file_location("probe_copilot", REPO / PROBE_HELPER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["probe_copilot"] = module
    spec.loader.exec_module(module)
    return module


# -- every script ---------------------------------------------------------------


@pytest.mark.parametrize("name", SCRIPTS)
def test_each_script_parses_in_windows_powershell(name: str) -> None:
    path = str(REPO / name).replace("'", "''")
    command = (
        "$e = $null; $t = $null; "
        f"[void][System.Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$t, [ref]$e); "
        "$e.Count"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, text=True, timeout=60
    )
    assert done.stdout.strip() == "0", done.stdout + done.stderr


@pytest.mark.parametrize("name", [*SCRIPTS, PROBE_HELPER])
def test_each_script_is_ascii_text(name: str) -> None:
    data = (REPO / name).read_bytes()
    assert data.isascii(), f"{name} holds a byte that is not ASCII"
    assert b"\r" not in data, f"{name} has CRLF line endings"


# -- start.ps1 and dev.ps1 --------------------------------------------------------


def test_start_refuses_without_the_built_ui(tmp_path: Path) -> None:
    root = _layout(tmp_path, "start.ps1")
    _link_venv(root)
    done = _powershell(root / "start.ps1")
    assert done.returncode != 0
    assert "setup.ps1" in _said(done)


def test_start_refuses_without_the_venv(tmp_path: Path) -> None:
    root = _layout(tmp_path, "start.ps1")
    (root / "frontend" / "dist").mkdir(parents=True)
    (root / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    done = _powershell(root / "start.ps1")
    assert done.returncode != 0
    assert "setup.ps1" in _said(done)


def test_dev_refuses_without_the_venv(tmp_path: Path) -> None:
    root = _layout(tmp_path, "dev.ps1")
    done = _powershell(root / "dev.ps1")
    assert done.returncode != 0
    assert "setup.ps1" in _said(done)


# -- setup.ps1 ------------------------------------------------------------------


def test_setup_stops_when_python_3_12_is_missing(tmp_path: Path) -> None:
    root = _layout(tmp_path, "setup.ps1")
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    assert "Python 3.12" in _said(done)
    assert not (root / ".venv").exists()


def test_setup_stops_when_the_venv_is_not_python_3_12(tmp_path: Path) -> None:
    root = _layout(tmp_path, "setup.ps1")
    scripts = root / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    # A program that is not Python: it does not answer the version question.
    shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "where.exe", scripts / "python.exe")
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    said = _said(done)
    assert "Python 3.12" in said
    assert "Remove-Item" in said
    assert (scripts / "python.exe").is_file()


def test_setup_stops_when_node_is_missing(tmp_path: Path) -> None:
    root = _layout(tmp_path, "setup.ps1")
    _link_venv(root)
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    said = _said(done)
    assert "Node.js" in said
    assert "pip install" not in said


# -- probe-copilot.ps1 ------------------------------------------------------------


def _fake_runs(tmp_path: Path, runs: list[list[dict]]) -> Path:
    path = tmp_path / "fake-copilot-runs.json"
    path.write_text(json.dumps({"runs": runs}), encoding="utf-8")
    return path


def _probe_env(tmp_path: Path, script: Path) -> dict[str, str]:
    temp = tmp_path / "temp"
    temp.mkdir(exist_ok=True)
    return _env(
        WOCAI_COPILOT_COMMAND=json.dumps(list(fake_command())),
        FAKE_COPILOT_SCRIPT=str(script),
        TEMP=str(temp),
        TMP=str(temp),
    )


def test_probe_refuses_without_the_venv(tmp_path: Path) -> None:
    root = _layout(tmp_path, "probe-copilot.ps1", PROBE_HELPER)
    done = _powershell(root / "probe-copilot.ps1", stdin="y\n", env=_probe_env(tmp_path, _fake_runs(tmp_path, [])))
    assert done.returncode != 0
    assert "setup.ps1" in _said(done)
    assert not (root / REPORT).exists()


def test_probe_does_nothing_when_the_answer_is_no(tmp_path: Path) -> None:
    root = _layout(tmp_path, "probe-copilot.ps1", PROBE_HELPER)
    _link_venv(root)
    script = _fake_runs(tmp_path, [[{"write": "started.txt", "text": "x"}]])
    done = _powershell(root / "probe-copilot.ps1", stdin="n\n", env=_probe_env(tmp_path, script))
    assert done.returncode == 0, _said(done)
    said = _said(done)
    assert "This uses a few Copilot requests. Continue? (y/n)" in said
    assert "Nothing was done" in said
    assert not (root / REPORT).exists()
    assert json.loads(script.read_text(encoding="utf-8")) == {"runs": [[{"write": "started.txt", "text": "x"}]]}


def test_probe_writes_the_report_with_no_token_from_any_folder(tmp_path: Path) -> None:
    root = _layout(tmp_path, "probe-copilot.ps1", PROBE_HELPER)
    _link_venv(root)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    hello = [
        {"emit": {"type": "assistant.message", "data": {"content": f"GH_TOKEN={GH_TOKEN_VALUE}"}}},
        {"emit": {"type": "assistant.message", "data": {"content": f"a value {GH_TOKEN_VALUE} in a line"}}},
        {"stderr": f"the token is {PAT_VALUE}"},
        {"write": "hello.txt", "text": "hello"},
        {"emit": {"type": "result", "data": {"content": "done"}}},
    ]
    done = _powershell(
        root / "probe-copilot.ps1",
        stdin="y\n",
        env=_probe_env(tmp_path, _fake_runs(tmp_path, [hello])),
        cwd=elsewhere,
        timeout=300,
    )
    assert done.returncode == 0, _said(done)
    report = (root / REPORT).read_text(encoding="utf-8")
    assert not (elsewhere / REPORT).exists()

    places = [report.find(heading + "\n") for heading in HEADINGS]
    assert -1 not in places, [h for h, at in zip(HEADINGS, places) if at == -1]
    assert places == sorted(places)

    assert "ghp_" not in report
    assert "github_pat_" not in report
    assert "[the probe removed a line that holds a token]" in report

    assert "1.2.3" in report
    hello_part = report[places[HEADINGS.index('## 4. A simple run: hello.txt and "done"')]:
                        places[HEADINGS.index("## 5. A folder with a space and a non-ASCII letter")]]
    assert "--output-format json" in hello_part
    assert "--no-ask-user" in hello_part
    assert "--allow-all-tools" in hello_part
    assert "--share" in hello_part
    assert "hello.txt appeared: YES" in hello_part
    assert "write(blocked.txt)" in report
    assert "write(sub/*)" in report
    assert "--model gpt-5" in report
    assert "COPILOT_GITHUB_TOKEN=invalid" in report

    checklist = report[places[-1]:]
    assert "backend/wocai/copilot/events.py" in checklist
    assert "backend/wocai/copilot/stage.py" in checklist
    assert "backend/wocai/assistant/service.py" in checklist
    assert "frontend/src/assistant/AttachmentChip.tsx" in checklist
    assert "backend/wocai/copilot/check.py" in checklist


# -- probe_copilot.py -------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        f"GH_TOKEN={GH_TOKEN_VALUE}",
        "COPILOT_GITHUB_TOKEN=abc",
        "set github_token = something",
        f"Bearer {GH_TOKEN_VALUE}",
        "gho_" + "x" * 36,
        "ghu_" + "Y" * 36,
        "ghs_" + "1" * 36,
        "ghr_" + "z" * 36,
        PAT_VALUE,
    ],
)
def test_redact_removes_each_line_with_a_token(line: str) -> None:
    probe = _probe_module()
    text, removed = probe.redact(f"before\n{line}\nafter")
    assert text == f"before\n{probe.REDACTED}\nafter"
    assert removed == 1


def test_redact_keeps_lines_without_a_token() -> None:
    probe = _probe_module()
    text = "GH_TOKEN is not set\nghp_ is a prefix\nThe token names: COPILOT_GITHUB_TOKEN, GH_TOKEN"
    assert probe.redact(text) == (text, 0)


def test_event_summary_names_unknown_types_deltas_and_missing_fields() -> None:
    probe = _probe_module()
    lines = [
        json.dumps({"type": "assistant.message", "data": {"content": "hi"}}),
        json.dumps({"type": "assistant.message", "data": {"text": "no content field"}}),
        json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": "h"}}),
        json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": "i"}}),
        "not json",
    ]
    summary = probe.event_summary(lines)
    assert summary.counts == {"assistant.message": 2, "assistant.message_delta": 2}
    assert summary.unknown == ["assistant.message_delta"]
    assert summary.deltas == ["assistant.message_delta"]
    assert summary.missing == {"assistant.message": 1}
    assert summary.not_json == 1
