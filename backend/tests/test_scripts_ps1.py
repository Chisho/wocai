"""The scripts for testers (copilot-local design §6 and §17, Task 9):
setup.ps1, start.ps1, dev.ps1 and probe-copilot.ps1 at the repo root, the
probe's helper probe_copilot.py, and start.cmd.

Each PowerShell script must parse in Windows PowerShell 5.1 and hold ASCII
text only (5.1 reads a file without a BOM in the code page of the machine).
start.cmd is the one file with CRLF line endings, because cmd.exe needs them.
A script that needs what setup.ps1 makes must stop and name setup.ps1.
setup.ps1 must stop before it changes a file when a prerequisite is missing.
The probe must ask first, and its report must never hold a token value. Each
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
import time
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

FAKE_WOCAI_REPORTING = """\
import os
import sys


def main():
    print("cwd=" + os.getcwd())
    print("port=" + os.environ.get("WOCAI_PORT", ""))
    print("projects=" + os.environ.get("WOCAI_PROJECTS_ROOT", ""))
    print("policy=" + os.environ.get("PSExecutionPolicyPreference", ""))
    sys.stderr.write("an app error on stderr\\n")
    sys.stdout.flush()
    sys.stderr.flush()
    if "FAKE_WOCAI_STOPPED" in os.environ:
        open(os.environ["FAKE_WOCAI_STOPPED"], "w").close()
    sys.exit(int(os.environ.get("FAKE_WOCAI_EXIT", "0")))


if __name__ == "__main__":
    main()
"""
"""A `wocai` package that shows what the app gets from start.cmd and start.ps1."""

FAKE_PIP = """\
import os
import sys

sys.stderr.write("[notice] a pip notice on stderr\\n")
if "FAKE_POLICY_LOG" in os.environ:
    with open(os.environ["FAKE_POLICY_LOG"], "a") as log:
        log.write("pip " + os.environ.get("PSExecutionPolicyPreference", "") + "\\n")
"""
"""A `pip` package that writes a notice to stderr and exits 0, as pip does."""

FAKE_NODE = "@echo v22.12.0\r\n"
FAKE_TOOL = """\
public static class FakeTool {
    public static int Main() {
        string here = System.AppDomain.CurrentDomain.BaseDirectory;
        System.Console.WriteLine(System.IO.File.ReadAllText(here + "answer.txt").Trim());
        return 0;
    }
}
"""
"""A program that prints the text of answer.txt in its folder and exits 0. The
setup asks for `node.exe` and `.venv\\Scripts\\python.exe` by these names, so a
`.cmd` file cannot stand in for them."""


def _fake_npm(name: str) -> str:
    """An `npm.cmd` that warns on stderr, adds `name`, its arguments and PATH to
    the file FAKE_NPM_LOG, adds the execution policy it got to FAKE_POLICY_LOG,
    and fails at `run` when FAKE_NPM_FAIL is set."""
    return (
        "@echo npm warn: a warning on stderr 1>&2\r\n"
        '@if defined FAKE_POLICY_LOG >>"%FAKE_POLICY_LOG%" echo npm %PSExecutionPolicyPreference%\r\n'
        f'@if defined FAKE_NPM_LOG >>"%FAKE_NPM_LOG%" echo {name} %1 %2 PATH=%PATH%\r\n'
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


def _layout(tmp_path: Path, *names: str, folder: str = "repo") -> Path:
    """A temporary repo folder with copies of the files `names` only."""
    root = tmp_path / folder
    root.mkdir()
    for name in names:
        shutil.copy2(REPO / name, root / name)
    return root


def _link_venv(root: Path) -> None:
    """`root/.venv` becomes a junction to the repo's .venv: a supported Python
    with Wocai installed, and nothing is copied."""
    make_junction(root / ".venv", REPO / ".venv")


def _fake_venv(root: Path, packages: dict[str, str]) -> None:
    """`root/.venv`: the launcher and pyvenv.cfg of the repo's .venv (so the
    same Python), with only `packages` (name -> text of __main__.py) in its
    site-packages."""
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


def _in_one_window(script: Path, tmp_path: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run `script` in a PowerShell that has Bypass and goes on after it, as a
    user's window does. The window then prints `after=` and its policy variable."""
    command = f"& '{script}'; Write-Output ('after=' + $env:PSExecutionPolicyPreference)"
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=120,
    )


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


def _start_layout(tmp_path: Path, *names: str, folder: str = "repo", app: str = FAKE_WOCAI) -> Path:
    root = _layout(tmp_path, *names, folder=folder)
    (root / "frontend" / "dist").mkdir(parents=True)
    (root / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    _fake_venv(root, {"wocai": app})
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


@pytest.mark.parametrize("name", ["start.ps1", "dev.ps1"])
def test_start_and_dev_keep_the_bypass_policy_from_the_app(tmp_path: Path, name: str) -> None:
    """-ExecutionPolicy Bypass sets a variable that each child gets. Copilot's
    shells and scripts must not get it."""
    root = _start_layout(tmp_path, name, app=FAKE_WOCAI_REPORTING)
    done = _powershell(root / name, env=_env(FAKE_WOCAI_EXIT=None))
    assert done.returncode == 0, _said(done)
    assert "policy=\n" in done.stdout, done.stdout
    assert "Wocai stopped." in done.stdout


@pytest.mark.parametrize("name", ["start.ps1", "dev.ps1"])
@pytest.mark.parametrize("code", ["0", "3"], ids=["good stop", "failed stop"])
def test_a_typed_start_gives_the_policy_back_to_its_window(tmp_path: Path, name: str, code: str) -> None:
    """When you type the script, its process is your PowerShell window."""
    root = _start_layout(tmp_path, name, app=FAKE_WOCAI_REPORTING)
    done = _in_one_window(root / name, tmp_path, _env(FAKE_WOCAI_EXIT=code))
    assert "policy=\n" in done.stdout
    assert "after=Bypass" in done.stdout, done.stdout


def test_probe_keeps_the_bypass_policy_from_its_python(tmp_path: Path) -> None:
    root = _layout(tmp_path, "probe-copilot.ps1")
    (root / PROBE_HELPER).write_text(
        'import os\nprint("policy=" + os.environ.get("PSExecutionPolicyPreference", ""))\n', encoding="utf-8"
    )
    _link_venv(root)
    done = _powershell(root / "probe-copilot.ps1", stdin="y\n", env=_env())
    assert done.returncode == 0, _said(done)
    assert "policy=\n" in done.stdout, done.stdout


# -- start.cmd --------------------------------------------------------------------

CLOSE_PROMPT = "Push any key to close this window."


def _start_cmd_line(root: Path) -> str:
    """The command line of a double-click: `cmd /c`, then a quoted command that
    is in quotes again. A list of arguments cannot give this form: Python puts
    one pair of quotes around a path, and cmd.exe removes them before it reads
    a `&`."""
    return f'cmd.exe /d /c ""{root / "start.cmd"}" "'


def _start_cmd(root: Path, *, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run start.cmd with no console input, so that its pause stops at once."""
    return subprocess.run(
        _start_cmd_line(root),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=cwd,
        timeout=120,
    )


def _start_cmd_layout(tmp_path: Path, folder: str = "repo") -> Path:
    return _start_layout(tmp_path, "start.cmd", "start.ps1", folder=folder, app=FAKE_WOCAI_REPORTING)


def test_start_cmd_is_ascii_text_with_crlf_line_endings() -> None:
    data = (REPO / "start.cmd").read_bytes()
    assert data.isascii()
    assert data.endswith(b"\r\n")
    assert data.count(b"\n") == data.count(b"\r\n"), "start.cmd has a line without CRLF"


def test_git_gives_each_cmd_file_crlf_line_endings() -> None:
    """The first rule asks for LF in every text file. A later rule wins."""
    rules = (REPO / ".gitattributes").read_text(encoding="ascii").splitlines()
    assert rules.index("*.cmd text eol=crlf") > rules.index("* text=auto eol=lf")


@pytest.mark.parametrize("code", [0, 3])
def test_start_cmd_gives_the_exit_code_of_the_app(tmp_path: Path, code: int) -> None:
    root = _start_cmd_layout(tmp_path)
    done = _start_cmd(root, env=_env(FAKE_WOCAI_EXIT=str(code)))
    assert done.returncode == code, _said(done)
    assert "an app error on stderr" in done.stderr
    assert CLOSE_PROMPT in done.stdout


def test_start_cmd_keeps_the_message_of_start_ps1_visible(tmp_path: Path) -> None:
    root = _layout(tmp_path, "start.cmd", "start.ps1")
    done = _start_cmd(root)
    assert done.returncode == 1, _said(done)
    assert done.stdout.index("Run setup.ps1 first.") < done.stdout.index(CLOSE_PROMPT)


def test_start_cmd_keeps_an_error_of_powershell_visible(tmp_path: Path) -> None:
    root = _layout(tmp_path, "start.cmd")
    done = _start_cmd(root)
    assert done.returncode != 0
    assert "start.ps1" in done.stdout + done.stderr
    assert CLOSE_PROMPT in done.stdout


def test_start_cmd_runs_the_app_in_the_repo_from_any_folder(tmp_path: Path) -> None:
    root = _start_cmd_layout(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    done = _start_cmd(root, env=_env(FAKE_WOCAI_EXIT=None), cwd=elsewhere)
    assert done.returncode == 0, _said(done)
    assert f"cwd={root}\n" in done.stdout


def test_start_cmd_keeps_the_bypass_policy_from_the_app(tmp_path: Path) -> None:
    done = _start_cmd(_start_cmd_layout(tmp_path), env=_env(FAKE_WOCAI_EXIT=None))
    assert done.returncode == 0, _said(done)
    assert "policy=\n" in done.stdout, done.stdout


def test_start_cmd_gives_the_environment_to_the_app(tmp_path: Path) -> None:
    root = _start_cmd_layout(tmp_path)
    projects = str(tmp_path / "My R&D projects!")
    done = _start_cmd(root, env=_env(FAKE_WOCAI_EXIT=None, WOCAI_PORT="8710", WOCAI_PROJECTS_ROOT=projects))
    assert done.returncode == 0, _said(done)
    assert "Open http://localhost:8710" in done.stdout
    assert "port=8710\n" in done.stdout
    assert f"projects={projects}\n" in done.stdout


@pytest.mark.parametrize("folder", ["two words", "R&D", "ready!", "R & D, ready! now"])
def test_start_cmd_works_in_a_folder_with_a_space_an_ampersand_or_an_exclamation_mark(tmp_path: Path, folder: str) -> None:
    root = _start_cmd_layout(tmp_path, folder)
    done = _start_cmd(root, env=_env(FAKE_WOCAI_EXIT="3"))
    assert done.returncode == 3, _said(done)
    assert f"cwd={root}\n" in done.stdout
    assert CLOSE_PROMPT in done.stdout


def test_start_cmd_waits_for_a_key_in_a_console(tmp_path: Path) -> None:
    """A hidden console stands in for the window of a double-click."""
    root = _start_cmd_layout(tmp_path)
    stopped = tmp_path / "stopped"
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    process = subprocess.Popen(
        _start_cmd_line(root),
        env=_env(FAKE_WOCAI_EXIT=None, FAKE_WOCAI_STOPPED=str(stopped)),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        startupinfo=hidden,
    )
    try:
        deadline = time.monotonic() + 60
        while not stopped.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        assert stopped.exists(), "the fake app did not run"
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=5)
    finally:
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
        process.wait(timeout=30)


# -- setup.ps1 ------------------------------------------------------------------


@pytest.fixture(scope="session")
def fake_tool(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The compiled FAKE_TOOL. The compiler of Windows PowerShell makes it, so
    this needs no network."""
    folder = tmp_path_factory.mktemp("fake-tool")
    source = folder / "FakeTool.cs"
    exe = folder / "fake-tool.exe"
    source.write_text(FAKE_TOOL, encoding="ascii")
    command = f"Add-Type -Path '{source}' -OutputAssembly '{exe}' -OutputType ConsoleApplication"
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert exe.is_file(), done.stdout + done.stderr
    return exe


def _answering(fake_tool: Path, program: Path, answer: str) -> None:
    """`program` becomes a copy of the fake tool that prints `answer`."""
    program.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fake_tool, program)
    (program.parent / "answer.txt").write_text(answer, encoding="ascii")


def _bin_with_node(tmp_path: Path, node: str = FAKE_NODE) -> Path:
    """The folder `bin`, with the fakes of the `node` and `npm` on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "node.cmd").write_text(node, encoding="ascii", newline="")
    (bin_dir / "npm.cmd").write_text(_fake_npm("path-npm"), encoding="ascii", newline="")
    return bin_dir


def _fake_py(tmp_path: Path, bin_dir: Path, version: str) -> Path:
    """A `py.cmd` in `bin_dir` for which each Python is `version`. It adds its
    first two arguments to the file that it gives back, and `py -3 -m venv
    <folder>` copies a fake .venv to the folder."""
    _fake_venv(tmp_path / "made", {"pip": FAKE_PIP})
    log = tmp_path / "py.log"
    (bin_dir / "py.cmd").write_text(
        f'@>>"{log}" echo %1 %2\r\n'
        f'@if "%1"=="-3" if "%2"=="-c" echo {version}\r\n'
        f'@if "%2"=="-m" xcopy /e /i /q /y "{tmp_path / "made" / ".venv"}" "%~4" >nul\r\n'
        "@exit /b 0\r\n",
        encoding="ascii",
        newline="",
    )
    return log


@pytest.mark.parametrize("version", ["3.12", "3.14"])
def test_setup_makes_the_venv_with_py_3_for_a_supported_python(tmp_path: Path, version: str) -> None:
    root = _layout(tmp_path, "setup.ps1")
    (root / "frontend").mkdir()
    bin_dir = _bin_with_node(tmp_path)
    calls = _fake_py(tmp_path, bin_dir, version)
    path = os.pathsep.join([str(bin_dir), _system_path()])
    code, log = _redirected(root / "setup.ps1", tmp_path / "setup.log", _env(PATH=path, FAKE_NPM_FAIL=None))
    assert f"Python {version} was found (py -3)." in log, log
    assert "Setup is complete" in log, log
    assert code == 0, log
    assert (root / ".venv" / "Scripts" / "python.exe").is_file()
    assert calls.read_text(encoding="ascii").split("\n")[:2] == ["-3 -c", "-3 -m"]


@pytest.mark.parametrize("version", ["3.11", "3.9"])
def test_setup_stops_when_py_3_gives_an_older_python(tmp_path: Path, version: str) -> None:
    root = _layout(tmp_path, "setup.ps1")
    bin_dir = _bin_with_node(tmp_path)
    calls = _fake_py(tmp_path, bin_dir, version)
    done = _powershell(root / "setup.ps1", env=_env(PATH=os.pathsep.join([str(bin_dir), _system_path()])))
    assert done.returncode != 0
    said = _said(done)
    assert f"Python 3.12 or later was not found (the command 'py -3' gave Python {version})." in said
    assert "winget install" in said
    assert "Node.js" not in said
    assert not (root / ".venv").exists()
    assert calls.read_text(encoding="ascii").split() == ["-3", "-c"]


def test_setup_stops_when_python_is_missing(tmp_path: Path) -> None:
    root = _layout(tmp_path, "setup.ps1")
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    assert "Python 3.12 or later was not found (the command 'py -3' did not answer)." in _said(done)
    assert not (root / ".venv").exists()


@pytest.mark.parametrize("version", ["3.12", "3.14"])
def test_setup_accepts_a_venv_with_a_supported_python(tmp_path: Path, fake_tool: Path, version: str) -> None:
    root = _layout(tmp_path, "setup.ps1")
    (root / "frontend").mkdir()
    _answering(fake_tool, root / ".venv" / "Scripts" / "python.exe", version)
    path = os.pathsep.join([str(_bin_with_node(tmp_path)), _system_path()])
    code, log = _redirected(root / "setup.ps1", tmp_path / "setup.log", _env(PATH=path, FAKE_NPM_FAIL=None))
    assert f"The folder .venv has Python {version}." in log, log
    assert "Setup is complete" in log, log
    assert code == 0, log


@pytest.mark.parametrize("version", ["3.11", "3.9"])
def test_setup_stops_when_the_venv_has_an_older_python(tmp_path: Path, fake_tool: Path, version: str) -> None:
    root = _layout(tmp_path, "setup.ps1")
    python = root / ".venv" / "Scripts" / "python.exe"
    _answering(fake_tool, python, version)
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    said = _said(done)
    assert f"The folder .venv has Python {version}. Wocai needs Python 3.12 or later in .venv." in said
    assert "Remove-Item" in said
    assert python.is_file()


def test_setup_stops_when_the_venv_has_no_working_python(tmp_path: Path) -> None:
    root = _layout(tmp_path, "setup.ps1")
    scripts = root / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    # A program that is not Python: it does not answer the version question.
    shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "where.exe", scripts / "python.exe")
    done = _powershell(root / "setup.ps1", env=_env(PATH=_system_path()))
    assert done.returncode != 0
    said = _said(done)
    assert "The folder .venv has no working Python. Wocai needs Python 3.12 or later in .venv." in said
    assert "Remove-Item" in said
    assert (scripts / "python.exe").is_file()


def _setup_layout(tmp_path: Path) -> tuple[Path, str]:
    """A repo copy with setup.ps1, a .venv whose pip writes a notice to
    stderr, and a PATH whose node and npm are fakes (npm warns on stderr)."""
    root = _layout(tmp_path, "setup.ps1")
    (root / "frontend").mkdir()
    _fake_venv(root, {"pip": FAKE_PIP})
    return root, os.pathsep.join([str(_bin_with_node(tmp_path)), _system_path()])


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


# -- setup.ps1 and a portable Node.js -----------------------------------------------


def _portable_node(root: Path, fake_tool: Path, version: str) -> Path:
    """`root/.libs/node-v<version>-win-x64` with a node.exe that gives this
    version, and an npm.cmd."""
    folder = root / ".libs" / f"node-v{version}-win-x64"
    _answering(fake_tool, folder / "node.exe", f"v{version}")
    (folder / "npm.cmd").write_text(_fake_npm(folder.name), encoding="ascii", newline="")
    return folder


def _unwrapped(log: str) -> str:
    """The redirect `*>` breaks a long line at the width of the console."""
    return log.replace("\n", "")


def _setup_in_one_process(root: Path, tmp_path: Path, path: str, **changes: str | None) -> tuple[int, str, str, list[str]]:
    """Run setup.ps1 in a PowerShell that goes on after it, as a user's window
    does. Gives the exit code, the log, PATH in that PowerShell after the
    setup, and the lines of FAKE_NPM_LOG."""
    log = tmp_path / "setup.log"
    after = tmp_path / "path-after.txt"
    npm_log = tmp_path / "npm.log"
    command = (
        f"& '{root / 'setup.ps1'}' *> '{log}'; $code = $LASTEXITCODE; "
        f"[IO.File]::WriteAllText('{after}', $env:PATH); "
        f"[IO.File]::WriteAllText('{tmp_path / 'policy-after.txt'}', $env:PSExecutionPolicyPreference); exit $code"
    )
    env = _env(PATH=path, FAKE_NPM_LOG=str(npm_log), **{"FAKE_NPM_FAIL": None, **changes})
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    calls = npm_log.read_text(encoding="ascii").splitlines() if npm_log.exists() else []
    return done.returncode, log.read_text(encoding="utf-16", errors="replace"), after.read_text(encoding="ascii"), calls


def test_setup_prefers_a_portable_node_to_the_tools_on_path(tmp_path: Path, fake_tool: Path) -> None:
    """The node and npm on PATH are competing tools, and this node is too old.
    Only the portable node and npm count."""
    root = _layout(tmp_path, "setup.ps1")
    (root / "frontend").mkdir()
    _fake_venv(root, {"pip": FAKE_PIP})
    bin_dir = _bin_with_node(tmp_path, node="@echo v18.0.0\r\n")
    path = os.pathsep.join([str(bin_dir), _system_path()])
    folder = _portable_node(root, fake_tool, "24.22.1")
    # The zip of Node.js can hold an npm.ps1. PowerShell prefers it to npm.cmd.
    (folder / "npm.ps1").write_text("exit 9\n", encoding="ascii")

    code, log, _after, calls = _setup_in_one_process(root, tmp_path, path)

    assert f"Node.js v24.22.1 was found in {folder}." in _unwrapped(log), log
    assert "Setup is complete" in log, log
    assert code == 0, log
    assert [line.split(" PATH=")[0].split() for line in calls] == [[folder.name, "ci"], [folder.name, "run", "build"]]


def test_setup_uses_the_highest_portable_node_by_number(tmp_path: Path, fake_tool: Path) -> None:
    """As text, 9 comes after 24, and 24.9 after 24.10."""
    root, path = _setup_layout(tmp_path)
    _portable_node(root, fake_tool, "9.11.2")
    _portable_node(root, fake_tool, "24.9.0")
    folder = _portable_node(root, fake_tool, "24.10.0")

    code, log, _after, calls = _setup_in_one_process(root, tmp_path, path)

    assert code == 0, log
    assert {line.split()[0] for line in calls} == {folder.name}


def test_setup_stops_when_the_portable_node_is_too_old(tmp_path: Path, fake_tool: Path) -> None:
    """The version check applies to the Node.js that the setup uses: a good
    Node.js on PATH does not replace it."""
    root, path = _setup_layout(tmp_path)
    folder = _portable_node(root, fake_tool, "18.20.4")

    code, log, _after, calls = _setup_in_one_process(root, tmp_path, path)

    assert code != 0
    assert "Node.js 'v18.20.4' cannot build the UI." in log, log
    assert f"This Node.js is in the folder {folder}." in _unwrapped(log), log
    assert "pip install" not in log
    assert calls == []


def test_setup_ignores_a_folder_without_npm_cmd(tmp_path: Path, fake_tool: Path) -> None:
    root, path = _setup_layout(tmp_path)
    good = _portable_node(root, fake_tool, "22.12.0")
    broken = _portable_node(root, fake_tool, "24.22.1")
    (broken / "npm.cmd").unlink()

    code, log, _after, calls = _setup_in_one_process(root, tmp_path, path)

    assert code == 0, log
    assert f".libs\\{broken.name} is not used" in log, log
    assert {line.split()[0] for line in calls} == {good.name}


def test_setup_uses_path_when_there_is_no_portable_node(tmp_path: Path) -> None:
    root, path = _setup_layout(tmp_path)
    (root / ".libs").mkdir()

    code, log, after, calls = _setup_in_one_process(root, tmp_path, path)

    assert code == 0, log
    assert "Node.js v22.12.0 was found." in log, log
    assert [line.split(" PATH=") for line in calls] == [["path-npm ci ", path], ["path-npm run build", path]]
    assert after == path


@pytest.mark.parametrize("fail", [None, "1"], ids=["good npm steps", "failed npm step"])
def test_setup_gives_path_back_after_the_npm_steps(tmp_path: Path, fake_tool: Path, fail: str | None) -> None:
    root, path = _setup_layout(tmp_path)
    folder = _portable_node(root, fake_tool, "24.22.1")

    code, log, after, calls = _setup_in_one_process(root, tmp_path, path, FAKE_NPM_FAIL=fail)

    assert (code == 0) == (fail is None), log
    assert ("Setup is complete" in log) == (fail is None), log
    assert ("This step failed (exit code 3): npm run build" in log) == (fail is not None), log
    assert all(line.endswith(f" PATH={folder};{path}") for line in calls), calls
    assert len(calls) == 2
    assert after == path


def test_setup_runs_npm_cmd_when_node_is_on_path(tmp_path: Path) -> None:
    """A Node on PATH also has an npm.ps1, and PowerShell prefers it. A step
    has no execution policy of its own, so a machine that refuses scripts
    would refuse npm.ps1 too."""
    root, path = _setup_layout(tmp_path)
    (Path(path.split(os.pathsep)[0]) / "npm.ps1").write_text("exit 9\n", encoding="ascii")
    code, log, _, calls = _setup_in_one_process(root, tmp_path, path)
    assert code == 0, log
    assert [line.split()[0] for line in calls] == ["path-npm", "path-npm"]


@pytest.mark.parametrize("fail", [None, "1"], ids=["good npm steps", "failed npm step"])
def test_setup_keeps_the_bypass_policy_from_pip_and_npm_and_gives_it_back(tmp_path: Path, fail: str | None) -> None:
    root, path = _setup_layout(tmp_path)
    seen = tmp_path / "policy.log"

    code, log, _, _ = _setup_in_one_process(root, tmp_path, path, FAKE_POLICY_LOG=str(seen), FAKE_NPM_FAIL=fail)

    assert (code == 0) == (fail is None), log
    assert [line.strip() for line in seen.read_text(encoding="ascii").splitlines()] == ["pip", "pip", "npm", "npm"]
    assert (tmp_path / "policy-after.txt").read_text(encoding="ascii") == "Bypass"


def test_setup_does_not_change_the_path_of_the_user_or_the_system() -> None:
    text = (REPO / "setup.ps1").read_text(encoding="ascii").lower()
    assert "setx" not in text
    assert "setenvironmentvariable" not in text
    assert "registry" not in text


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
    assert "backend/wocai/copilot/open_mode.py" in checklist
    assert "backend/wocai/assistant/service.py" not in checklist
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


@pytest.mark.parametrize("answer, found", [("3.14.3", True), ("3.12.13", False)])
async def test_the_shell_part_looks_for_the_python_of_the_venv(tmp_path: Path, monkeypatch, answer, found) -> None:
    """The probe runs with the Python of .venv: the shell must find that one,
    whichever supported version it is."""
    probe = _probe_module()
    reply = {"emit": {"type": "tool.execution_complete",
                      "data": {"toolName": "shell", "result": {"content": f"Python {answer}"}}}}
    script = _fake_runs(tmp_path, [[reply, {"emit": {"type": "result", "data": {"content": "done"}}}]])
    monkeypatch.setenv("WOCAI_COPILOT_COMMAND", json.dumps(list(fake_command())))
    monkeypatch.setenv("FAKE_COPILOT_SCRIPT", str(script))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(probe, "VENV_PYTHON", "Python 3.14")
    p = probe.Probe(tmp_path / REPORT, "5.1")
    p.resolve()
    await probe.part_shell(p)
    assert p.facts["shell_python"] is found
    assert "Python 3.14 is in the output" in "\n".join(p.parts["shell"])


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
