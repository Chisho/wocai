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
import tempfile
from pathlib import Path
from types import SimpleNamespace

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
    "### 8.9 A path with a space and parentheses",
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
    "## 20. Custom instructions: AGENTS.md in a git folder",
]
"""The headings of the report. .docs/copilot-connection.md names them, so
they do not change; a new part comes after the checklist."""

GH_TOKEN_VALUE = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
PAT_VALUE = "github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop"
NEWLINE_TOKEN = "gho_" + "N3wl1n3T0k3nV4lu3xxxxxxxxxxxxxxxxxxx"
TAB_TOKEN = "ghs_" + "T4bT0k3nV4lu3yyyyyyyyyyyyyyyyyyyyyyy"
"""Tokens that come after a JSON escape: in a JSON line, the letter n of
\\n (or t of \\t) is just before them."""

FAKE_WOCAI = """\
import os
import sys


def main():
    sys.stderr.write("INFO: a log line on stderr\\n")
    sys.stderr.flush()
    print("fake wocai ran")
    sys.exit(int(os.environ.get("FAKE_WOCAI_EXIT", "0")))


if __name__ == "__main__":
    main()
"""
"""A `wocai` package whose `python -m wocai` writes to stderr, as uvicorn does."""

FAKE_PIP = """\
import sys

sys.stderr.write("[notice] a pip notice on stderr\\n")
"""
"""A `pip` package that writes a notice to stderr and exits 0, as pip does."""

FAKE_NODE = "@echo v22.12.0\r\n"
FAKE_NPM = (
    "@echo npm warn: a warning on stderr 1>&2\r\n"
    '@if "%1"=="run" if defined FAKE_NPM_FAIL exit /b 3\r\n'
    "@exit /b 0\r\n"
)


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


def _fake_venv(root: Path, packages: dict[str, str]) -> None:
    """`root/.venv`: the launcher and pyvenv.cfg of the repo's .venv (so the
    same Python 3.12), with only `packages` (name -> text of __main__.py) in
    its site-packages."""
    venv = root / ".venv"
    (venv / "Scripts").mkdir(parents=True)
    shutil.copy2(REPO / ".venv" / "pyvenv.cfg", venv / "pyvenv.cfg")
    shutil.copy2(REPO / ".venv" / "Scripts" / "python.exe", venv / "Scripts" / "python.exe")
    for name, main in packages.items():
        package = venv / "Lib" / "site-packages" / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "__main__.py").write_text(main, encoding="utf-8")


def _redirected(script: Path, log: Path, env: dict[str, str]) -> tuple[int, str]:
    """Run `script` as `& script *> log`, the way a user keeps its output in a
    file. Gives the exit code and the log (Windows PowerShell writes it in
    UTF-16)."""
    command = f"& '{script}' *> '{log}'; exit $LASTEXITCODE"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    return done.returncode, log.read_text(encoding="utf-16", errors="replace")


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


def _start_layout(tmp_path: Path, name: str) -> Path:
    root = _layout(tmp_path, name)
    (root / "frontend" / "dist").mkdir(parents=True)
    (root / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    _fake_venv(root, {"wocai": FAKE_WOCAI})
    return root


@pytest.mark.parametrize("name", ["start.ps1", "dev.ps1"])
def test_start_and_dev_go_on_after_stderr_lines_when_the_output_is_redirected(tmp_path: Path, name: str) -> None:
    root = _start_layout(tmp_path, name)
    code, log = _redirected(root / name, tmp_path / "out.log", _env(FAKE_WOCAI_EXIT=None))
    assert "a log line on stderr" in log
    assert "fake wocai ran" in log
    assert "Wocai stopped." in log, log
    assert code == 0, log


@pytest.mark.parametrize("name", ["start.ps1", "dev.ps1"])
def test_start_and_dev_give_the_exit_code_of_the_app(tmp_path: Path, name: str) -> None:
    root = _start_layout(tmp_path, name)
    code, log = _redirected(root / name, tmp_path / "out.log", _env(FAKE_WOCAI_EXIT="3"))
    assert "Wocai stopped with exit code 3." in log, log
    assert code == 3, log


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


def _setup_layout(tmp_path: Path) -> tuple[Path, str]:
    """A repo copy with setup.ps1, a 3.12 .venv whose pip writes a notice to
    stderr, and a PATH whose node and npm are fakes (npm warns on stderr)."""
    root = _layout(tmp_path, "setup.ps1")
    (root / "frontend").mkdir()
    _fake_venv(root, {"pip": FAKE_PIP})
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "node.cmd").write_text(FAKE_NODE, encoding="ascii", newline="")
    (bin_dir / "npm.cmd").write_text(FAKE_NPM, encoding="ascii", newline="")
    return root, os.pathsep.join([str(bin_dir), _system_path()])


def test_setup_goes_on_after_stderr_lines_when_the_output_is_redirected(tmp_path: Path) -> None:
    root, path = _setup_layout(tmp_path)
    code, log = _redirected(root / "setup.ps1", tmp_path / "setup.log", _env(PATH=path, FAKE_NPM_FAIL=None))
    assert "a pip notice on stderr" in log
    assert "a warning on stderr" in log
    assert "Setup is complete" in log, log
    assert code == 0, log


def test_setup_stops_with_its_message_when_a_step_fails(tmp_path: Path) -> None:
    root, path = _setup_layout(tmp_path)
    code, log = _redirected(root / "setup.ps1", tmp_path / "setup.log", _env(PATH=path, FAKE_NPM_FAIL="1"))
    assert "This step failed (exit code 3): npm run build" in log, log
    assert "Setup is complete" not in log
    assert code != 0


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
        {"emit": {"type": "tool.execution_complete",
                  "data": {"toolName": "shell", "result": {"content": f"output:\n{NEWLINE_TOKEN}"}}}},
        {"emit": {"type": "assistant.message", "data": {"content": f"a\t{TAB_TOKEN}"}}},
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

    for value in ("ghp_", "github_pat_", NEWLINE_TOKEN, TAB_TOKEN):
        assert value not in report, value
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

    checklist = report[places[HEADINGS.index("## 19. Checklist")]:places[-1]]
    assert _checklist_items(checklist.splitlines()) == _expected_items()
    assert "--no-custom-instructions` (not a flag of Wocai; see section 20) is in the help text" in report
    assert "write(" in report[places[HEADINGS.index("### 8.9 A path with a space and parentheses")]:]
    assert "Wocai (EU) test" in report
    agents_md = report[places[-1]:]
    assert "AGENTS.md" in agents_md and "WOCAI-MARKER" in agents_md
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
        json.dumps({"GH_TOKEN": "x"}),
        "GH_TOKEN: x",
        "GH_TOKEN                       abcdef0123456789",
        "export GH_TOKEN x",
        "$env:GITHUB_TOKEN abc",
        json.dumps({"content": "Name    Value\nGH_TOKEN    abc"}),
        "GH_TOKEN is not set",
        "GH_ENTERPRISE_TOKEN=abc",
        "GITHUB_ENTERPRISE_TOKEN: abc",
    ],
)
def test_redact_removes_each_line_with_a_token(line: str) -> None:
    probe = _probe_module()
    text, removed = probe.redact(f"before\n{line}\nafter")
    assert text == f"before\n{probe.REDACTED}\nafter"
    assert removed == 1


@pytest.mark.parametrize("before", ["\n", "\t", "\r"])
def test_redact_removes_a_token_after_a_json_escape(before: str) -> None:
    probe = _probe_module()
    line = json.dumps({"type": "tool.execution_complete", "data": {"result": {"content": f"output:{before}{NEWLINE_TOKEN}"}}})
    assert probe.redact(line) == (probe.REDACTED, 1)
    assert probe.redact(json.dumps({"x": f"name:{before}GH_TOKEN=abc"})) == (probe.REDACTED, 1)


def test_redact_keeps_lines_without_a_token() -> None:
    """A token name in a sentence stays: the sign-in errors of sections 13
    and 14 can name the variables, and the report needs those texts."""
    probe = _probe_module()
    text = (
        "ghp_ is a prefix\n"
        "The token names: COPILOT_GITHUB_TOKEN, GH_TOKEN\n"
        "Set GH_TOKEN to sign in, or run /login\n"
        + json.dumps({"type": "session.error", "data": {"message": "No sign-in. Set GITHUB_TOKEN or run /login."}})
    )
    assert probe.redact(text) == (text, 0)


def _checklist_items(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("### 19.")]


def _expected_items() -> list[str]:
    probe = _probe_module()
    return [f"### 19.{number} {title}" for number, title in enumerate(probe.CHECKLIST_TITLES, start=1)]


@pytest.mark.parametrize(
    "probe_state",
    [
        {"facts": {}, "missing": "", "start_note": ""},
        {"facts": {"events": None}, "missing": "", "start_note": ""},
        {"facts": {}, "missing": "Copilot CLI was not found (copilot).", "start_note": ""},
    ],
    ids=["nothing seen", "no JSON line", "Copilot missing"],
)
def test_the_checklist_has_the_same_numbered_items_in_each_case(probe_state: dict) -> None:
    probe = _probe_module()
    assert _checklist_items(probe.checklist(SimpleNamespace(**probe_state))) == _expected_items()


def test_the_report_without_copilot_has_every_heading_and_item(tmp_path: Path) -> None:
    report = tmp_path / REPORT
    temp = tmp_path / "temp"
    temp.mkdir()
    done = subprocess.run(
        [str(REPO / ".venv" / "Scripts" / "python.exe"), "-I", str(REPO / PROBE_HELPER), "--report", str(report)],
        capture_output=True,
        text=True,
        env=_env(WOCAI_COPILOT_COMMAND=json.dumps(["wocai-probe-no-such-program"]), TEMP=str(temp), TMP=str(temp)),
        timeout=120,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    text = report.read_text(encoding="utf-8")
    assert all(heading + "\n" in text for heading in HEADINGS)
    assert _checklist_items(text.splitlines()) == _expected_items()
    assert "winget install GitHub.Copilot" in text


def _suggestion(lines: list[str], item: str) -> str:
    start = next(index for index, line in enumerate(lines) if line.startswith(f"### {item} "))
    return next(line for line in lines[start:] if line.startswith("- Suggestion: "))


def _events_item(lines: list[str]) -> str:
    probe = _probe_module()
    state = SimpleNamespace(facts={"events": probe.event_summary(lines)}, missing="", start_note="")
    return _suggestion(probe.checklist(state), "19.5")


@pytest.mark.parametrize(
    "obeyed, flag, mark",
    [(True, True, "CHANGE"), (True, False, "LOOK"), (False, True, "OK"), (False, False, "OK"), (None, True, "LOOK")],
)
def test_the_agents_md_item_asks_for_the_flag_only_when_copilot_obeys_and_the_flag_exists(obeyed, flag, mark) -> None:
    """Ruling R34, F1: the flag goes into `copilot_args` only when the probe
    shows both that Copilot obeys an AGENTS.md and that the flag exists."""
    probe = _probe_module()
    state = SimpleNamespace(facts={"agents_md_marker": obeyed, "no_custom_flag": flag}, missing="", start_note="")
    number = probe.CHECKLIST_TITLES.index("Custom instructions from AGENTS.md (sections 3, 20)") + 1
    assert _suggestion(probe.checklist(state), f"19.{number}") == f"- Suggestion: {mark}"


def test_the_new_items_come_after_the_old_ones() -> None:
    """The numbers 19.1 to 19.24 do not change (ruling R34)."""
    probe = _probe_module()
    assert probe.CHECKLIST_TITLES[23] == "Processes and time (section 18)"
    assert probe.CHECKLIST_TITLES[24:] == (
        "Custom instructions from AGENTS.md (sections 3, 20)",
        "A path with a space and parentheses (section 8.9)",
    )


def test_a_known_event_with_an_empty_text_asks_for_a_look() -> None:
    lines = [
        json.dumps({"type": "assistant.message", "data": {"content": ""}}),
        json.dumps({"type": "tool.execution_complete", "data": {"toolName": "shell", "result": {"content": ""}}}),
        json.dumps({"type": "result", "data": {"content": "done"}}),
    ]
    assert _events_item(lines) == "- Suggestion: LOOK"


def test_an_unknown_event_type_asks_for_a_change() -> None:
    lines = [
        json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": "d"}}),
        json.dumps({"type": "result", "data": {"content": "done"}}),
    ]
    assert _events_item(lines) == "- Suggestion: CHANGE"


async def test_a_deny_case_that_fails_lets_the_later_cases_run(tmp_path: Path, monkeypatch) -> None:
    probe = _probe_module()
    script = tmp_path / "fake-copilot-runs.json"
    script.write_text(json.dumps({"runs": []}), encoding="utf-8")
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(script))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    cases = probe._deny_cases

    def broken_first_case():
        items = cases()

        def prepare(place):
            raise RuntimeError("the test breaks this case")

        items[0].prepare = prepare
        return items

    monkeypatch.setattr(probe, "_deny_cases", broken_first_case)
    p = probe.Probe(tmp_path / REPORT, "5.1")
    p.resolve()
    await probe.part_deny(p)

    first, *later = [case.key for case in cases()]
    assert p.facts[first] == "The probe failed in this case: RuntimeError: the test breaks this case"
    assert "RuntimeError: the test breaks this case" in "\n".join(p.parts[first])
    assert first not in p.runs
    for key in later:
        assert p.facts[key] == "No proof (allowed.txt did not appear either)", key
        assert key in p.runs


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
