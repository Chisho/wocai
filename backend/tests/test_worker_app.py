"""The worker service over its real socket (Phase 8B)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.worker_harness import post, ready_venv, start_worker
from wocai.worker.app import LINE_CUT_NOTE, line_frame
from wocai.worker.runner import venv_dir
from wocai.worker.schema import SYNC_LINE_FRAME_CAP, RunRequest, ScriptLimits, ScriptResult

LIMITS = ScriptLimits(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=8192)


def run_body(script: Path, cwd: Path, *args: str, limits: ScriptLimits = LIMITS, project_root: Path | None = None) -> bytes:
    """A /run body. The project is the run folder's parent unless named."""
    project = cwd.parent if project_root is None else project_root
    return RunRequest(
        project_root=str(project), script=str(script), cwd=str(cwd), args=list(args), limits=limits
    ).model_dump_json().encode()


@pytest.fixture
def folder(script_worker, tmp_path: Path) -> Path:
    """A run folder "r 1" in the project "proj ü", with a built environment."""
    run = tmp_path / "proj ü" / "r 1"
    run.mkdir(parents=True)
    ready_venv(script_worker, run.parent)
    return run


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_file(path: Path, timeout: float = 10) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and path.read_text().strip():
            return path.read_text().strip()
        time.sleep(0.05)
    raise AssertionError(f"{path} was not written")


def test_health(script_worker):
    assert post(script_worker, "/health", None) == (200, b'{"ok":true}')


def test_a_script_runs_in_a_folder_with_a_space_and_non_ascii_letters(script_worker, folder):
    script = folder.parent / "s ü.py"
    script.write_text("import os, sys; print(os.getcwd(), sys.argv[1])", encoding="utf-8")
    status, body = post(script_worker, "/run", run_body(script, folder, "x y"))
    assert status == 200
    result = ScriptResult.model_validate_json(body)
    assert result.exit_code == 0 and result.stdout.strip() == f"{folder} x y"


def test_a_missing_script_is_a_result_not_a_refusal(script_worker, folder):
    status, body = post(script_worker, "/run", run_body(folder / "nope.py", folder))
    assert status == 200
    result = ScriptResult.model_validate_json(body)
    assert result.exit_code == 2 and "can't open file" in result.stderr


def test_invalid_utf8_and_too_much_output_stay_valid_json_within_the_cap(script_worker, folder):
    script = folder / "noise.py"
    script.write_text("import sys; sys.stdout.buffer.write(b'\\xff\\xfe' * 50000)", encoding="utf-8")
    status, body = post(script_worker, "/run", run_body(script, folder))
    assert status == 200
    result = ScriptResult.model_validate_json(body)
    assert result.stdout_truncated and "output truncated" in result.stdout
    assert len(body) < 16 * LIMITS.output_cap_bytes


@pytest.mark.parametrize(
    "body, code",
    [
        (b"not json", "bad_request"),
        (json.dumps({"project_root": "/x", "script": "/x", "cwd": "/x", "args": [], "limits": LIMITS.model_dump(), "python": "/bin/sh"}).encode(), "bad_request"),
        (json.dumps({"script": "/x", "cwd": "/x", "args": [], "limits": LIMITS.model_dump()}).encode(), "bad_request"),
    ],
)
def test_a_bad_body_is_refused(script_worker, body, code):
    status, answer = post(script_worker, "/run", body)
    assert (status, json.loads(answer)) == (400, {"error": code})


def test_a_path_outside_the_root_is_refused(script_worker, folder):
    status, answer = post(script_worker, "/run", run_body(Path("/etc/hostname"), folder))
    assert (status, json.loads(answer)) == (400, {"error": "path_outside_projects"})


def test_a_script_outside_its_project_is_refused(script_worker, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    (a / "run").mkdir(parents=True)
    b.mkdir()
    script = b / "x.py"
    script.write_text("print(1)", encoding="utf-8")
    body = run_body(script, a / "run", project_root=a)
    status, answer = post(script_worker, "/run", body)
    assert (status, json.loads(answer)) == (400, {"error": "script_outside_project"})


def test_a_cwd_outside_its_project_is_refused(script_worker, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    (b / "run").mkdir(parents=True)
    a.mkdir()
    script = a / "x.py"
    script.write_text("print(1)", encoding="utf-8")
    status, answer = post(script_worker, "/run", run_body(script, b / "run", project_root=a))
    assert (status, json.loads(answer)) == (400, {"error": "script_outside_project"})


def test_run_needs_a_built_environment(script_worker, tmp_path):
    project = tmp_path / "p"
    (project / "run").mkdir(parents=True)
    script = project / "x.py"
    script.write_text("print(1)", encoding="utf-8")
    status, answer = post(script_worker, "/run", run_body(script, project / "run", project_root=project))
    assert (status, json.loads(answer)) == (400, {"error": "env_not_built"})


def test_a_script_runs_with_its_project_venv_interpreter(script_worker, folder):
    script = folder / "which.py"
    script.write_text("import sys; print(sys.prefix)", encoding="utf-8")
    status, body = post(script_worker, "/run", run_body(script, folder))
    assert status == 200
    prefix = ScriptResult.model_validate_json(body).stdout.strip()
    key = folder.parent.relative_to(script_worker.parent).as_posix()
    assert prefix == str(venv_dir(script_worker.parent / "envs", key))


def test_an_unknown_route_is_404(script_worker):
    assert post(script_worker, "/nope", None)[0] == 404


def test_a_client_disconnect_kills_the_script_group(script_worker, folder):
    pidfile = folder / "pid"
    script = folder / "sleep.py"
    script.write_text(
        "import os, subprocess, sys, time\n"
        f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"open({str(pidfile)!r}, 'w').write(f'{{os.getpid()}} {{child.pid}}')\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    code = (
        "import socket, sys, time\n"
        "s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1])\n"
        "body = open(sys.argv[2], 'rb').read()\n"
        "s.sendall(b'POST /run HTTP/1.1\\r\\nHost: w\\r\\nContent-Length: ' + str(len(body)).encode() + b'\\r\\n\\r\\n' + body)\n"
        "time.sleep(60)\n"
    )
    request = folder / "request.json"
    request.write_bytes(run_body(script, folder))
    client = subprocess.Popen([sys.executable, "-c", code, str(script_worker), str(request)])
    pids = [int(p) for p in wait_file(pidfile).split()]
    client.kill()
    client.wait()
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and any(alive(p) for p in pids):
        time.sleep(0.1)
    assert not any(alive(p) for p in pids)


def test_a_client_disconnect_kills_a_script_that_ignores_sigterm_at_once(script_worker, folder):
    """Phase 8B final review: a user cancel needs no clean-up, so the worker
    sends SIGKILL at once. With a SIGTERM grace, a script that ignores the
    soft signal could write for seconds after the run is recorded as
    cancelled — and after the run reconciled its workspace."""
    pidfile = folder / "pid"
    script = folder / "stubborn.py"
    script.write_text(
        "import os, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    (folder / "req.json").write_bytes(run_body(script, folder))
    client = subprocess.Popen(
        [sys.executable, "-c", "import sys; from tests.worker_harness import post; post(__import__('pathlib').Path(sys.argv[1]), '/run', open(sys.argv[2], 'rb').read())", str(script_worker), str(folder / "req.json")],
    )
    pid = int(wait_file(pidfile))
    client.kill()
    client.wait()
    gone_at = time.monotonic() + 1.0
    while time.monotonic() < gone_at and alive(pid):
        time.sleep(0.05)
    assert not alive(pid), "the script outlived the disconnect by more than 1 s"


def test_a_worker_shutdown_kills_a_running_script(tmp_path):
    root = tmp_path / "root"
    folder = root / "proj" / "run"
    folder.mkdir(parents=True)
    sock = tmp_path / "w.sock"
    proc = start_worker(sock, root, envs_root=tmp_path / "envs", wheels=Path(os.environ["WOCAI_WHEELS"]))
    ready_venv(sock, folder.parent)
    pidfile = folder / "pid"
    script = folder / "sleep.py"
    # The script ignores the soft signal, so the worker's kill path must
    # reach its hard signal — the only way this script ever stops.
    script.write_text(
        "import os, signal, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    (folder / "req.json").write_bytes(run_body(script, folder))
    client = subprocess.Popen(
        [sys.executable, "-c", "import sys; from tests.worker_harness import post; post(__import__('pathlib').Path(sys.argv[1]), '/run', open(sys.argv[2], 'rb').read())", str(sock), str(folder / "req.json")],
    )
    pid = int(wait_file(pidfile))
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=15)
    client.kill()
    # Poll against a deadline, not one immediate check: an unreaped zombie
    # still answers signal 0, so a single read at the wrong instant proves
    # nothing either way.
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and alive(pid):
        time.sleep(0.1)
    assert not alive(pid)


def test_the_worker_loads_nothing_that_can_read_the_config():
    code = (
        "import sys, wocai.worker.app, wocai.worker.__main__, wocai.worker.health\n"
        "bad = sorted(m for m in sys.modules if m.startswith(('wocai.store', 'wocai.models', 'wocai.settings', 'wocai.runtime', 'wocai.api', 'wocai.assistant')))\n"
        "print(bad)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_the_health_probe_exits_0_on_a_healthy_worker_and_1_without_one(script_worker, tmp_path):
    ok = subprocess.run([sys.executable, "-m", "wocai.worker.health"], env={**os.environ, "WOCAI_WORKER_SOCKET": str(script_worker)})
    down = subprocess.run([sys.executable, "-m", "wocai.worker.health"], env={**os.environ, "WOCAI_WORKER_SOCKET": str(tmp_path / "none.sock")})
    assert (ok.returncode, down.returncode) == (0, 1)


def test_the_socket_is_mode_0600(script_worker):
    assert (script_worker.stat().st_mode & 0o777) == 0o600


# -- final review ---------------------------------------------------------


@pytest.mark.parametrize("char", ["x", "\u00fc", "\U0001f600", "\u0000"])
def test_a_log_line_frame_is_cut_to_the_cap_with_a_note(char):
    """JSON sends "x" as 1 character, a letter that is not ASCII as 6, an
    emoji as 12 and a control character as 6: the cut counts what is sent."""
    frame = line_frame(char * 50_000)
    assert len(frame) <= SYNC_LINE_FRAME_CAP
    text = json.loads(frame)["line"]
    assert text.endswith(LINE_CUT_NOTE) and set(text.removesuffix(LINE_CUT_NOTE)) == {char}
    # As long as the cap allows: one more character does not fit.
    kept = len(text) - len(LINE_CUT_NOTE)
    assert len(line_frame(char * (kept + 1) + "tail")) <= SYNC_LINE_FRAME_CAP
    longer = json.dumps({"line": char * (kept + 1) + LINE_CUT_NOTE}, separators=(",", ":"))
    assert len(longer) > SYNC_LINE_FRAME_CAP


def test_a_log_line_that_fits_is_sent_as_it_is():
    fits = "y" * (SYNC_LINE_FRAME_CAP - len('{"line":""}'))
    assert json.loads(line_frame(fits))["line"] == fits
    assert json.loads(line_frame(fits + "y"))["line"].endswith(LINE_CUT_NOTE)
