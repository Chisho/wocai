import asyncio
import json
import os
from pathlib import Path
from textwrap import dedent

import pytest

from wocai.worker.runner import RequestRefused, check_paths, run_script
from wocai.worker.schema import ScriptLimits, ScriptResult

posix_only = pytest.mark.skipif(
    os.name != "posix",
    reason="process groups and RLIMIT are posix-only; the container run covers this",
)


@pytest.fixture
def run_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "runs" / "20260902-101500"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def scripts(tmp_path: Path) -> Path:
    """Deliberately not inside the run folder.

    Real scripts come from the agent's workspace or from a stage's scripts/
    folder — never from the folder they run in. Keeping the two apart in the
    fixtures is what lets the cwd test mean something.
    """
    folder = tmp_path / "scripts"
    folder.mkdir()
    return folder


def write_script(scripts: Path, name: str, body: str) -> Path:
    path = scripts / name
    path.write_text(dedent(body).lstrip(), encoding="utf-8")
    return path


def limits(**overrides) -> ScriptLimits:
    rails = {"timeout_s": 10.0, "memory_cap_mb": 1024, "output_cap_bytes": 8192}
    rails.update(overrides)
    return ScriptLimits(**rails)


async def test_a_script_runs_in_the_run_folder_not_in_its_own_directory(run_folder, scripts):
    script = write_script(
        scripts,
        "where.py",
        """
        import os
        print(os.getcwd())
        """,
    )
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    assert result.exit_code == 0
    assert Path(result.stdout.strip()) == run_folder.resolve()


async def test_a_relative_write_from_a_script_lands_in_the_run_folder(run_folder, scripts):
    script = write_script(
        scripts,
        "produce.py",
        """
        from pathlib import Path
        Path("table.csv").write_text("a,b\\n1,2\\n", encoding="utf-8")
        """,
    )
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    assert result.exit_code == 0
    assert (run_folder / "table.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"


async def test_arguments_reach_the_script(run_folder, scripts):
    script = write_script(
        scripts,
        "argv.py",
        """
        import sys
        print(" ".join(sys.argv[1:]))
        """,
    )
    result = await run_script(
        script=script, cwd=run_folder, args=("alpha", "beta"), limits=limits()
    )
    assert result.stdout.strip() == "alpha beta"


async def test_a_crashing_script_is_a_result_not_an_exception(run_folder, scripts):
    """SPEC §5's core rule. The traceback is what the agent reads and reacts to,
    so it must arrive as data — an exception here would end the run instead."""
    script = write_script(
        scripts,
        "boom.py",
        """
        raise ValueError("boom")
        """,
    )
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    assert isinstance(result, ScriptResult)
    assert result.exit_code == 1
    assert result.killed is False
    assert result.timed_out is False
    assert "ValueError: boom" in result.stderr
    assert "Traceback" in result.stderr


async def test_a_script_that_does_not_exist_is_a_result_not_an_exception(run_folder, scripts):
    """The agent asking to run a file it has not written yet is an ordinary
    mistake with an obvious fix, so it gets the same treatment as a crash."""
    result = await run_script(
        script=scripts / "absent.py", cwd=run_folder, args=(), limits=limits()
    )
    assert result.exit_code != 0
    assert result.killed is False
    assert "absent.py" in result.stderr


async def test_a_slow_script_is_killed_at_the_timeout(run_folder, scripts):
    script = write_script(
        scripts,
        "slow.py",
        """
        import time
        time.sleep(30)
        """,
    )
    result = await run_script(
        script=script, cwd=run_folder, args=(), limits=limits(timeout_s=0.5)
    )
    assert result.timed_out is True
    assert result.killed is True
    assert result.exit_code is None
    assert result.duration_s < 10


async def test_two_calls_on_one_executor_use_their_own_limits(run_folder, scripts):
    script = write_script(scripts, "sleep.py", "import time\ntime.sleep(1.5)\n")
    quick = await run_script(
        script=script, cwd=run_folder, args=(), limits=limits(timeout_s=0.3)
    )
    assert quick.timed_out
    slow = await run_script(script=script, cwd=run_folder, args=(), limits=limits(timeout_s=5))
    assert not slow.timed_out and slow.exit_code == 0


@posix_only
async def test_a_child_the_script_spawned_does_not_outlive_the_timeout(run_folder, scripts):
    """A timeout that kills only the direct child leaves a grandchild writing
    into the run folder after the tool result said the script stopped.

    The grandchild writes late on purpose: the assertion is about what is still
    alive after the call returned, which a pid check cannot answer — an orphan
    reparented to pytest becomes an unreaped zombie and still answers signal 0.
    """
    script = write_script(
        scripts,
        "spawner.py",
        """
        import subprocess
        import sys
        import time

        subprocess.Popen([
            sys.executable,
            "-c",
            "import time; from pathlib import Path; time.sleep(2); "
            "Path('grandchild.txt').write_text('survivor')",
        ])
        time.sleep(30)
        """,
    )
    result = await run_script(
        script=script, cwd=run_folder, args=(), limits=limits(timeout_s=0.5)
    )
    assert result.timed_out is True
    await asyncio.sleep(3)
    assert not (run_folder / "grandchild.txt").exists()


@posix_only
async def test_an_orphan_that_holds_the_output_is_killed_and_reported_honestly(run_folder, scripts):
    """Security I-2. The script exits at once; a helper it started inherits
    stdout and keeps the pipe open. The helper must die with the group, the
    call must not burn the whole timeout, and the result must say what
    happened: the script's own exit code, not "killed after the time limit"."""
    script = write_script(
        scripts,
        "orphan.py",
        """
        import subprocess
        import sys

        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        print(child.pid, flush=True)
        sys.exit(0)
        """,
    )
    result = await run_script(
        script=script, cwd=run_folder, args=(), limits=limits(timeout_s=2.0)
    )
    # The timeout itself is spent (the pipe stays open until the kill), and
    # nothing more: no drain grace, no kill grace waited on a leader that
    # is already gone.
    assert result.duration_s < 3.0
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.killed is True
    assert "a process this script started was still running and was killed" in result.stderr
    orphan_pid = int(result.stdout.split()[0])
    stat = Path(f"/proc/{orphan_pid}/stat")
    # Gone, or a zombie waiting for PID 1 to reap it — never running.
    assert not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] == "Z"


async def test_cancelling_the_call_kills_the_script_before_it_propagates(run_folder, scripts):
    """This is what makes the run-cancel API honest: "cancelled" must not mean
    "a script is still writing files"."""
    script = write_script(
        scripts,
        "late.py",
        """
        import time
        from pathlib import Path

        time.sleep(2)
        Path("wrote-after-cancel.txt").write_text("still alive", encoding="utf-8")
        """,
    )
    task = asyncio.create_task(
        run_script(script=script, cwd=run_folder, args=(), limits=limits())
    )
    await asyncio.sleep(0.5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(3)
    assert not (run_folder / "wrote-after-cancel.txt").exists()


async def test_a_chatty_script_is_truncated_and_does_not_deadlock(run_folder, scripts):
    """A pipe buffer is about 64 KiB. An implementation that waits for exit
    before reading deadlocks on this script forever; the outer wait_for is that
    deadlock's tripwire, and the script prints far past both the cap and the
    buffer so the test cannot pass by accident."""
    script = write_script(
        scripts,
        "chatty.py",
        """
        for i in range(20000):
            print(f"line {i} " + "x" * 40)
        """,
    )
    result = await asyncio.wait_for(
        run_script(
            script=script,
            cwd=run_folder,
            args=(),
            limits=limits(output_cap_bytes=4096, timeout_s=30),
        ),
        timeout=45,
    )
    assert result.exit_code == 0
    assert result.stdout_truncated is True
    assert result.stderr_truncated is False
    assert "truncated" in result.stdout
    assert len(result.stdout.encode("utf-8")) < 4096 + 200


async def test_stderr_is_capped_on_its_own(run_folder, scripts):
    script = write_script(
        scripts,
        "noisy.py",
        """
        import sys

        for i in range(20000):
            print(f"warn {i} " + "y" * 40, file=sys.stderr)
        print("done")
        """,
    )
    result = await run_script(
        script=script,
        cwd=run_folder,
        args=(),
        limits=limits(output_cap_bytes=4096, timeout_s=30),
    )
    assert result.exit_code == 0
    assert result.stderr_truncated is True
    assert result.stdout_truncated is False
    assert result.stdout.strip() == "done"


async def test_the_child_environment_carries_no_wocai_variables(run_folder, scripts, monkeypatch):
    """The child gets an allowlist, so nothing the backend happens to hold —
    roots, a key someone exported — is inherited. The proxy variables are the
    one passed-through exception, tested on their own below."""
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", "/data/projects")
    monkeypatch.setenv("WOCAI_ASSISTANT_KEY", "sk-must-not-leak")
    script = write_script(
        scripts,
        "env.py",
        """
        import os
        for name in sorted(os.environ):
            print(name)
        """,
    )
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    names = result.stdout.split()
    assert [n for n in names if n.upper().startswith("WOCAI_")] == []
    assert "sk-must-not-leak" not in result.stdout
    assert "PATH" in names
    assert "PYTHONUNBUFFERED" in names


async def test_the_result_says_whether_the_memory_cap_was_actually_applied(run_folder, scripts):
    """`memory_capped` is a claim about this platform, not a setting echoed
    back. RLIMIT does not exist off posix, and the report must not pretend."""
    script = write_script(scripts, "quiet.py", "print('ok')")
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    assert result.memory_capped is (os.name == "posix")


@posix_only
async def test_a_runaway_allocation_dies_under_the_memory_cap(run_folder, scripts):
    script = write_script(
        scripts,
        "greedy.py",
        """
        blocks = []
        while True:
            blocks.append(bytearray(64 * 1024 * 1024))
        """,
    )
    result = await run_script(
        script=script,
        cwd=run_folder,
        args=(),
        limits=limits(memory_cap_mb=256, timeout_s=30),
    )
    assert result.timed_out is False
    assert result.exit_code != 0
    assert "MemoryError" in result.stderr


@posix_only
async def test_the_curated_libraries_import_under_the_default_cap(run_folder, scripts):
    """The cap's canary, and the reason the child's environment pins the thread
    variables.

    RLIMIT_AS charges reserved address space, not memory in use, so a library
    that reserves a per-thread arena it never touches can be killed by a limit
    it never came near. If this test fails the cap is wrong, not the libraries:
    raise the default or turn the cap off. Shipping a rail that breaks the
    software the product installs for scripts to use is worse than shipping no
    rail.
    """
    pytest.importorskip("pandas")
    pytest.importorskip("openpyxl")
    script = write_script(
        scripts,
        "libs.py",
        """
        import openpyxl
        import pandas

        print(int(pandas.DataFrame({"a": [1, 2]}).sum()["a"]))
        print(openpyxl.Workbook().active.title)
        """,
    )
    result = await run_script(
        script=script,
        cwd=run_folder,
        args=(),
        limits=limits(memory_cap_mb=1024, timeout_s=120),
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.split() == ["3", "Sheet"]


async def test_the_child_gets_the_proxy_variables_and_nothing_else_new(run_folder, scripts, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://wocai-egress:3128")
    monkeypatch.setenv("https_proxy", "http://wocai-egress:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://wocai-egress:3128")
    monkeypatch.setenv("http_proxy", "http://wocai-egress:3128")
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", "/data/config")
    script = scripts / "env.py"
    script.write_text("import json, os; print(json.dumps(dict(os.environ)))", encoding="utf-8")
    result = await run_script(script=script, cwd=run_folder, args=(), limits=limits())
    env = json.loads(result.stdout)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        assert env[name] == "http://wocai-egress:3128"
    assert "WOCAI_CONFIG_ROOT" not in env
    assert env["PYTHONNOUSERSITE"] == "1"


def test_check_paths_accepts_a_script_and_a_folder_under_the_root(tmp_path):
    (tmp_path / "p" / "a b ü").mkdir(parents=True)
    script = tmp_path / "p" / "a b ü" / "s.py"
    script.write_text("print(1)", encoding="utf-8")
    assert check_paths(script=str(script), cwd=str(tmp_path / "p"), projects_root=tmp_path) == (
        script.resolve(), (tmp_path / "p").resolve())


def test_check_paths_lets_a_missing_script_through_so_python_reports_it(tmp_path):
    (tmp_path / "p").mkdir()
    missing = tmp_path / "p" / "nope.py"
    got, _ = check_paths(script=str(missing), cwd=str(tmp_path / "p"), projects_root=tmp_path)
    assert got == missing.resolve()


@pytest.mark.parametrize(
    "make, code",
    [
        (lambda root, out: ("relative.py", str(root / "p")), "path_not_absolute"),
        (lambda root, out: (str(out / "s.py"), str(root / "p")), "path_outside_projects"),
        (lambda root, out: (str(root / "p" / "link.py"), str(root / "p")), "path_outside_projects"),
        (lambda root, out: (str(root / "p" / "proc.py"), str(root / "p")), "path_outside_projects"),
        (lambda root, out: (str(root / "p" / "fifo.py"), str(root / "p")), "script_not_a_file"),
        (lambda root, out: (str(root / "p" / "s.py"), str(root / "p" / "missing")), "cwd_not_a_folder"),
        (lambda root, out: (str(root / "p" / "s.py"), str(out)), "path_outside_projects"),
    ],
)
def test_check_paths_refuses(tmp_path, make, code):
    root, out = tmp_path / "root", tmp_path / "outside"
    (root / "p").mkdir(parents=True)
    out.mkdir()
    (out / "s.py").write_text("print(1)", encoding="utf-8")
    (root / "p" / "s.py").write_text("print(1)", encoding="utf-8")
    (root / "p" / "link.py").symlink_to(out / "s.py")
    (root / "p" / "proc.py").symlink_to("/proc/self/environ")
    os.mkfifo(root / "p" / "fifo.py")
    script, cwd = make(root, out)
    with pytest.raises(RequestRefused) as exc:
        check_paths(script=script, cwd=cwd, projects_root=root)
    assert exc.value.code == code
