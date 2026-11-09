"""The local script executor (copilot-local design §8.2 "Script runs"): a
script runs as a subprocess of the venv's Python, in its cwd, under a time
limit and an output cap. The real executor and real processes: no fake."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

import wocai
from wocai.runtime.scripts import LocalScriptExecutor, ScriptLimits

REPO = Path(wocai.__file__).parents[2]
VENV_SCRIPTS = REPO / ".venv" / "Scripts"
LIMITS = ScriptLimits(timeout_s=30, output_cap_bytes=65_536)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "Ana Maria" / "proiect ştiinţific"
    (root / "run").mkdir(parents=True)
    return root


@pytest.fixture
def executor() -> LocalScriptExecutor:
    return LocalScriptExecutor(venv_scripts=VENV_SCRIPTS)


def script(project: Path, text: str) -> Path:
    path = project / "tool.py"
    path.write_text(text, encoding="utf-8")
    return path


async def run(executor, project: Path, path: Path, *, args=(), limits=LIMITS):
    return await executor.run(
        project_root=project, script=path, cwd=project / "run", args=list(args), limits=limits
    )


async def test_runs_with_venv_python(executor, project):
    result = await run(executor, project, script(project, "import sys\nprint(sys.executable)\n"))
    assert result.exit_code == 0, result.stderr
    assert Path(result.stdout.strip()).is_relative_to(REPO / ".venv")


async def test_cwd_and_args(executor, project):
    path = script(project, "import os, sys\nprint(os.getcwd())\nprint(sys.argv[1:])\n")
    result = await run(executor, project, path, args=["a b", "ţ"])
    assert result.exit_code == 0, result.stderr
    cwd, argv = result.stdout.splitlines()
    assert Path(cwd) == project / "run"
    assert argv == "['a b', 'ţ']"


async def test_a_crash_is_a_result_with_the_traceback(executor, project):
    result = await run(executor, project, script(project, "raise ValueError('deliberate crash')\n"))
    assert result.exit_code == 1 and not result.timed_out and not result.killed
    assert "ValueError: deliberate crash" in result.stderr


def _alive(pid: int) -> bool:
    listing = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
        capture_output=True, text=True, check=True,
    ).stdout
    return f'"{pid}"' in listing


async def test_timeout_kills_tree(executor, project):
    path = script(
        project,
        "import pathlib, subprocess, sys, time\n"
        "child = (\n"
        "    \"import os, pathlib, time; \"\n"
        "    \"pathlib.Path('child.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
        ")\n"
        "subprocess.Popen([sys.executable, '-c', child])\n"
        "time.sleep(60)\n",
    )
    started = time.monotonic()
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=1, output_cap_bytes=4096))
    assert time.monotonic() - started < 20
    assert result.timed_out is True and result.killed is True
    assert result.exit_code is None
    pid_file = project / "run" / "child.pid"
    assert pid_file.is_file(), "the child did not start within the time limit"
    pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _alive(pid), f"the child {pid} is still running"


async def test_output_cap(executor, project):
    cap = 65_536
    path = script(project, "import sys\nsys.stdout.write('x' * 200 * 1024)\n")
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=30, output_cap_bytes=cap))
    assert result.exit_code == 0
    assert result.stdout_truncated is True and result.stderr_truncated is False
    assert len(result.stdout) <= cap
    assert "[wocai: output truncated" in result.stdout


async def test_env_has_systemroot(executor, project):
    path = script(project, "import os\nprint(os.environ['SYSTEMROOT'])\n")
    result = await run(executor, project, path)
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip()


async def test_the_venv_scripts_come_first_on_the_path(executor, project):
    path = script(project, "import os\nprint(os.environ['PATH'].split(os.pathsep)[0])\n")
    result = await run(executor, project, path)
    assert Path(result.stdout.strip()) == VENV_SCRIPTS


async def test_pip_in_a_script_has_no_package_index(executor, project):
    """The venv is the one that Wocai runs in: pip cannot download a
    package into it (ruling R34, F2)."""
    path = script(project, "import os\nprint(os.environ.get('PIP_NO_INDEX'))\n")
    result = await run(executor, project, path)
    assert result.stdout.strip() == "1"


async def test_non_ascii_output_reaches_the_result(executor, project):
    result = await run(executor, project, script(project, "print('raport ştiinţific')\n"))
    assert result.exit_code == 0, result.stderr
    # Intact: print() writes CRLF on Windows, and the record keeps it.
    assert result.stdout == "raport ştiinţific\r\n"


async def test_a_python_that_cannot_start_raises(project, tmp_path):
    from wocai.runtime.scripts import ScriptStartError

    missing = LocalScriptExecutor(venv_scripts=tmp_path / "no-venv" / "Scripts")
    with pytest.raises(ScriptStartError, match="no-venv"):
        await run(missing, project, script(project, "print(1)\n"))


SLEEPING_CHILD = (
    "import pathlib, subprocess, sys, time\n"
    "child = (\n"
    "    \"import os, pathlib, time; \"\n"
    "    \"pathlib.Path('child.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
    ")\n"
    "subprocess.Popen([sys.executable, '-c', child])\n"
    "while not pathlib.Path('child.pid').exists():\n"
    "    time.sleep(0.05)\n"
    "print('ready', flush=True)\n"
    "time.sleep(60)\n"
)


async def test_a_cancel_kills_the_tree_then_goes_on(executor, project):
    import asyncio

    task = asyncio.create_task(run(executor, project, script(project, SLEEPING_CHILD)))
    pid_file = project / "run" / "child.pid"
    async with asyncio.timeout(20):
        while not pid_file.is_file() or not pid_file.read_text(encoding="utf-8"):
            await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    pid = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _alive(pid), f"the child {pid} is still running"


def _pid(project: Path, name: str = "child.pid") -> int:
    return int((project / "run" / name).read_text(encoding="utf-8"))


def _dead_soon(pid: int) -> bool:
    """True when the process is gone within 5 s (TerminateJobObject is
    asynchronous)."""
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    return not _alive(pid)


def _left_over(extra: str = "") -> str:
    """A script that starts a child that sleeps 60 s, waits for its pid
    file, then ends at once with exit code 0."""
    return (
        "import pathlib, subprocess, sys, time\n"
        "child = (\n"
        "    \"import os, pathlib, time; \"\n"
        "    \"pathlib.Path('child.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
        ")\n"
        f"subprocess.Popen([sys.executable, '-c', child]{extra})\n"
        "while not pathlib.Path('child.pid').exists():\n"
        "    time.sleep(0.05)\n"
        "print('started', flush=True)\n"
    )


@pytest.mark.parametrize(
    "extra",
    ["", ", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL"],
    ids=["holds-the-pipes", "no-pipes"],
)
async def test_a_child_left_after_the_script_ended_is_killed_and_reported(executor, project, extra):
    """The script ends at once; its child would sleep 60 s. The executor
    kills it when the script ends — not at the time limit — and the record
    says so. The script's own exit code stays."""
    started = time.monotonic()
    result = await run(executor, project, script(project, _left_over(extra)))
    assert time.monotonic() - started < 15
    assert result.exit_code == 0 and result.killed is True and result.timed_out is False
    assert result.stdout.startswith("started")
    assert "was still running after the script ended; Wocai killed it" in result.stderr
    assert _dead_soon(_pid(project)), "the left-over child is still running"


async def test_a_grandchild_whose_parent_ended_dies_at_the_time_limit(executor, project):
    """The script starts a child, the child starts a grandchild and ends.
    The grandchild has no parent in the tree, so only the job reaches it."""
    path = script(
        project,
        "import pathlib, subprocess, sys, time\n"
        "grandchild = (\n"
        "    \"import os, pathlib, time; \"\n"
        "    \"pathlib.Path('grandchild.pid').write_text(str(os.getpid())); time.sleep(60)\"\n"
        ")\n"
        "child = f'import subprocess, sys; subprocess.Popen([sys.executable, \"-c\", {grandchild!r}])'\n"
        "subprocess.run([sys.executable, '-c', child])\n"
        "while not pathlib.Path('grandchild.pid').exists():\n"
        "    time.sleep(0.05)\n"
        "time.sleep(60)\n",
    )
    started = time.monotonic()
    result = await run(executor, project, path, limits=ScriptLimits(timeout_s=3, output_cap_bytes=4096))
    assert time.monotonic() - started < 20
    assert result.timed_out is True and result.killed is True and result.exit_code is None
    assert _dead_soon(_pid(project, "grandchild.pid")), "the grandchild is still running"


async def test_kill_tree_ends_the_job_and_never_hangs(project):
    """A grandchild whose parent ended holds the pipes: `proc.wait()` alone
    would wait for it. kill_tree ends it with the job, and returns."""
    import asyncio

    from wocai.runtime.scripts import kill_tree, start_contained

    code = (
        "import subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', "
        "'import os, pathlib, time; pathlib.Path(\"gc.pid\").write_text(str(os.getpid())); time.sleep(60)']); "
        "time.sleep(60)"
    )
    proc = await start_contained(
        str(VENV_SCRIPTS / "python.exe"), "-c", code, cwd=str(project / "run"),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    async with asyncio.timeout(20):
        while not (project / "run" / "gc.pid").is_file() or not (project / "run" / "gc.pid").read_text():
            await asyncio.sleep(0.05)
    started = time.monotonic()
    await kill_tree(proc, grace_s=5)
    assert time.monotonic() - started < 7
    assert proc.returncode is not None
    assert _dead_soon(_pid(project, "gc.pid"))
    await kill_tree(proc, grace_s=1)  # a second call is harmless


async def test_the_tokens_of_the_app_do_not_reach_a_script(executor, project, monkeypatch):
    names = (
        "COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
        "WOCAI_CALLS",
    )
    for name in names:
        monkeypatch.setenv(name, "secret-value")
    monkeypatch.setenv("WOCAI_SOMETHING_ELSE", "kept")
    path = script(
        project,
        "import os\n"
        f"print([name for name in {names!r} if name in os.environ])\n"
        "print(os.environ.get('WOCAI_SOMETHING_ELSE'))\n",
    )
    result = await run(executor, project, path)
    assert result.stdout.splitlines() == ["[]", "kept"]


async def test_start_contained_fails_closed_when_no_thread_is_found(monkeypatch, tmp_path):
    """A process that cannot be resumed must not stay suspended: the start
    fails with an error, and the process is ended."""
    from wocai.runtime import scripts

    monkeypatch.setattr(scripts, "_Thread32First", lambda *args: 0)
    with pytest.raises(OSError, match="no thread"):
        await scripts.start_contained(
            str(VENV_SCRIPTS / "python.exe"), "-c", "pass", cwd=str(tmp_path), stdin=subprocess.DEVNULL
        )
