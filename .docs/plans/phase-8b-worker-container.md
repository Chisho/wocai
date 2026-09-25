# Phase 8B — Worker Container and Egress Proxy: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Agent scripts run in a second container that has no API keys and whose only network exit is a proxy that refuses the host, the app and private addresses; tool results never carry a configured key.

**Architecture:** The script executor moves out of the app into `wocai.worker`, a minimal ASGI service on a Unix socket in the container `wocai-worker`. The app keeps the tool loop and talks to the worker through `WorkerClient`, which has the old executor's `run()` interface plus its own deadline. A squid container `wocai-egress` is the worker's only route out. `run_loop` redacts every tool result with the configured keys.

**Tech Stack:** Python 3.12, uvicorn 0.53 (Unix socket), httpx 0.28 (`AsyncHTTPTransport(uds=…)`), pydantic; squid 6.13 (`ubuntu/squid` pinned by digest); Docker Compose; pytest; React/TypeScript (generated types only).

**Spec:** [`.docs/plans/phase-8b-worker-container-design.md`](phase-8b-worker-container-design.md) (revised 2026-09-26, approved)

## Global Constraints

- Language of every doc and comment you write: ASD-STE100.
- No backward compatibility, no alias, no dead code: `ScriptExecutor` and `backend/wocai/runtime/executor.py` are deleted, every user moves to the new names.
- The worker imports only `wocai.worker.*`, the standard library, pydantic and uvicorn. The app imports only `wocai.worker.schema` from the worker.
- Squid image: `ubuntu/squid@sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029`, run as `user: "13:13"` (the image's `proxy` user), entrypoint `squid`, args `-f /etc/squid/wocai.conf -NYC`. Probed 2026-09-26: starts under `cap_drop: ALL` + `no-new-privileges`; PyPI and example.com pass; `host.docker.internal:8700` and `192.168.1.1` get 403.
- Container names: `wocai` (app), `wocai-worker`, `wocai-egress`; development `wocai-dev`, `wocai-dev-worker`, `wocai-dev-egress`.
- `WOCAI_CONTAINER_NAME` (the "Open in VS Code" target) = the **worker's** name.
- Socket: `/run/wocai/worker.sock`, mode 0600, env `WOCAI_WORKER_SOCKET`.
- Proxy: `http://wocai-egress:3128` (dev: `http://wocai-dev-egress:3128`) in `HTTP_PROXY`, `HTTPS_PROXY`, `http_proxy`, `https_proxy`.
- `ended_by` gains `"infrastructure"`.
- Tests: backend `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`; frontend `cd frontend && npm test`. No test uses the network or spends a token.
- A commit after each task.

## Review Focus

1. **A script path that does not exist** — the agent gets a tool result (Python's own "can't open file" error, exit code 2), not a run that ends with "infrastructure". Pinned in Task 2.
2. **A script or run folder whose name has a space or non-ASCII letters** — it runs. Pinned in Task 2.
3. **The worker restarts while a run waits on it** — the run ends with `ended_by = "infrastructure"` and a reason that names the socket; the next run works. Pinned in Task 3 (worker down; the next run after the worker is back).
4. **A script prints invalid UTF-8 and more than the cap** — the answer is still valid JSON within the size cap, and the agent sees the truncation note. Pinned in Task 2.
5. **A key appears in stderr, or twice, or in a tool call's arguments** — every copy becomes `[redacted]` in the message and in `run.log`. Pinned in Task 4.

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/wocai/worker/__init__.py` | create (empty) | package |
| `backend/wocai/worker/schema.py` | create | `ScriptLimits`, `RunRequest`, `ScriptResult` |
| `backend/wocai/worker/runner.py` | create (moved from `runtime/executor.py`) | spawn, capture, kill; path check |
| `backend/wocai/worker/app.py` | create | ASGI app: `/health`, `/run`, disconnect cancel |
| `backend/wocai/worker/__main__.py` | create | bind the socket, serve |
| `backend/wocai/worker/health.py` | create | healthcheck probe |
| `backend/wocai/runtime/executor.py` | delete | — |
| `backend/wocai/runtime/worker_client.py` | create | `WorkerClient`, `WorkerUnavailable`, `WorkerRefused` |
| `backend/wocai/store/runstate.py` | modify | `ScriptLimits` from the schema; `EndedBy` + `infrastructure` |
| `backend/wocai/runtime/tools.py`, `runs.py`, `context.py`, `loop.py`, `main.py`, `settings.py`, `assistant/service.py`, `store/config.py` | modify | new client, error arm, redaction |
| `backend/tests/conftest.py`, `backend/tests/worker_harness.py` | modify / create | a real worker for the session |
| `backend/tests/test_script_executor.py` → `test_worker_runner.py`; new `test_worker_app.py`, `test_worker_client.py`, `test_redaction.py` | move / create | tests |
| every test that builds `ScriptExecutor()` | modify | `worker_client()` |
| `backend/tests/e2e_backend.py` | modify | start a worker |
| `docker/egress/squid.conf` | create | the proxy rules |
| `Dockerfile`, `docker-compose.yml`, `docker-compose.dev.yml` | modify | three services |
| `Wocai/SPEC.md`, `Wocai/USER-GUIDE.md`, `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md` | modify | docs |
| `.docs/plans/phase-8b-exit-test.md` | create | exit record |

---

### Task 1: Worker schema and runner (the moved executor)

**Files:**
- Create: `backend/wocai/worker/__init__.py`, `backend/wocai/worker/schema.py`
- Move: `backend/wocai/runtime/executor.py` → `backend/wocai/worker/runner.py` (`git mv`)
- Move: `backend/tests/test_script_executor.py` → `backend/tests/test_worker_runner.py` (`git mv`)
- Modify: `backend/wocai/store/runstate.py:45-50`

**Interfaces:**
- Produces:
  ```python
  # wocai/worker/schema.py
  class ScriptLimits(BaseModel): timeout_s: float; memory_cap_mb: int; output_cap_bytes: int
  class RunRequest(BaseModel): script: str; cwd: str; args: list[str]; limits: ScriptLimits   # extra="forbid"
  class ScriptResult(BaseModel): exit_code: int | None; stdout: str; stderr: str; duration_s: float;
      timed_out: bool; killed: bool; stdout_truncated: bool; stderr_truncated: bool; memory_capped: bool  # extra="forbid"
  # wocai/worker/runner.py
  class RequestRefused(Exception): code: str
  def check_paths(*, script: str, cwd: str, projects_root: Path) -> tuple[Path, Path]
  async def run_script(*, script: Path, cwd: Path, args: Sequence[str], limits: ScriptLimits) -> ScriptResult
  ```

- [ ] **Step 1: Create the schema**

`backend/wocai/worker/__init__.py`: empty file.

`backend/wocai/worker/schema.py`:

```python
"""The app ↔ worker contract (Phase 8B). Pydantic only: the app imports this
module and nothing else from the worker, and the worker imports nothing that
can read /data/config."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, resolved at every stage's start (BUG-006)."""

    timeout_s: float
    memory_cap_mb: int
    output_cap_bytes: int


class RunRequest(BaseModel):
    """One script to run. Paths are absolute, as the app resolved them; the
    worker checks them again against its own projects root."""

    model_config = ConfigDict(extra="forbid")

    script: str
    cwd: str
    args: list[str]
    limits: ScriptLimits


class ScriptResult(BaseModel):
    """What the loop is told. Every field is an observation, never a setting.
    Strict (`extra="forbid"`): the app parses an answer that crossed a
    process boundary."""

    model_config = ConfigDict(extra="forbid")

    exit_code: int | None
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool
    killed: bool
    stdout_truncated: bool
    stderr_truncated: bool
    memory_capped: bool
```

In `backend/wocai/store/runstate.py`, delete `class ScriptLimits` (lines 45–50) and add `from wocai.worker.schema import ScriptLimits` to the imports (it is still the type of `script_limits`).

- [ ] **Step 2: Move the executor and its tests**

```bash
git mv backend/wocai/runtime/executor.py backend/wocai/worker/runner.py
git mv backend/tests/test_script_executor.py backend/tests/test_worker_runner.py
```

- [ ] **Step 3: Write the failing runner tests**

In `backend/tests/test_worker_runner.py`:
- replace `from wocai.runtime.executor import ScriptExecutor, ScriptResult` with `from wocai.worker.runner import RequestRefused, check_paths, run_script` and `from wocai.worker.schema import ScriptResult`;
- replace `from wocai.store.runstate import ScriptLimits` with `from wocai.worker.schema import ScriptLimits`;
- delete the `executor()` fixture function; replace every `executor().run(` and `ex.run(` with `run_script(`, and pass `args=` where the call has none as `args=()`; delete the line `ex = ScriptExecutor()` in `test_two_calls_on_one_executor_use_their_own_limits`.

Append:

```python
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
```

Add `import json` and `import os` at the top of the test file if they are not there.

- [ ] **Step 4: Run them to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_runner.py -q`
Expected: ImportError / FAIL — `run_script`, `check_paths`, `RequestRefused` do not exist.

- [ ] **Step 5: Change the runner**

In `backend/wocai/worker/runner.py`:
- Replace the module docstring with:

```python
"""Run one Python script in the worker container (Phase 8B, SPEC §11).

The rails: cwd locked to the run folder, per-script timeout, memory cap,
output-size cap, an allowlisted environment. It is not a sandbox: a script
runs as the worker's non-root user with the worker's filesystem view. That
view has no /data/config — the API keys are in the app container only — and
the worker's network has one exit, the egress proxy.

This module and the socket setup in `__main__` are the script executor's
sanctioned disk use (.claude/rules/rules.md): it spawns a child whose cwd is
a run folder the store created, and every byte that lands there is written
by the user's own script.
"""
```

- Replace `from wocai.store.runstate import ScriptLimits` with `from wocai.worker.schema import ScriptLimits, ScriptResult`; delete the local `class ScriptResult`.
- Delete the `if os.name == "posix":` guard around `import resource` (import it plainly), and add `import stat` to the imports.
- Replace `class ScriptExecutor` with module functions: `run_script(*, script, cwd, args, limits)` holds the body of the old `run()` with `self.python` → `sys.executable`, `self._child_env()` → `_child_env()`, `self._spawn_options(...)` → `{"start_new_session": True, "preexec_fn": _memory_cap_hook(limits.memory_cap_mb)}` inline, `self._kill_group(proc)` → `_kill_group(proc)`; `memory_capped=limits.memory_cap_mb > 0`. `_child_env`, `_kill_group`, `_signal_group`, `_settled` become module functions; `_signal_group` keeps only the `os.killpg` branch (delete the `else: proc.kill()`); `_child_env` deletes the `if os.name == "nt":` block and adds, after the thread variables:

```python
            # A file a script writes under $HOME must never become an import
            # path for the next script (security review, Phase 8B).
            "PYTHONNOUSERSITE": "1",
        }
        # The worker's one network exit (Phase 8B). Passed through by name, so
        # nothing else from the worker's environment reaches a script.
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            value = parent.get(name)
            if value:
                env[name] = value
        return env
```

- Update the `_child_env` docstring: remove the sentence that says proxy variables are dropped; say they are the one passed-through exception.
- Add, after `_memory_cap_hook`:

```python
class RequestRefused(Exception):
    """A request the worker will not run. The app's own confinement should
    have refused it first, so this means a defect there (Phase 8B)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_paths(*, script: str, cwd: str, projects_root: Path) -> tuple[Path, Path]:
    """The worker's second line of path confinement (the app's scope gate is
    the first). Both paths must be absolute and resolve under the projects
    root. The run folder must exist. A script that does not exist is let
    through, so Python reports it to the agent as a tool result; one that
    exists must be a regular file (not a FIFO, not a link to /proc)."""
    root = projects_root.resolve(strict=True)
    if not Path(script).is_absolute() or not Path(cwd).is_absolute():
        raise RequestRefused("path_not_absolute")
    resolved_script = Path(script).resolve()
    resolved_cwd = Path(cwd).resolve()
    for path in (resolved_script, resolved_cwd):
        if os.path.commonpath([root, path]) != str(root):
            raise RequestRefused("path_outside_projects")
    if not resolved_cwd.is_dir():
        raise RequestRefused("cwd_not_a_folder")
    if resolved_script.exists() and not stat.S_ISREG(resolved_script.stat().st_mode):
        raise RequestRefused("script_not_a_file")
    return resolved_script, resolved_cwd
```

- [ ] **Step 6: Run the tests to make sure they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_runner.py -q`
Expected: all PASS. (The rest of the suite does not import yet — Task 3 fixes the users of `ScriptExecutor`.)

- [ ] **Step 7: Commit**

```bash
git add -A backend/wocai/worker backend/wocai/runtime/executor.py backend/wocai/store/runstate.py backend/tests/test_worker_runner.py backend/tests/test_script_executor.py
git commit -m "8B: move the script executor into wocai.worker (runner, schema, path check)"
```

---

### Task 2: Worker service on a Unix socket

**Files:**
- Create: `backend/wocai/worker/app.py`, `backend/wocai/worker/__main__.py`, `backend/wocai/worker/health.py`
- Create: `backend/tests/worker_harness.py`, `backend/tests/test_worker_app.py`
- Modify: `backend/tests/conftest.py`

**Interfaces:**
- Consumes: `RunRequest`, `ScriptResult`, `check_paths`, `run_script`, `RequestRefused` (Task 1).
- Produces: `create_app(*, projects_root: Path) -> ASGI app`; `python -m wocai.worker` (env `WOCAI_WORKER_SOCKET`, `WOCAI_PROJECTS_ROOT`); `python -m wocai.worker.health` (exit 0 when healthy); the session fixture `script_worker` (sets `os.environ["WOCAI_WORKER_SOCKET"]`); `tests.worker_harness.start_worker(socket: Path, projects_root: Path) -> subprocess.Popen`, `tests.worker_harness.post(socket: Path, path: str, body: bytes) -> tuple[int, bytes]`.
- HTTP contract: `GET /health` → 200 `{"ok": true}`; `POST /run` body `RunRequest` → 200 `ScriptResult`, 400 `{"error": "<code>"}` (`bad_request`, `path_not_absolute`, `path_outside_projects`, `cwd_not_a_folder`, `script_not_a_file`, `body_too_large`), 404 `{"error": "not_found"}`.

- [ ] **Step 1: The test harness**

Create `backend/tests/worker_harness.py`:

```python
"""A real script worker for the tests (Phase 8B): `python -m wocai.worker`
as a subprocess on a temporary socket — the same process boundary as
production, with no in-process shortcut."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path


def start_worker(sock: Path, projects_root: Path) -> subprocess.Popen:
    env = {**os.environ, "WOCAI_WORKER_SOCKET": str(sock), "WOCAI_PROJECTS_ROOT": str(projects_root)}
    proc = subprocess.Popen([sys.executable, "-m", "wocai.worker"], env=env)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the worker exited with {proc.returncode}")
        if sock.exists() and post(sock, "/health", None)[0] == 200:
            return proc
        time.sleep(0.05)
    proc.kill()
    raise RuntimeError("the worker did not become healthy in 15 s")


def post(sock: Path, path: str, body: bytes | None) -> tuple[int, bytes]:
    """One HTTP/1.1 request over the socket, stdlib only. GET when body is None."""
    method = "GET" if body is None else "POST"
    payload = body or b""
    head = (
        f"{method} {path} HTTP/1.1\r\nHost: worker\r\nContent-Length: {len(payload)}\r\n"
        "Content-Type: application/json\r\nConnection: close\r\n\r\n"
    ).encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(30)
            s.connect(str(sock))
            s.sendall(head + payload)
            data = b""
            while chunk := s.recv(65536):
                data += chunk
    except OSError:
        return 0, b""
    status = int(data.split(b" ", 2)[1])
    return status, data.split(b"\r\n\r\n", 1)[1]
```

Append to `backend/tests/conftest.py`:

```python
import pytest

from tests.worker_harness import start_worker


@pytest.fixture(scope="session", autouse=True)
def script_worker(tmp_path_factory):
    """One real worker for the session (Phase 8B). Its projects root is the
    session's base temp folder, so every test's tmp_path is inside it. The
    app side finds it through WOCAI_WORKER_SOCKET, as in production."""
    root = tmp_path_factory.getbasetemp()
    sock = root / "worker.sock"
    proc = start_worker(sock, root)
    os.environ["WOCAI_WORKER_SOCKET"] = str(sock)
    yield sock
    proc.terminate()
    proc.wait(timeout=10)
```

- [ ] **Step 2: Write the failing service tests**

Create `backend/tests/test_worker_app.py`:

```python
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

from tests.worker_harness import post, start_worker
from wocai.worker.schema import RunRequest, ScriptLimits, ScriptResult

LIMITS = ScriptLimits(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=8192)


def run_body(script: Path, cwd: Path, *args: str, limits: ScriptLimits = LIMITS) -> bytes:
    return RunRequest(script=str(script), cwd=str(cwd), args=list(args), limits=limits).model_dump_json().encode()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    run = tmp_path / "proj ü" / "runs" / "r 1"
    run.mkdir(parents=True)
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
    script = folder.parent.parent / "s ü.py"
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
        (json.dumps({"script": "/x", "cwd": "/x", "args": [], "limits": LIMITS.model_dump(), "python": "/bin/sh"}).encode(), "bad_request"),
    ],
)
def test_a_bad_body_is_refused(script_worker, body, code):
    status, answer = post(script_worker, "/run", body)
    assert (status, json.loads(answer)) == (400, {"error": code})


def test_a_path_outside_the_root_is_refused(script_worker, folder):
    status, answer = post(script_worker, "/run", run_body(Path("/etc/hostname"), folder))
    assert (status, json.loads(answer)) == (400, {"error": "path_outside_projects"})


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


def test_a_worker_shutdown_kills_a_running_script(tmp_path):
    root = tmp_path / "root"
    folder = root / "run"
    folder.mkdir(parents=True)
    sock = tmp_path / "w.sock"
    proc = start_worker(sock, root)
    pidfile = folder / "pid"
    script = folder / "sleep.py"
    script.write_text(f"import os, time; open({str(pidfile)!r}, 'w').write(str(os.getpid())); time.sleep(60)", encoding="utf-8")
    (folder / "req.json").write_bytes(run_body(script, folder))
    client = subprocess.Popen(
        [sys.executable, "-c", "import sys; from tests.worker_harness import post; post(__import__('pathlib').Path(sys.argv[1]), '/run', open(sys.argv[2], 'rb').read())", str(sock), str(folder / "req.json")],
    )
    pid = int(wait_file(pidfile))
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=15)
    client.kill()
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
```

- [ ] **Step 3: Run them to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_app.py -q`
Expected: ERROR at setup — `No module named wocai.worker.__main__` (the session fixture cannot start a worker).

- [ ] **Step 4: The ASGI app**

Create `backend/wocai/worker/app.py`:

```python
"""The script worker's HTTP service (Phase 8B): a minimal ASGI app on a Unix
socket. Not FastAPI: four routes at most (8C adds three), and the one hard
part — a client that goes away must kill its script — is written out here,
because Starlette does not cancel a handler when the client disconnects."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from wocai.worker.runner import RequestRefused, check_paths, run_script
from wocai.worker.schema import RunRequest

MAX_BODY_BYTES = 1_048_576


def create_app(*, projects_root: Path):
    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            return
        if scope["method"] == "GET" and scope["path"] == "/health":
            await _json(send, 200, {"ok": True})
        elif scope["method"] == "POST" and scope["path"] == "/run":
            await _run(receive, send, projects_root)
        else:
            await _json(send, 404, {"error": "not_found"})

    return app


async def _run(receive, send, projects_root: Path) -> None:
    body = await _read_body(receive)
    if body is None:
        return
    if len(body) > MAX_BODY_BYTES:
        await _json(send, 400, {"error": "body_too_large"})
        return
    try:
        request = RunRequest.model_validate_json(body)
    except ValidationError:
        await _json(send, 400, {"error": "bad_request"})
        return
    try:
        script, cwd = check_paths(script=request.script, cwd=request.cwd, projects_root=projects_root)
    except RequestRefused as exc:
        await _json(send, 400, {"error": exc.code})
        return
    task = asyncio.create_task(run_script(script=script, cwd=cwd, args=request.args, limits=request.limits))
    gone = asyncio.create_task(_disconnected(receive))
    try:
        done, _ = await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        # uvicorn's graceful-shutdown timeout cancels this handler: the
        # script's own kill path must still run before the worker exits.
        await _stop(task, gone)
        raise
    if task in done:
        gone.cancel()
        await _json(send, 200, task.result().model_dump())
        return
    # The app closed the request (a run cancel, an app stop, the app's own
    # deadline): kill the script's process group, then return nothing.
    await _stop(task, gone)


async def _stop(task: asyncio.Task, gone: asyncio.Task) -> None:
    gone.cancel()
    task.cancel()
    await asyncio.wait({task})


async def _read_body(receive) -> bytes | None:
    body = b""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        body += message.get("body", b"")
        if len(body) > MAX_BODY_BYTES or not message.get("more_body"):
            return body


async def _disconnected(receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


async def _json(send, status: int, payload: dict) -> None:
    data = json.dumps(payload, separators=(",", ":")).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]})
    await send({"type": "http.response.body", "body": data})
```

- [ ] **Step 5: The entry point and the health probe**

Create `backend/wocai/worker/__main__.py`:

```python
"""`python -m wocai.worker`: bind the socket (mode 0600) and serve."""

from __future__ import annotations

import os
import socket
from pathlib import Path

import uvicorn

from wocai.worker.app import create_app


def main() -> None:
    sock_path = Path(os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock"))
    projects_root = Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects"))
    sock_path.unlink(missing_ok=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    # umask at bind time, not a chmod after it: no moment exists in which
    # the socket is open to other users.
    previous = os.umask(0o177)
    try:
        sock.bind(str(sock_path))
    finally:
        os.umask(previous)
    config = uvicorn.Config(
        create_app(projects_root=projects_root),
        lifespan="on",
        log_level="info",
        timeout_graceful_shutdown=3,
    )
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
```

Create `backend/wocai/worker/health.py`:

```python
"""`python -m wocai.worker.health`: exit 0 when the worker answers
GET /health over its socket, 1 otherwise. Stdlib only: the image has no
curl, and the image's own HEALTHCHECK probes the app's port."""

from __future__ import annotations

import os
import socket
import sys


def main() -> int:
    path = os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(b"GET /health HTTP/1.1\r\nHost: worker\r\nConnection: close\r\n\r\n")
            answer = s.recv(64)
    except OSError:
        return 1
    return 0 if answer.startswith(b"HTTP/1.1 200") else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 6: Run the tests to make sure they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_app.py tests/test_worker_runner.py -q`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add backend/wocai/worker backend/tests/worker_harness.py backend/tests/conftest.py backend/tests/test_worker_app.py
git commit -m "8B: the worker service on a Unix socket, with cancel on disconnect"
```

---

### Task 3: WorkerClient in the app, and `ended_by = "infrastructure"`

**Files:**
- Create: `backend/wocai/runtime/worker_client.py`, `backend/tests/test_worker_client.py`
- Modify: `backend/wocai/settings.py`, `backend/wocai/main.py:21,114,158`, `backend/wocai/runtime/runs.py:9,85-91,506-538`, `backend/wocai/runtime/tools.py:9,13,307-317,474`, `backend/wocai/runtime/context.py:51-59`, `backend/wocai/store/runstate.py:16-18`
- Modify (tests): `test_agent_loop.py`, `test_agent_tools.py`, `test_assistant_authoring_tools.py`, `test_assistant_canvas_tools.py`, `test_assistant_memory.py`, `test_assistant_service.py`, `test_run_manager.py`, `test_undo_turn.py`, and any other file `grep -rln "ScriptExecutor" backend` lists
- Regenerate: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: `RunRequest`, `ScriptResult`, `ScriptLimits` (Task 1); the worker (Task 2); `script_worker` fixture.
- Produces:
  ```python
  class WorkerUnavailable(Exception)          # message names the cause
  class WorkerRefused(Exception): code: str
  class WorkerClient:
      def __init__(self, *, socket: Path, grace_s: float = 12.0) -> None
      socket: Path
      async def run(self, *, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits) -> ScriptResult
  # tests/worker_harness.py
  def worker_client() -> WorkerClient   # the session worker
  # wocai.settings.Settings.worker_socket: Path
  ```

- [ ] **Step 1: Write the failing client tests**

Append to `backend/tests/worker_harness.py`:

```python
def worker_client():
    from wocai.runtime.worker_client import WorkerClient

    return WorkerClient(socket=Path(os.environ["WOCAI_WORKER_SOCKET"]))
```

Create `backend/tests/test_worker_client.py`:

```python
"""WorkerClient (Phase 8B): the old executor's interface, over the socket,
with the app's own deadline and a strict, capped answer."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.worker_harness import worker_client
from wocai.runtime.worker_client import WorkerClient, WorkerRefused, WorkerUnavailable
from wocai.worker.schema import ScriptLimits

LIMITS = ScriptLimits(timeout_s=0.5, memory_cap_mb=1024, output_cap_bytes=1024)


async def fake_worker(sock: Path, answer: bytes | None):
    """A socket server that sends `answer` raw, or never answers (None)."""
    async def handle(reader, writer):
        await reader.read(65536)
        if answer is None:
            await asyncio.sleep(3600)
        writer.write(answer)
        await writer.drain()
        writer.close()

    return await asyncio.start_unix_server(handle, path=str(sock))


def http(status: int, body: bytes) -> bytes:
    return f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\nContent-Type: application/json\r\n\r\n".encode() + body


async def test_the_real_worker_runs_a_script(tmp_path):
    script = tmp_path / "s.py"
    script.write_text("print('hi')", encoding="utf-8")
    result = await worker_client().run(script=script, cwd=tmp_path, limits=LIMITS)
    assert result.exit_code == 0 and result.stdout.strip() == "hi"


async def test_a_missing_socket_is_unavailable(tmp_path):
    with pytest.raises(WorkerUnavailable):
        await WorkerClient(socket=tmp_path / "none.sock").run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)


async def test_a_stalled_worker_ends_by_the_apps_deadline(tmp_path):
    sock = tmp_path / "stall.sock"
    server = await fake_worker(sock, None)
    try:
        with pytest.raises(WorkerUnavailable, match="deadline"):
            await asyncio.wait_for(
                WorkerClient(socket=sock, grace_s=0.3).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS), 10
            )
    finally:
        server.close()


async def test_an_oversized_answer_is_refused(tmp_path):
    sock = tmp_path / "big.sock"
    server = await fake_worker(sock, http(200, b"x" * 1_000_000))
    try:
        with pytest.raises(WorkerUnavailable, match="too large"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()


@pytest.mark.parametrize("body", [b"{}", b'{"exit_code": 0, "extra": 1}', b"not json"])
async def test_a_malformed_answer_is_refused(tmp_path, body):
    sock = tmp_path / "bad.sock"
    server = await fake_worker(sock, http(200, body))
    try:
        with pytest.raises(WorkerUnavailable, match="malformed"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()


async def test_a_refusal_names_its_code(tmp_path):
    with pytest.raises(WorkerRefused) as exc:
        await worker_client().run(script=Path("/etc/hostname"), cwd=tmp_path, limits=LIMITS)
    assert exc.value.code == "path_outside_projects"


async def test_a_5xx_is_unavailable(tmp_path):
    sock = tmp_path / "err.sock"
    server = await fake_worker(sock, http(500, b"{}"))
    try:
        with pytest.raises(WorkerUnavailable, match="HTTP 500"):
            await WorkerClient(socket=sock).run(script=tmp_path / "s.py", cwd=tmp_path, limits=LIMITS)
    finally:
        server.close()
```

Append to `backend/tests/test_run_manager.py` a test that uses the file's existing helpers to build a run whose fake LLM calls `run_script` once, with the manager's executor replaced by `WorkerClient(socket=tmp_path / "gone.sock")`, then asserts:

```python
    stage = state.stages[0]
    assert state.status == "failed"
    assert stage.ended_by == "infrastructure"
    assert stage.reason.startswith("script worker unavailable (") and "gone.sock" in stage.reason
```

and a second run in the same test with the manager's executor set back to `worker_client()` that finishes (`state.status == "finished"`). Build both runs exactly as the file's existing "crashing script" test builds its run; copy its setup lines into the new test rather than calling it.

- [ ] **Step 2: Run them to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_client.py -q`
Expected: ImportError — `wocai.runtime.worker_client` does not exist.

- [ ] **Step 3: The client**

Create `backend/wocai/runtime/worker_client.py`:

```python
"""The app's side of the script worker (Phase 8B). The same `run()` as the
executor it replaces, so the toolset, the loop and the run manager do not
change — plus what a process boundary needs: the app's own deadline (a
stalled worker must not hang a run), a cap on the answer's size, and a
strict parse of it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import httpx
from pydantic import ValidationError

from wocai.worker.schema import RunRequest, ScriptLimits, ScriptResult

# The worker's own kill grace (2 s) + pipe drain (5 s) + a margin.
_GRACE_S = 12.0
# JSON escaping can grow text: \uXXXX for control bytes is six characters.
_ANSWER_BYTES_PER_OUTPUT_BYTE = 6
_ANSWER_OVERHEAD_BYTES = 65_536


class WorkerUnavailable(Exception):
    """The worker did not give an answer the app can use. Ends the run
    (`ended_by = "infrastructure"`): it is not the agent's mistake."""


class WorkerRefused(Exception):
    """The worker refused the request. The app's scope gate should have
    refused it first, so this is a defect in the app."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class WorkerClient:
    def __init__(self, *, socket: Path, grace_s: float = _GRACE_S) -> None:
        self.socket = socket
        self._grace_s = grace_s

    async def run(
        self, *, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits
    ) -> ScriptResult:
        """`limits` is required and never defaulted (BUG-006). Cancelling
        the awaiting task closes the request; the worker then kills the
        script's process group."""
        body = RunRequest(script=str(script), cwd=str(cwd), args=list(args), limits=limits)
        cap = 2 * limits.output_cap_bytes * _ANSWER_BYTES_PER_OUTPUT_BYTE + _ANSWER_OVERHEAD_BYTES
        timeout = httpx.Timeout(connect=2.0, read=limits.timeout_s + self._grace_s, write=5.0, pool=2.0)
        transport = httpx.AsyncHTTPTransport(uds=str(self.socket))
        data = bytearray()
        try:
            async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
                async with client.stream(
                    "POST", "http://worker/run", content=body.model_dump_json(),
                    headers={"content-type": "application/json"},
                ) as response:
                    async for chunk in response.aiter_bytes():
                        data += chunk
                        if len(data) > cap:
                            raise WorkerUnavailable(f"answer too large (over {cap} bytes)")
        except httpx.ReadTimeout as exc:
            raise WorkerUnavailable(f"no answer before the deadline ({limits.timeout_s + self._grace_s:.0f} s)") from exc
        except httpx.HTTPError as exc:
            raise WorkerUnavailable(type(exc).__name__) from exc
        if response.status_code == 400:
            try:
                code = str(httpx.Response(400, content=bytes(data)).json()["error"])
            except (ValueError, KeyError, TypeError):
                code = "unknown"
            raise WorkerRefused(code)
        if response.status_code != 200:
            raise WorkerUnavailable(f"HTTP {response.status_code}")
        try:
            return ScriptResult.model_validate_json(bytes(data))
        except ValidationError as exc:
            raise WorkerUnavailable("malformed answer") from exc
```

In `backend/wocai/settings.py`, add to `Settings`:

```python
    worker_socket: Path
    """The script worker's Unix socket (Phase 8B), `WOCAI_WORKER_SOCKET`."""
```

and to `load_settings()`:

```python
        worker_socket=Path(os.environ.get("WOCAI_WORKER_SOCKET", "/run/wocai/worker.sock")),
```

In `backend/wocai/main.py`: replace `from wocai.runtime.executor import ScriptExecutor` with `from wocai.runtime.worker_client import WorkerClient`, and `executor = ScriptExecutor()` with `executor = WorkerClient(socket=settings.worker_socket)`.

In `backend/wocai/runtime/runs.py` and `tools.py`: replace `from wocai.runtime.executor import ScriptExecutor` / `ScriptExecutor, ScriptResult` with `from wocai.runtime.worker_client import WorkerClient` and `from wocai.worker.schema import ScriptLimits, ScriptResult` as each file needs; replace every type annotation `ScriptExecutor` with `WorkerClient`; take `ScriptLimits` from `wocai.worker.schema`, not from `wocai.store.runstate`.

In `backend/wocai/store/runstate.py`, add `"infrastructure"` to `EndedBy`:

```python
EndedBy = Literal[
    "finish_stage", "fail_stage", "budget", "iterations", "model_error", "internal_error",
    "infrastructure", "cancelled",
]
```

In `backend/wocai/runtime/context.py` `_ENDED`, add `"infrastructure": "the script worker was not available",`.

In `backend/wocai/runtime/runs.py`, import `WorkerRefused, WorkerUnavailable` and add this arm directly **before** `except ModelError as exc:`:

```python
            except (WorkerUnavailable, WorkerRefused) as exc:
                # SPEC §5's infrastructure breakage (Phase 8B): the worker gave
                # no usable answer, or refused a path the scope gate accepted.
                # Named, and never a tool result — it is not the agent's work.
                stage.status = "failed"
                stage.ended_by = "infrastructure"
                stage.finished_at = _now()
                if isinstance(exc, WorkerRefused):
                    logger.error("script worker refused a request: %s", exc.code)
                    stage.reason = f"script worker refused ({exc.code})"
                else:
                    stage.reason = f"script worker unavailable ({self._executor.socket}): {exc}"
                await self._write_section(state, stage, "The script worker was not available.", author)
                await self._finish(state, "failed", stage.reason, author)
                return
```

If `runs.py` has no module `logger`, add `logger = logging.getLogger(__name__)` with `import logging`.

- [ ] **Step 4: Move every test off `ScriptExecutor`**

Run: `grep -rln "ScriptExecutor\|wocai.runtime.executor" backend`
In each listed test file: replace the import with `from tests.worker_harness import worker_client` and every `ScriptExecutor()` with `worker_client()`; replace `from wocai.store.runstate import ScriptLimits` with `from wocai.worker.schema import ScriptLimits`.
Run the grep again. Expected: no output.

- [ ] **Step 5: Regenerate the API types**

```bash
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `"infrastructure"` appears in the `ended_by` enum of both files.

- [ ] **Step 6: Run the whole backend suite and the frontend suite**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` and `cd frontend && npm test`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add -A backend frontend/src/api/generated.ts
git commit -m "8B: WorkerClient with its own deadline; a worker failure ends the run as infrastructure"
```

---

### Task 4: Redact configured keys in every tool result

**Files:**
- Modify: `backend/wocai/store/config.py:264-274`, `backend/wocai/runtime/loop.py:52-60,168-176`, `backend/wocai/runtime/runs.py` (the `run_loop` call), `backend/wocai/assistant/service.py` (the `run_loop` call)
- Create: `backend/tests/test_redaction.py`

**Interfaces:**
- Produces: `ConfigStore.redact(text: str) -> str`; `run_loop(..., redact: Callable[[str], str])` — a **required** keyword argument.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_redaction.py`:

```python
"""Tool results never carry a configured key (Phase 8B, security I-4)."""

from __future__ import annotations

from pathlib import Path

from wocai.store.config import ConfigStore, ModelEntry

KEY = "sk-redact-me-0123456789"
FILE_KEY = "sk-from-a-file-9876543210"


def store(tmp_path: Path) -> ConfigStore:
    config = ConfigStore(config_root=tmp_path)
    config.save_model(ModelEntry(label="a", base_url="http://x", model="m", api_key=KEY))
    (tmp_path / "b.key").write_text(FILE_KEY + "\n", encoding="utf-8")
    config.save_model(ModelEntry(label="b", base_url="http://x", model="m", api_key_file="b.key"))
    return config


def test_every_copy_of_every_key_is_redacted(tmp_path):
    text = f"out: {KEY}\nerr: {FILE_KEY} and again {KEY}"
    assert store(tmp_path).redact(text) == "out: [redacted]\nerr: [redacted] and again [redacted]"


def test_text_without_a_key_is_unchanged(tmp_path):
    assert store(tmp_path).redact("nothing here") == "nothing here"
```

Append to `backend/tests/test_agent_loop.py` a test that runs `run_loop` with the file's fake adapter scripted to call one tool, a toolset stub whose `dispatch` returns `ToolResult(content=f"stdout:\n{KEY}\nstderr:\n{KEY}")`, an observer that records every emitted line, and `redact=lambda text: text.replace(KEY, "[redacted]")`; assert that `KEY` is in no `messages[i].content` and in no emitted line, and that `"[redacted]"` is in the tool message. Also call the tool with `arguments=json.dumps({"path": KEY})` and assert the emitted `tool_call` line holds `[redacted]`. Build the adapter, toolset and observer the way the file's existing loop tests build theirs.

Append to `backend/tests/test_run_manager.py` a test, set up like the file's crashing-script test, whose config holds a model with `api_key=KEY` and whose script prints `KEY` to stdout and to stderr; after the run, assert `KEY not in run_log_text` and `KEY not in` every message the fake LLM received after the `run_script` call, and `"[redacted]" in` the tool message.

- [ ] **Step 2: Run them to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_redaction.py tests/test_agent_loop.py tests/test_run_manager.py -q`
Expected: FAIL — `ConfigStore` has no `redact`; `run_loop` has no `redact`.

- [ ] **Step 3: The redaction**

In `backend/wocai/store/config.py`, replace `contains_secret` with a shared key list and add `redact`:

```python
    def _keys(self) -> list[str]:
        keys = []
        for model in self._read_models().models:
            try:
                key = self.resolve_key(model)
            except PathError:
                continue
            if key:
                keys.append(key)
        return keys

    def contains_secret(self, text: str) -> bool:
        """True when `text` holds any configured key. The keys are resolved
        here and compared here; nothing but a bool leaves."""
        return any(key in text for key in self._keys())

    def redact(self, text: str) -> str:
        """`text` with every configured key replaced by `[redacted]`
        (Phase 8B). Applied to every tool result and every log line the loop
        emits: a key a human put into a project file must not reach a model."""
        for key in sorted(self._keys(), key=len, reverse=True):
            text = text.replace(key, "[redacted]")
        return text
```

In `backend/wocai/runtime/loop.py`: add `redact: Callable[[str], str],` to `run_loop`'s keyword parameters (after `toolset`, no default; import `Callable` from `collections.abc`), document it in the docstring ("every tool result and every emitted tool line passes through `redact` first (Phase 8B)"), and change the dispatch block to:

```python
        for index, call in enumerate(calls):
            await emit("tool_call", redact(f"{call.name} {call.arguments[:200]}"))
            result = await toolset.dispatch(call)
            content = redact(result.content)
            messages.append(Message(role="tool", tool_call_id=call.id, content=content))
            await emit(
                "tool_result",
                f"{call.name}: {'error' if result.is_error else 'ok'} — {content[:200]}",
            )
```

Every later use of `result.content` in that block (the `reason=` of the terminal outcome) uses `content`.

In `backend/wocai/runtime/runs.py` and `backend/wocai/assistant/service.py`, pass `redact=self._config.redact` to `run_loop` (use the attribute name each class uses for its `ConfigStore`). Every test that calls `run_loop` directly passes `redact=lambda text: text`.

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add -A backend
git commit -m "8B: redact configured keys in every tool result and log line"
```

---

### Task 5: Containers — the worker, the egress proxy, compose, e2e

**Files:**
- Create: `docker/egress/squid.conf`
- Modify: `Dockerfile` (dev and runtime `mkdir`/`chown` lines), `docker-compose.yml`, `docker-compose.dev.yml`, `backend/tests/e2e_backend.py`

**Interfaces:**
- Consumes: `python -m wocai.worker`, `python -m wocai.worker.health` (Task 2); `WOCAI_WORKER_SOCKET` (Task 3).
- Produces: containers `wocai`, `wocai-worker`, `wocai-egress`; volumes `wocai-projects`, `wocai-home`, `wocai-socket`; networks `app-net`, `worker-net` (internal), `egress-net`.

- [ ] **Step 1: The proxy config**

Create `docker/egress/squid.conf`:

```
# The script worker's only network exit (Phase 8B, SPEC §11). Refuses the
# host, the app and every private, loopback, link-local, CGNAT and multicast
# address — checked on the RESOLVED address, so a public name that points
# at a private address is refused too. Allows HTTPS (CONNECT 443) and plain
# HTTP (80) to the public internet: PyPI for 8C, downloads for scripts.
http_port 3128
pid_filename none
pinger_enable off
cache deny all
cache_mem 0 MB
access_log stdio:/dev/stdout
cache_log stdio:/dev/stderr
cache_store_log none
coredump_dir /tmp
acl blocked dst 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10 0.0.0.0/8 224.0.0.0/4 ::1 fc00::/7 fe80::/10
acl SSL_ports port 443
acl Safe_ports port 80 443
acl CONNECT method CONNECT
http_access deny !Safe_ports
http_access deny CONNECT !SSL_ports
http_access deny blocked
http_access allow all
```

- [ ] **Step 2: The Dockerfile**

In both `RUN mkdir -p /data/projects /data/config && chown -R wocai:wocai ...` lines (dev and runtime stages), add `/run/wocai`:
- dev: `RUN mkdir -p /data/projects /data/config /run/wocai && chown -R wocai:wocai /data /app /run/wocai`
- runtime: `RUN mkdir -p /data/projects /data/config /run/wocai && chown -R wocai:wocai /data /run/wocai`

Add one comment line above each: `# /run/wocai: the worker's socket volume takes this owner (Phase 8B).`

- [ ] **Step 3: Production compose**

Replace `docker-compose.yml` with:

```yaml
# Production (SPEC §10): three containers from two images, UI and API at
# http://localhost:8700 (Wocai/USER-GUIDE.md).
#   wocai         the app: API, UI, tool loop, the API keys (/data/config)
#   wocai-worker  runs agent scripts; has no keys; "Open in VS Code" attaches here
#   wocai-egress  the worker's only network exit; refuses the host, the app
#                 and private addresses (docker/egress/squid.conf)
# Development uses docker-compose.dev.yml instead.
x-hardening: &hardening
  restart: unless-stopped
  # tini as PID 1 reaps orphans; no process may gain a capability.
  init: true
  security_opt:
    - no-new-privileges:true
  cap_drop:
    - ALL

services:
  wocai:
    <<: *hardening
    build: &build
      context: .
      dockerfile: Dockerfile
      target: runtime
    image: wocai:latest
    container_name: wocai
    environment:
      # The container "Open in VS Code" attaches to: the worker, which has
      # the projects and no keys. Must equal the worker's container_name.
      WOCAI_CONTAINER_NAME: wocai-worker
      WOCAI_PROJECTS_ROOT: /data/projects
      WOCAI_CONFIG_ROOT: /data/config
      WOCAI_WORKER_SOCKET: /run/wocai/worker.sock
      # Host names the app answers to, beyond loopback — see `ports` below.
      # WOCAI_ALLOWED_HOSTS: "wocai.lan"
    ports:
      # Localhost only (SPEC §11). To reach the app from another machine,
      # change the left side to 0.0.0.0 AND add the name or address that
      # machine uses to WOCAI_ALLOWED_HOSTS above. There is no
      # authentication yet (TASK-072).
      - "127.0.0.1:8700:8700"
    volumes:
      - wocai-projects:/data/projects
      # Bind mount: put a key file here from the host (`api_key_file`).
      - ./config:/data/config
      # Read-only: connect() works on a read-only mount.
      - wocai-socket:/run/wocai:ro
    networks: [app-net]
    depends_on:
      worker:
        condition: service_healthy

  worker:
    <<: *hardening
    build: *build
    image: wocai:latest
    container_name: wocai-worker
    command: ["python", "-m", "wocai.worker"]
    environment:
      WOCAI_PROJECTS_ROOT: /data/projects
      WOCAI_WORKER_SOCKET: /run/wocai/worker.sock
      PYTHONNOUSERSITE: "1"
      HTTP_PROXY: http://wocai-egress:3128
      HTTPS_PROXY: http://wocai-egress:3128
      http_proxy: http://wocai-egress:3128
      https_proxy: http://wocai-egress:3128
    volumes:
      - wocai-projects:/data/projects
      - wocai-socket:/run/wocai
      # The VS Code server (about 630 MB), kept when the container is made again.
      - wocai-home:/home/wocai
    # internal: no route out but the proxy. Never make it non-internal and
    # never remove the proxy: 8C's package installs need exactly this exit.
    networks: [worker-net]
    healthcheck:
      test: ["CMD", "python", "-m", "wocai.worker.health"]
      interval: 10s
      timeout: 3s
      start_period: 5s
      retries: 3
    # The first cap on a script's whole process tree, and a fork-bomb guard.
    mem_limit: 2g
    pids_limit: 256
    depends_on:
      - egress

  egress:
    <<: *hardening
    image: ubuntu/squid@sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029
    container_name: wocai-egress
    # The image's own `proxy` user: squid on 3128 needs no capability
    # (probed 2026-09-26 under cap_drop ALL and no-new-privileges).
    user: "13:13"
    entrypoint: ["squid"]
    command: ["-f", "/etc/squid/wocai.conf", "-NYC"]
    volumes:
      - ./docker/egress/squid.conf:/etc/squid/wocai.conf:ro
    networks: [worker-net, egress-net]

networks:
  app-net: {}
  worker-net:
    internal: true
  egress-net: {}

volumes:
  wocai-projects:
    name: wocai-projects
  wocai-home:
    name: wocai-home
  wocai-socket:
    name: wocai-socket
```

- [ ] **Step 4: Development compose**

Edit `docker-compose.dev.yml`:
- `backend`: set `WOCAI_CONTAINER_NAME: wocai-dev-worker`; add `WOCAI_WORKER_SOCKET: /run/wocai/worker.sock`; add the volume `wocai-dev-socket:/run/wocai:ro`; add `networks: [app-net]`; add `depends_on: {worker-dev: {condition: service_healthy}}`.
- Add the services `worker-dev` (same `build` as `backend`, `container_name: wocai-dev-worker`, `command: ["python", "-m", "wocai.worker"]`, volumes `./backend:/app/backend`, `./projects:/data/projects`, `wocai-dev-socket:/run/wocai`; environment as the production worker with the proxy at `http://wocai-dev-egress:3128`; `networks: [worker-net]`; the same healthcheck; `init`, `no-new-privileges`, `cap_drop: ALL`) and `egress-dev` (as production `egress`, `container_name: wocai-dev-egress`).
- Add the three networks (as production) and `volumes: {wocai-dev-socket: {}}`.

- [ ] **Step 5: The e2e backend starts a worker**

In `backend/tests/e2e_backend.py`, in `serve()`, after `prepare(...)` and before `from wocai.main import create_app`:

```python
    from tests.worker_harness import start_worker

    worker_sock = Path(projects).parent / "worker.sock"
    worker = start_worker(worker_sock, Path(projects))
    os.environ["WOCAI_WORKER_SOCKET"] = str(worker_sock)
```

and wrap the final `await asyncio.gather(...)` in `try: ... finally: worker.terminate(); worker.wait(timeout=10)`.

- [ ] **Step 6: Check compose, the suites and the e2e**

Run:
```bash
docker compose -f docker-compose.yml config -q && docker compose -f docker-compose.dev.yml config -q && echo compose-valid
docker compose -f docker-compose.dev.yml build
docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q
cd frontend && npm run e2e
```
Expected: `compose-valid`; pytest all PASS; e2e 3 passed.

- [ ] **Step 7: Commit**

```bash
git add docker/egress/squid.conf Dockerfile docker-compose.yml docker-compose.dev.yml backend/tests/e2e_backend.py
git commit -m "8B: worker and egress containers; VS Code attaches to the worker"
```

---

### Task 6: SPEC deltas B1–B8 and the docs

**Files:**
- Modify: `Wocai/SPEC.md` (header amendment, §4, §5, §6, §9, §10, §11, §12, §16), `Wocai/USER-GUIDE.md`, `.claude/CLAUDE.md`, `.claude/rules/rules.md`, `.claude/agents/backend-developer.md`, `.docs/architecture.md`

**Interfaces:** none (docs only).

- [ ] **Step 1: SPEC**

- Header: add an "Amended 2026-09-26, with the user's approval, for Phase 8B" paragraph naming §4, §5, §6, §9, §10, §11, §12, §16 and CR-009 B1–B8.
- **B1/B2 §9:** the opening becomes "One app process, one script worker, one egress proxy — three containers with clear boundaries."; the table row "Script executor | subprocess runner…" becomes "Script worker | a separate container (`wocai-worker`) reached over a Unix socket: subprocess runner with cwd lock, timeout, memory cap, output capture; no API keys | Python (`wocai.worker`), uvicorn"; add the row "Egress proxy | the worker's only network exit; refuses the host, the app and private addresses | squid"; the data-flow line: "run request → agent runtime loop → model manager (LLM) + script worker (over its socket) + project store (files)".
- **B3/B6 §10 Production:** "One image" becomes "Two images (Wocai's own and a pinned squid), three containers"; list the containers, the networks table and the volume table from the design; `WOCAI_CONTAINER_NAME` names the worker.
- **B6 §4:** in the "Open in VS Code" paragraph, "inside the running container" becomes "inside the worker container (`wocai-worker`), which has the projects and no keys".
- **B4 §11:** replace the *Known v1 limitation* sentence of "Script rails" with: "Scripts run in the worker container as its non-root user. The worker has no `/data/config`, so no script can read a key; its only network exit is the egress proxy, which refuses the host, the app and private, loopback, link-local and CGNAT addresses. Known limits: a script can read every project in the volume and reach public internet addresses; it is not further isolated inside the worker (§16)." Add to "Secrets": "Every tool result and every run-log line is redacted: a configured key becomes `[redacted]`."
- **B7 §5/§12:** where the run fails "on infrastructure breakage", add "(`ended_by = "infrastructure"`: the script worker gave no usable answer; the reason names the socket)".
- **B8 §6:** the Assistant's tool results are redacted the same way.
- **B5 §16:** "Sandbox hardening" gains "(the worker container is the first step)"; the TASK-072 bullet gains "authentication also closes the API to anything but the user's browser".

Run: `grep -n "Scripts run\s*in-container as the app" Wocai/SPEC.md` — Expected: no output.

- [ ] **Step 2: User guide**

In `Wocai/USER-GUIDE.md`:
- "Where your projects are": VS Code opens the item inside the container **`wocai-worker`**; add "Wocai runs as three containers: `wocai` (the app, and the only one with your keys), `wocai-worker` (runs scripts; VS Code attaches here) and `wocai-egress` (the scripts' only way to the internet)."
- "When the button does nothing": `docker ps` shows `wocai-worker`.
- New section "Upgrading to three containers (one time)": `docker compose down`, `docker volume rm wocai-home` (the VS Code server installs again on the next attach; nothing that a script wrote there before can follow), `docker compose up -d --build`.
- New short section "Scripts and the network": a script reaches public internet addresses through the proxy; it cannot reach your computer, your LAN or the app.

- [ ] **Step 3: Project docs**

- `.claude/CLAUDE.md` "How to Run": the test command becomes `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`; "Production" paragraph: three containers, what each holds, VS Code attaches to `wocai-worker`; "Stack": add `wocai/worker/` (the script worker) and the squid egress container.
- `.claude/rules/rules.md` "The project store is the only component that touches disk": "outside the project store and the script executor" becomes "outside the project store and the script worker (`wocai.worker`, which also binds its socket)".
- `.claude/agents/backend-developer.md`: "script executor" becomes "script worker (`wocai.worker`) and `WorkerClient`".
- `.docs/architecture.md`: the repo layout (`wocai/worker/`, `docker/egress/`, `runtime/worker_client.py`; remove `runtime/executor.py`), the compose lines, the component map, the mounted-volumes paragraph.

Run: `grep -rn "ScriptExecutor\|runtime/executor\|executor.py" .claude .docs/architecture.md Wocai` — Expected: no output.

- [ ] **Step 4: Commit**

```bash
git add Wocai .claude .docs/architecture.md
git commit -m "8B: SPEC deltas B1-B8, user guide and docs for the worker and the proxy"
```

---

### Task 7: Exit check and housekeeping

**Files:**
- Create: `.docs/plans/phase-8b-exit-test.md`
- Modify: `.docs/todo.md`, `.docs/todo_done.md`, `.claude/CLAUDE.md`

- [ ] **Step 1: Automated suites**

Run the backend suite (`--no-deps`), `npm test`, `npm run lint`, `npm run build`, `npm run e2e`, both `docker compose config -q`. Expected: all PASS. Record the counts.

- [ ] **Step 2: Production upgrade**

```bash
docker compose down
docker volume rm wocai-home
docker compose up -d --build
docker ps --format '{{.Names}} {{.Status}}'
```
Expected: `wocai`, `wocai-worker` (healthy), `wocai-egress` up; `docker logs wocai` shows `file watcher: native events`.

- [ ] **Step 3: Isolation checks (run by the executor)**

```bash
docker inspect wocai-worker --format '{{range .Mounts}}{{.Destination}} {{end}}'
docker exec wocai-worker sh -c 'ls /data/config 2>&1; for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline; echo; done | grep -c "wocai.main" || true'
docker exec wocai-worker python -c "
import urllib.request as u
for url in ['https://pypi.org/simple/','http://host.docker.internal:8700/api/config/models','http://wocai:8700/api/health','http://192.168.1.1/']:
    try: print('OK', url, u.urlopen(url, timeout=8).status)
    except Exception as e: print('NO', url, str(e)[:60])
"
```
Expected: mounts are only `/data/projects /run/wocai /home/wocai`; `/data/config` does not exist; `0` app processes; PyPI `OK`, the other three `NO`.

- [ ] **Step 4: Manual checks (the user)**

1. Open http://localhost:8700; the projects are there.
2. Run an agent whose stage runs a script that prints a line and writes a file: the run finishes; the script's output is in the run, and the file the script wrote in the worker shows in the app (the unplaced-files tray) — the app's watcher sees the worker's writes.
3. Press Stop during a run whose script sleeps 60 s: the run stops, and `docker exec wocai-worker ps`-free check — `docker exec wocai-worker sh -c 'for p in /proc/[0-9]*; do tr "\0" " " < $p/cmdline; echo; done'` — shows no sleeping script.
4. "Open in VS Code" on a file opens it inside `wocai-worker` (the first attach installs the VS Code server again).
5. `docker compose down` completes in about 4 s.

- [ ] **Step 5: Exit record and housekeeping**

Write `.docs/plans/phase-8b-exit-test.md` (suites, the isolation-check output, the manual results, discrepancies as BUGs in `.docs/todo.md`). Move TASK-066 to `.docs/todo_done.md`; mark CR-009 B1–B8 applied; update the tallies; add the 8B sentence to the status in `.claude/CLAUDE.md` and the exit record to its Context Files line.

- [ ] **Step 6: Commit**

```bash
git add .docs .claude/CLAUDE.md
git commit -m "8B: exit record and housekeeping"
```
