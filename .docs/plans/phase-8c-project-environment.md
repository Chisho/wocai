# Phase 8C — Project Environment, Script Runs, Assistant Script Tools: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each project has one Python environment that the human and the Assistant prepare with uv (`requirements.in` → Sync → `requirements.txt` + a venv in the worker). Agent scripts run in that venv. A new run kind, `script`, runs one `.py` file with no LLM. The Assistant gets `run_script` and `sync_environment`.

**Architecture:** The worker (8B) gains three routes that drive uv in a worker-only volume `wocai-envs` and stream the uv log as NDJSON. The app gains an `EnvironmentManager` that derives the environment state from the project files and one worker call, runs Sync/Update/Install, writes `requirements.txt` (undoable, by the author of the Sync) and a log (a record) through the project store, and emits `environment.changed` / `environment.line`. `RunManager` checks the environment at every run start, and runs script runs next to agent runs. The frontend gains an Environment panel, a Run action on scripts and a `script` badge.

**Tech Stack:** Python 3.12, uv (from PyPI, pinned and hashed in `backend/requirements.lock`), uvicorn 0.53, httpx 0.28, pydantic; pytest with local wheels (no network); React/TypeScript, Zustand, dockview, vitest, Playwright.

**Spec:** [`.docs/plans/phase-8c-project-environment-design.md`](phase-8c-project-environment-design.md) (approved 2026-09-25), with the rulings below (2026-09-27).

## Rulings of 2026-09-27 (the user, on the architect's gap report)

These add to or change the design. They are CR-009 items C9–C19, one per ruling, R1 = C9 … R11 = C19 (see Task 10).

| # | Ruling |
|---|---|
| R1 | `RunState.kind: Literal["agent", "script"]` is **required**, with no default. The projects `exit-8a` and `exit-8b` are deleted; the `run.json` files of the project `test` get `"kind": "agent"` by hand (Task 4, Step 9). |
| R2 | Creating a project starts a Sync in the background (author: the creator). |
| R3 | The venv key is the project root relative to the worker's projects root (production: the project name). Layout: `/data/envs/venvs/<key>/`, uv cache `/data/envs/cache/`. |
| R4 | `failed` = the pins are stale or the venv is not built, **and** the newest log records a failure. A failed Update that left a working venv reads `ready`. |
| R5 | A script run: exit 0 → `finished`; non-zero exit, timeout or kill → `failed`; a worker failure → `failed` with `ended = "infrastructure"`; a cancel → `cancelled`. `resume` refuses a script run. |
| R6 | The unplaced-files tray lists the latest run of **each kind** per agent. |
| R7 | A run start that finds `not_built` installs from the pins. A second start in the same project joins that install (awaits it); it does not refuse. A user Sync still refuses runs, and runs still refuse a user Sync. |
| R8 | The Run action is on Script nodes and on `.py` file windows under `agents/<agent>/` (there are no "script rows" in the agent node). |
| R9 | A project rename or delete forgets the venv (best effort; the venv is not state). Both refuse while a sync is live. |
| R10 | SPEC §11 known limits: a sync can build a pure-Python sdist (third-party code, the same trust as a script); `requirements.in` options (`--index-url`, `-r`, `file://`, VCS URLs) are honoured; the venv is writable by uid 1000, so "agents cannot change it" is policy; `wocai-envs` is not backed up and its cache grows. |
| R11 | One image for the app and the worker: uv is in both; the curated packages leave both. |

## Global Constraints

- Language of every doc and comment you write: ASD-STE100.
- No backward compatibility, no alias, no dead code (`.claude/rules/rules.md`). The `scripts` extra, its lock lines and the curated-library test are deleted. No fallback for a `run.json` without `kind` (R1).
- The worker imports only `wocai.worker.*`, the standard library, pydantic and uvicorn. uv is a program, found with `shutil.which("uv")`, never imported. The app imports only `wocai.worker.schema` from the worker.
- One write path: every file in a project (`requirements.in`, `requirements.txt`, the logs, the run files of a script run) is written by the app through `ProjectStore.apply`. The worker writes only under `/data/envs/`.
- Venv interpreter: `WOCAI_ENV_PYTHON`, default `/usr/local/bin/python3.12`. No `--system-site-packages`.
- `SYNC_TIMEOUT_S = 900.0`, one constant in `wocai.worker.schema`, used by both sides.
- Default `requirements.in` (the scaffold): `numpy`, `pandas`, `openpyxl`, `pillow`, `pypdf`, one per line, no pins.
- `requirements.txt` first line: `# wocai: requirements.in sha256=<64 hex>`.
- Log file: `environment/logs/<YYYYMMDD-HHMMSS>-<sync|update|install>.log`; first line `# wocai: <mode> <ok|failed> in=<sha|-> txt=<sha|->`.
- Tool results for the Assistant: at most the **last 4,000 characters** of each stream and of a log.
- Error codes: `environment_busy` (409), `environment_not_ready` (409), `worker_unavailable` (503).
- WebSocket events: `environment.changed` (payload `EnvironmentView`), `environment.line` (payload `EnvironmentLinePayload{line}`).
- Tests: backend `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest`; frontend `cd frontend && npm test`. No test uses the network or spends a token: uv runs `--offline` against local wheels.
- A commit after each task.

## Review Focus

1. **`requirements.in` is edited while a sync runs** — the pins carry the hash of the `.in` the worker read, so afterwards the state is `stale` and a run refuses with "press Sync"; nothing claims `ready` for pins that do not match. Pinned in Task 5.
2. **`requirements.in` has comments, blank lines and trailing spaces** (`pandas  # for tables`) — compile works; the header hash is of the exact bytes. Pinned in Task 2.
3. **The worker restarts during a sync** — the sync ends `failed` with "script worker unavailable" in its log, the live slot is cleared, and the next Sync works. Pinned in Task 5.
4. **A human deletes or edits `requirements.txt` by hand** — deleted → `stale` (run refuses); edited → `not_built` (the next run installs the edited pins). Pinned in Task 5.
5. **Two tabs press Sync at the same time** — one sync runs, the other gets `environment_busy` (409); one log is written. Pinned in Task 7.

---

## File Structure

| File | Change | Responsibility |
|---|---|---|
| `backend/pyproject.toml`, `backend/requirements.lock` | modify | `worker` extra (uv) replaces `scripts` |
| `Dockerfile`, `docker-compose.yml`, `docker-compose.dev.yml` | modify | `.[dev,worker]`; `/data/envs`; volume `wocai-envs` on the worker |
| `backend/tests/wheels.py` | create | build tiny local wheels with `zipfile` |
| `backend/tests/conftest.py`, `backend/tests/worker_harness.py` | modify | wheels folder, envs root, offline uv |
| `backend/wocai/worker/schema.py` | modify | `project_root` in `RunRequest`; `EnvRequest`, `SyncRequest`, `EnvSynced`, `EnvSyncResult`, `SYNC_TIMEOUT_S` |
| `backend/wocai/worker/runner.py` | modify | `check_project`, `venv_key`; scripts inside the project; the venv interpreter |
| `backend/wocai/worker/env.py` | create | uv: compile, venv, sync, marker, uv env allowlist, per-key lock |
| `backend/wocai/worker/app.py` | modify | `_serve` cancel helper; NDJSON; `/env/state`, `/env/sync`, `/env/delete` |
| `backend/wocai/worker/__main__.py` | modify | `WOCAI_ENVS_ROOT` and the uv settings |
| `backend/wocai/runtime/worker_client.py` | modify | `run(project_root=…)`, `env_state`, `sync`, `forget` |
| `backend/wocai/store/scaffold.py`, `store/mirror.py`, `store/watcher.py`, `store/store.py` | modify | default `.in`; `environment/` on the history surface; `read_environment`; kind-aware Outputs and tray |
| `backend/wocai/store/runstate.py` | modify | `RunKind`, `ScriptRecord`, `RunState.kind`, `RunState.script` |
| `backend/wocai/store/commands/environment.py` | create | `WriteEnvironmentLog`, `DeleteEnvironmentLog` |
| `backend/wocai/store/commands/agents.py`, `commands/__init__.py` | modify | pin refusal for script runs; register the new module |
| `backend/wocai/runtime/environment.py` | create | `EnvironmentManager`: state, sync, install-join, forget, events |
| `backend/wocai/runtime/runs.py`, `runtime/report.py`, `runtime/tools.py`, `runtime/scope.py` | modify | env check; script runs; kind-aware keys; venv for agents; read grant |
| `backend/wocai/api/environment.py`, `api/runs.py`, `api/projects.py`, `api/__init__.py`, `api/schema.py`, `main.py` | create / modify | routes, events, errors, wiring |
| `backend/wocai/assistant/tools.py`, `assistant/prompt.py`, `assistant/service.py` | modify | `run_script`, `sync_environment`; prompt; guard |
| `backend/tests/*` | create / modify | see each task |
| `backend/openapi.json`, `frontend/src/api/generated.ts` | regenerate | types |
| `frontend/src/environment/*` | create | store, panel, log list |
| `frontend/src/runs/RunScriptDialog.tsx` | create | the Run dialog |
| `frontend/src/shell/layout.ts`, `Layout.tsx`, `api/client.ts`, `api/ws.ts`, `api/runTypes.ts`, `store/runStore.ts`, `canvas/nodes/ObjectNode.tsx`, `windows/FileWindow.tsx`, `windows/paths.ts`, `runs/RunMonitor.tsx` | modify | panel, actions, filters, badge |
| `frontend/e2e/happy-path.spec.ts`, `backend/tests/e2e_backend.py` | modify | wheels; wait for `ready` |
| `Wocai/SPEC.md`, `Wocai/USER-GUIDE.md`, `.claude/CLAUDE.md`, `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md` | modify | docs |
| `.docs/plans/phase-8c-exit-test.md` | create | exit record |

---

### Task 1: uv in the image, the envs volume, local test wheels

**Agent:** backend-developer.

**Files:**
- Modify: `backend/pyproject.toml:24-26`, `backend/requirements.lock` (header and body), `Dockerfile` (dev and runtime stages), `docker-compose.yml`, `docker-compose.dev.yml`
- Create: `backend/tests/wheels.py`, `backend/tests/test_wheels.py`
- Modify: `backend/tests/worker_harness.py`, `backend/tests/conftest.py`
- Modify: `backend/wocai/runtime/tools.py:234-235` and `:374-375` (tool texts that name pandas)
- Delete: the curated-library test in `backend/tests/test_worker_runner.py:363-383`; the pandas mention in `backend/tests/test_agent_tools.py:271`

**Interfaces:**
- Produces: `tests.wheels.build_wheel(folder: Path, name: str, version: str, requires: Sequence[str] = ()) -> Path`; `tests.wheels.DEFAULT_PACKAGES = ("numpy", "pandas", "openpyxl", "pillow", "pypdf")`; `tests.wheels.build_test_index(folder: Path) -> Path` (every default package at `1.0`, `tinyprint` at `1.0` and `2.0`, `needsdep` `1.0` requiring `tinyprint`); `start_worker(sock, projects_root, *, envs_root, wheels)`; session env `WOCAI_WHEELS` (the folder).

- [ ] **Step 1: Replace the `scripts` extra with `worker`**

In `backend/pyproject.toml`, replace the `scripts` lines with:

```toml
# The worker's installer (Phase 8C): uv builds each project's environment.
# A program, not a library — nothing imports it. The curated packages
# left the image: they are the default requirements.in of a new project.
worker = ["uv>=0.8"]
```

- [ ] **Step 2: Refresh the lock**

Change the header's `--extra scripts` to `--extra worker` and its first paragraph to name "its `worker` extra (uv, the project environments' installer)". Run the header's command from the repository root and replace everything below the header with its output. Do not type a uv version by hand: take the one the refresh resolves.

Run: `grep -c '^uv==' backend/requirements.lock; grep -c '^pandas==' backend/requirements.lock`
Expected: `1` then `0`.

- [ ] **Step 3: Dockerfile**

In the dev stage: `pip install --no-cache-dir --no-build-isolation -e ".[dev,worker]"` and rewrite the comment above it (uv is the environments' installer; the curated packages are a project's default `requirements.in` now). In both stages add `/data/envs` to the `mkdir -p` and `chown` lines:

```dockerfile
# /run/wocai: the worker's socket volume takes this owner (Phase 8B).
# /data/envs: the worker's project environments volume (Phase 8C).
RUN mkdir -p /data/projects /data/config /data/envs /run/wocai && chown -R wocai:wocai /data /app /run/wocai
```

- [ ] **Step 4: Compose files**

`docker-compose.yml`, worker service: add `- wocai-envs:/data/envs` to `volumes`, and to `environment`:

```yaml
      WOCAI_ENVS_ROOT: /data/envs
```

Add at the bottom `wocai-envs:` with `name: wocai-envs`. The app service does **not** mount it. `docker-compose.dev.yml`, `worker-dev`: the same with `wocai-dev-envs:/data/envs`, and `wocai-dev-envs: {}` in `volumes`.

Run: `docker compose config -q && docker compose -f docker-compose.dev.yml config -q && echo OK`
Expected: `OK`.

- [ ] **Step 5: Write the failing wheel test**

`backend/tests/test_wheels.py`:

```python
"""The local wheels every environment test installs from (Phase 8C): valid
wheels uv accepts offline, built with zipfile — no setuptools, no network."""

import shutil
import subprocess
import sys
import zipfile

from tests.wheels import build_test_index, build_wheel


def test_a_built_wheel_has_metadata_wheel_and_record(tmp_path):
    wheel = build_wheel(tmp_path, "tinyprint", "1.0", requires=["needsdep"])
    assert wheel.name == "tinyprint-1.0-py3-none-any.whl"
    names = set(zipfile.ZipFile(wheel).namelist())
    assert {"tinyprint/__init__.py", "tinyprint-1.0.dist-info/METADATA",
            "tinyprint-1.0.dist-info/WHEEL", "tinyprint-1.0.dist-info/RECORD"} <= names
    metadata = zipfile.ZipFile(wheel).read("tinyprint-1.0.dist-info/METADATA").decode()
    assert "Requires-Dist: needsdep" in metadata


def test_uv_installs_the_index_offline_into_a_fresh_venv(tmp_path):
    index = build_test_index(tmp_path / "wheels")
    uv = shutil.which("uv")
    assert uv, "uv is in the image (the worker extra)"
    venv = tmp_path / "venv"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "UV_CACHE_DIR": str(tmp_path / "cache"),
           "UV_NO_CONFIG": "1", "UV_OFFLINE": "1", "UV_NO_INDEX": "1", "UV_FIND_LINKS": str(index)}
    subprocess.run([uv, "venv", str(venv), "--python", sys.executable], check=True, env=env)
    subprocess.run([uv, "pip", "install", "--python", str(venv / "bin/python"), "needsdep"],
                   check=True, env=env)
    out = subprocess.run([str(venv / "bin/python"), "-c", "import tinyprint; print(tinyprint.VERSION)"],
                         check=True, capture_output=True, text=True, env=env)
    assert out.stdout.strip() == "2.0"
```

- [ ] **Step 6: Run it to make sure it fails**

Run: `docker compose -f docker-compose.dev.yml build backend && docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_wheels.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'tests.wheels'`.

- [ ] **Step 7: Write the wheel builder**

`backend/tests/wheels.py`:

```python
"""Tiny pure-Python wheels for offline environment tests (Phase 8C). A wheel
is a zip: the package, METADATA, WHEEL and a RECORD of urlsafe-base64
sha256 lines. Nothing here needs setuptools or the network."""

from __future__ import annotations

import base64
import hashlib
import zipfile
from collections.abc import Sequence
from pathlib import Path

DEFAULT_PACKAGES = ("numpy", "pandas", "openpyxl", "pillow", "pypdf")


def _record_line(name: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{name},sha256={digest},{len(data)}"


def build_wheel(folder: Path, name: str, version: str, requires: Sequence[str] = ()) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    module = name.replace("-", "_")
    info = f"{module}-{version}.dist-info"
    files = {
        f"{module}/__init__.py": f'VERSION = "{version}"\n'.encode(),
        f"{info}/METADATA": (
            "Metadata-Version: 2.1\n"
            f"Name: {name}\nVersion: {version}\n"
            + "".join(f"Requires-Dist: {req}\n" for req in requires)
        ).encode(),
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: wocai-tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = "\n".join(_record_line(path, data) for path, data in files.items())
    files[f"{info}/RECORD"] = (record + f"\n{info}/RECORD,,\n").encode()
    wheel = folder / f"{module}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in files.items():
            zf.writestr(path, data)
    return wheel


def build_test_index(folder: Path) -> Path:
    """The default packages at 1.0; tinyprint at 1.0 and 2.0 (Update moves
    the pin); needsdep 1.0 requires tinyprint (resolution)."""
    for name in DEFAULT_PACKAGES:
        build_wheel(folder, name, "1.0")
    build_wheel(folder, "tinyprint", "1.0")
    build_wheel(folder, "tinyprint", "2.0")
    build_wheel(folder, "needsdep", "1.0", requires=["tinyprint"])
    return folder
```

- [ ] **Step 8: The session worker gets the wheels and an envs root**

`backend/tests/worker_harness.py`:

```python
def start_worker(sock: Path, projects_root: Path, *, envs_root: Path, wheels: Path) -> subprocess.Popen:
    env = {
        **os.environ,
        "WOCAI_WORKER_SOCKET": str(sock),
        "WOCAI_PROJECTS_ROOT": str(projects_root),
        "WOCAI_ENVS_ROOT": str(envs_root),
        # No network in a test (SPEC §13): uv installs from the local wheels.
        "WOCAI_UV_FIND_LINKS": str(wheels),
        "WOCAI_UV_OFFLINE": "1",
    }
    ...  # the rest as before
```

`backend/tests/conftest.py`, in `script_worker`: build the index once, and export it for the tests that add their own wheels:

```python
    root = tmp_path_factory.getbasetemp()
    wheels = build_test_index(root / "wheels")
    os.environ["WOCAI_WHEELS"] = str(wheels)
    sock = root / "worker.sock"
    proc = start_worker(sock, root, envs_root=root / "envs", wheels=wheels)
```

The projects root stays `root` (every test's `tmp_path` sits in it). The envs root `root / "envs"` is inside it but is no project: the worker refuses a `project_root` at or below its envs root (Task 2).

Every other `start_worker(...)` caller (search `start_worker(` in `backend/tests/`) passes `envs_root=tmp_path / "envs", wheels=Path(os.environ["WOCAI_WHEELS"])`.

- [ ] **Step 9: Remove the curated-library assumptions**

Delete the test at `backend/tests/test_worker_runner.py:363-383` (it imports pandas in the image). In `runtime/tools.py` rewrite the two tool texts that promise pandas & co. to: "The project's environment decides what a script can import: see `environment/requirements.txt`." In `test_agent_tools.py:271` drop the pandas assertion the same way.

- [ ] **Step 10: Run the tests**

Run: `docker compose -f docker-compose.dev.yml build backend && docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: all pass (the count drops by the deleted test and grows by two).

- [ ] **Step 11: Commit**

```bash
git add backend/pyproject.toml backend/requirements.lock Dockerfile docker-compose.yml docker-compose.dev.yml backend/tests backend/wocai/runtime/tools.py
git commit -m "8C: uv in the image, the wocai-envs volume, local test wheels; the curated packages leave the image"
```

---

### Task 2: Worker — environment routes, NDJSON, the venv interpreter

**Agent:** backend-developer.

**Files:**
- Modify: `backend/wocai/worker/schema.py`, `backend/wocai/worker/runner.py`, `backend/wocai/worker/app.py`, `backend/wocai/worker/__main__.py`
- Create: `backend/wocai/worker/env.py`, `backend/tests/test_worker_env.py`
- Modify: `backend/tests/test_worker_app.py`, `backend/tests/test_worker_runner.py`, `backend/tests/worker_harness.py` (an NDJSON reader)

**Interfaces:**
- Consumes: Task 1's wheels, `WOCAI_ENVS_ROOT`, `WOCAI_UV_*`.
- Produces (in `wocai.worker.schema`):

```python
SYNC_TIMEOUT_S = 900.0
PINS_HEADER = "# wocai: requirements.in sha256="
SyncMode = Literal["sync", "update", "install"]

class RunRequest(BaseModel):          # extra="forbid"
    project_root: str                  # new, absolute
    script: str
    cwd: str
    args: list[str]
    limits: ScriptLimits

class EnvRequest(BaseModel):           # extra="forbid"
    project_root: str

class SyncRequest(EnvRequest):
    mode: SyncMode

class EnvSynced(BaseModel):            # the marker, and the answer of /env/state
    requirements_sha256: str
    python: str                        # "3.12"

class EnvStateAnswer(BaseModel):
    synced: EnvSynced | None

class EnvSyncResult(BaseModel):        # extra="forbid"; the last NDJSON object's "result"
    status: Literal["ok", "failed"]
    pins: str | None                   # the full requirements.txt text, header included
    in_sha256: str | None
    txt_sha256: str | None             # sha256 of `pins` as UTF-8 bytes
    error: str | None
```

- NDJSON frames of `POST /env/sync`: `{"line": "<text>"}` many times, then exactly one `{"result": {…EnvSyncResult…}}`.
- `POST /env/state` → `EnvStateAnswer`. `POST /env/delete` → `{"ok": true}`.
- Refusal codes (400): the 8B codes, plus `project_outside_projects`, `project_not_a_folder`, `script_outside_project`, `env_not_built`, `pins_missing`, `pins_stale`. Busy (409): `env_busy`.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_worker_env.py` (every test uses the session worker through `post_ndjson`, a helper added to `worker_harness.py` in Step 3; `project` is a fixture that makes `tmp_path/"demo"/"environment"` and returns the project root):

```python
"""The worker's environment routes (Phase 8C), against the session worker and
the local wheels. No network: uv runs --offline --no-index --find-links."""

import hashlib
import json

import pytest

from tests.worker_harness import post, post_ndjson


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "demo"
    (root / "environment").mkdir(parents=True)
    return root


def write_in(project, text):
    (project / "environment" / "requirements.in").write_text(text, encoding="utf-8")


def sync(sock, project, mode="sync"):
    lines, result = post_ndjson(sock, "/env/sync", {"project_root": str(project), "mode": mode})
    return lines, result


def state(sock, project):
    status, body = post(sock, "/env/state", json.dumps({"project_root": str(project)}).encode())
    assert status == 200
    return json.loads(body)["synced"]


def test_sync_compiles_the_in_file_into_headed_pins_and_builds_the_venv(script_worker, project):
    write_in(project, "needsdep\n")
    lines, result = sync(script_worker, project)
    assert result["status"] == "ok", lines
    in_sha = hashlib.sha256(b"needsdep\n").hexdigest()
    assert result["in_sha256"] == in_sha
    assert result["pins"].startswith(f"# wocai: requirements.in sha256={in_sha}\n")
    assert "needsdep==1.0" in result["pins"] and "tinyprint==2.0" in result["pins"]
    assert result["txt_sha256"] == hashlib.sha256(result["pins"].encode()).hexdigest()
    assert state(script_worker, project) == {"requirements_sha256": result["txt_sha256"], "python": "3.12"}
    assert lines, "uv's log lines stream before the result"


def test_comments_blank_lines_and_trailing_spaces_compile(script_worker, project):
    write_in(project, "# tables\n\ntinyprint   # printing\n")
    _, result = sync(script_worker, project)
    assert result["status"] == "ok"
    assert "tinyprint==2.0" in result["pins"]


def test_sync_with_current_pins_does_not_recompile(script_worker, project):
    write_in(project, "tinyprint==1.0\n")
    _, first = sync(script_worker, project)
    (project / "environment" / "requirements.txt").write_text(first["pins"], encoding="utf-8")
    _, second = sync(script_worker, project)
    assert second["pins"] == first["pins"]


def test_update_moves_a_pin_to_the_newest_allowed_version(script_worker, project, tmp_path):
    write_in(project, "tinyprint<2\n")
    _, first = sync(script_worker, project)
    assert "tinyprint==1.0" in first["pins"]
    write_in(project, "tinyprint\n")
    (project / "environment" / "requirements.txt").write_text(first["pins"], encoding="utf-8")
    _, updated = sync(script_worker, project, mode="update")
    assert "tinyprint==2.0" in updated["pins"]


def test_a_package_that_does_not_exist_fails_and_the_log_names_it(script_worker, project):
    write_in(project, "no-such-package-xyz\n")
    lines, result = sync(script_worker, project)
    assert result["status"] == "failed"
    assert "no-such-package-xyz" in "\n".join(lines) + (result["error"] or "")
    assert state(script_worker, project) is None


def test_install_uses_the_pins_on_disk_and_refuses_stale_ones(script_worker, project):
    write_in(project, "tinyprint\n")
    _, compiled = sync(script_worker, project)
    (project / "environment" / "requirements.txt").write_text(compiled["pins"], encoding="utf-8")
    post(script_worker, "/env/delete", json.dumps({"project_root": str(project)}).encode())
    _, installed = sync(script_worker, project, mode="install")
    assert installed["status"] == "ok" and installed["txt_sha256"] == compiled["txt_sha256"]
    write_in(project, "needsdep\n")
    status, body = post(script_worker, "/env/sync", json.dumps(
        {"project_root": str(project), "mode": "install"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "pins_stale"})


def test_a_script_in_the_venv_cannot_import_the_backend(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    python = next((script_worker.parent / "envs" / "venvs").rglob("demo/bin/python"))
    import subprocess
    out = subprocess.run([str(python), "-c", "import fastapi"], capture_output=True, text=True)
    assert out.returncode != 0 and "No module named 'fastapi'" in out.stderr


def test_delete_removes_the_venv(script_worker, project):
    write_in(project, "tinyprint\n")
    sync(script_worker, project)
    assert state(script_worker, project) is not None
    status, _ = post(script_worker, "/env/delete", json.dumps({"project_root": str(project)}).encode())
    assert status == 200 and state(script_worker, project) is None


def test_a_second_sync_of_the_same_project_is_refused_while_one_runs(script_worker, project):
    import threading
    write_in(project, "tinyprint\n")
    results = []
    first = threading.Thread(target=lambda: results.append(sync(script_worker, project)))
    first.start()
    # The first sync holds the key's lock for the whole uv run.
    status = None
    for _ in range(200):
        status, body = post(script_worker, "/env/sync", json.dumps(
            {"project_root": str(project), "mode": "sync"}).encode())
        if status == 409:
            break
    first.join()
    assert status == 409


def test_a_project_root_outside_the_projects_root_is_refused(script_worker):
    status, body = post(script_worker, "/env/state", json.dumps({"project_root": "/etc"}).encode())
    assert (status, json.loads(body)) == (400, {"error": "project_outside_projects"})
```

The concurrency test is timing-dependent: the first sync can end before the second request arrives. Record `first.is_alive()` next to each status, and assert only what that proves: `assert any(st == 409 for st, alive in seen if alive) or not any(alive for _, alive in seen)`. Do not add a test hook to production code to hold the lock. Task 7 pins the user-visible behavior deterministically, on the app's own slot.

In `test_worker_app.py` add:

```python
def test_a_script_outside_its_project_is_refused(script_worker, tmp_path):
    a = tmp_path / "a"; b = tmp_path / "b"
    (a / "run").mkdir(parents=True); b.mkdir()
    script = b / "x.py"; script.write_text("print(1)\n")
    body = run_body(script, a / "run", project_root=a)
    status, answer = post(script_worker, "/run", body)
    assert (status, json.loads(answer)) == (400, {"error": "script_outside_project"})


def test_run_needs_a_built_environment(script_worker, tmp_path):
    project = tmp_path / "p"; (project / "run").mkdir(parents=True)
    script = project / "x.py"; script.write_text("print(1)\n")
    status, answer = post(script_worker, "/run", run_body(script, project / "run", project_root=project))
    assert (status, json.loads(answer)) == (400, {"error": "env_not_built"})
```

`run_body(script, cwd, args="", project_root=None)` gains `project_root` (default: `cwd.parent`); every existing `/run` test first builds that project's environment with the helper `ready_venv(sock, project_root)` (a sync of an empty `requirements.in`), added to `worker_harness.py`.

- [ ] **Step 2: Run them to make sure they fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_env.py tests/test_worker_app.py -q`
Expected: FAIL (`post_ndjson` does not exist; `/env/sync` answers 404).

- [ ] **Step 3: Test helpers for NDJSON**

In `worker_harness.py`, `post` sends `Connection: close` and reads until EOF, so a chunked answer arrives whole. Add a de-chunker and the NDJSON reader:

```python
def _dechunk(body: bytes) -> bytes:
    out = b""
    while body:
        size_line, _, rest = body.partition(b"\r\n")
        size = int(size_line.split(b";")[0], 16)
        if size == 0:
            break
        out += rest[:size]
        body = rest[size + 2:]
    return out


def post_ndjson(sock: Path, path: str, payload: dict) -> tuple[list[str], dict]:
    """POST, read the whole NDJSON answer: the log lines and the result.
    Asserts the status is 200 — a refusal is tested with `post`."""
    import json
    status, raw = post(sock, path, json.dumps(payload).encode(), timeout=120)
    assert status == 200, raw
    frames = [json.loads(line) for line in _dechunk(raw).splitlines() if line.strip()]
    assert "result" in frames[-1]
    return [frame["line"] for frame in frames[:-1]], frames[-1]["result"]


def ready_venv(sock: Path, project_root: Path) -> None:
    """An empty environment for a test that only needs /run to work."""
    (project_root / "environment").mkdir(parents=True, exist_ok=True)
    (project_root / "environment" / "requirements.in").write_text("", encoding="utf-8")
    _, result = post_ndjson(sock, "/env/sync", {"project_root": str(project_root), "mode": "sync"})
    assert result["status"] == "ok", result
```

`post` gains `timeout: float = 30` (used in `s.settimeout`), and splits the head from the body before the status parse, as today.

- [ ] **Step 4: Schema**

Add to `wocai/worker/schema.py` the Interfaces block above verbatim, `project_root` first in `RunRequest`, with docstrings: `project_root` — "the project the script belongs to; the worker takes the interpreter from that project's environment and refuses a script or cwd outside it"; `EnvSyncResult.pins` — "the whole `requirements.txt`, header included, exactly as the app must write it: `txt_sha256` is its hash, and the marker holds the same hash".

- [ ] **Step 5: Runner — the project check and the interpreter**

In `wocai/worker/runner.py` add:

```python
def check_project(project_root: str, *, projects_root: Path, envs_root: Path, must_exist: bool = True) -> tuple[Path, str]:
    """The project folder and its venv key (the path relative to the
    projects root, R3). Absolute; under the projects root, not equal to
    it; not under the envs root. `must_exist=False` is for /env/delete: a
    project that was deleted or renamed still has a venv to remove, so the
    path is normalized without resolving it."""
    if not Path(project_root).is_absolute():
        raise RequestRefused("path_not_absolute")
    root = projects_root.resolve(strict=True)
    envs = envs_root.resolve()
    path = Path(project_root).resolve() if must_exist else Path(os.path.normpath(project_root))
    if os.path.commonpath([root, path]) != str(root) or path == root:
        raise RequestRefused("project_outside_projects")
    if os.path.commonpath([envs, path]) == str(envs):
        raise RequestRefused("project_outside_projects")
    if must_exist and not path.is_dir():
        raise RequestRefused("project_not_a_folder")
    return path, path.relative_to(root).as_posix()


def venv_dir(envs_root: Path, key: str) -> Path:
    return envs_root / "venvs" / key
```

`check_paths` gains `project: Path` and refuses `script_outside_project` when the resolved script or cwd is not inside `project` (after the existing checks). `run_script` gains `python: Path` and spawns `str(python)` in place of `sys.executable`. **Do not** resolve `python`: a uv venv's `bin/python` is a symlink to the base interpreter, and resolving it would leave the venv.

- [ ] **Step 6: `env.py`**

```python
"""Project environments (Phase 8C): uv compiles requirements.in into pins,
builds one venv per project under the envs root, and installs the pins.
The worker never writes into a project: the app writes requirements.txt
and the log from what this module returns."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
from collections.abc import AsyncIterator
from pathlib import Path

from wocai.worker.runner import RequestRefused, _settled, _signal_group, venv_dir
from wocai.worker.schema import PINS_HEADER, SYNC_TIMEOUT_S, EnvSynced, EnvSyncResult, SyncMode

MARKER = ".wocai-synced"
PYTHON_VERSION = "3.12"
_locks: dict[str, asyncio.Lock] = {}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_marker(envs_root: Path, key: str) -> EnvSynced | None:
    marker = venv_dir(envs_root, key) / MARKER
    try:
        synced = EnvSynced.model_validate_json(marker.read_bytes())
    except (OSError, ValueError):
        return None
    # A new base interpreter makes every venv stale (G18).
    return synced if synced.python == PYTHON_VERSION else None


def forget(envs_root: Path, key: str) -> None:
    shutil.rmtree(venv_dir(envs_root, key), ignore_errors=True)


def uv_env() -> dict[str, str]:
    """An allowlist, like the script's (runner._child_env). UV_NO_CONFIG:
    a script can write ~/.config/uv/uv.toml in wocai-home. The concurrency
    caps keep uv's threads well under the worker's pids_limit (G27)."""
    parent = os.environ
    envs_root = Path(parent.get("WOCAI_ENVS_ROOT", "/data/envs"))
    env = {
        "PATH": parent.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": parent.get("HOME", "/tmp"),
        "LANG": parent.get("LANG", "C.UTF-8"),
        "UV_CACHE_DIR": str(envs_root / "cache"),
        "UV_LINK_MODE": "hardlink",
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "UV_NO_PROGRESS": "1",
        "NO_COLOR": "1",
        "UV_CONCURRENT_DOWNLOADS": "4",
        "UV_CONCURRENT_INSTALLS": "2",
        "UV_CONCURRENT_BUILDS": "1",
    }
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        if parent.get(name):
            env[name] = parent[name]
    if parent.get("WOCAI_UV_INDEX_URL"):
        env["UV_INDEX_URL"] = parent["WOCAI_UV_INDEX_URL"]
    if parent.get("WOCAI_UV_FIND_LINKS"):
        env["UV_FIND_LINKS"] = parent["WOCAI_UV_FIND_LINKS"]
        env["UV_NO_INDEX"] = "1"
    if parent.get("WOCAI_UV_OFFLINE") == "1":
        env["UV_OFFLINE"] = "1"
    return env


async def _uv(args: list[str], *, cwd: Path, out: list[str]) -> AsyncIterator[str]:
    """Run one uv command: yield its stderr lines as they come; collect its
    stdout into `out`. A cancel kills the process group at once (8B's rule
    for /run). Raises RuntimeError on a non-zero exit."""
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("uv is not installed in the worker image")
    proc = await asyncio.create_subprocess_exec(
        uv, *args, cwd=str(cwd), env=uv_env(), stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, start_new_session=True,
    )
    assert proc.stdout is not None and proc.stderr is not None
    reader = asyncio.create_task(proc.stdout.read())
    try:
        async for raw in proc.stderr:
            yield raw.decode("utf-8", "replace").rstrip("\n")
        out.append((await reader).decode("utf-8", "replace"))
        if await proc.wait() != 0:
            raise RuntimeError(f"uv {args[0]} {args[1] if len(args) > 1 else ''} exited with {proc.returncode}")
    except asyncio.CancelledError:
        _signal_group(proc, hard=True)
        await _settled(proc)
        reader.cancel()
        raise


async def sync(*, project: Path, key: str, envs_root: Path, python: Path, mode: SyncMode) -> AsyncIterator[str | EnvSyncResult]:
    """Yield log lines, then one EnvSyncResult. Raises RequestRefused before
    the first yield for a request it will not start (the route answers 400/409)."""
    lock = _locks.setdefault(key, asyncio.Lock())
    if lock.locked():
        raise RequestRefused("env_busy")
    folder = project / "environment"
    in_path, txt_path = folder / "requirements.in", folder / "requirements.txt"
    in_bytes = in_path.read_bytes() if in_path.is_file() else None
    txt_bytes = txt_path.read_bytes() if txt_path.is_file() else None
    in_sha = _sha(in_bytes) if in_bytes is not None else None
    current = txt_bytes is not None and in_sha is not None and txt_bytes.decode("utf-8", "replace").startswith(f"{PINS_HEADER}{in_sha}\n")
    if mode == "install":
        if txt_bytes is None:
            raise RequestRefused("pins_missing")
        if not current:
            raise RequestRefused("pins_stale")
    elif in_bytes is None:
        raise RequestRefused("pins_missing")
    async with lock:
        venv = venv_dir(envs_root, key)
        pins: str | None = txt_bytes.decode("utf-8") if (current and mode != "update") else None
        try:
            async with asyncio.timeout(SYNC_TIMEOUT_S):
                if pins is None:
                    out: list[str] = []
                    args = ["pip", "compile", "requirements.in", "--python", str(python), "--no-header"]
                    if mode == "update":
                        args.append("--upgrade")
                    async for line in _uv(args, cwd=folder, out=out):
                        yield line
                    pins = f"{PINS_HEADER}{in_sha}\n" + out[0]
                txt_sha = _sha(pins.encode("utf-8"))
                (venv / MARKER).unlink(missing_ok=True)
                if not (venv / "bin" / "python").exists():
                    shutil.rmtree(venv, ignore_errors=True)
                    async for line in _uv(["venv", str(venv), "--python", str(python)], cwd=folder, out=[]):
                        yield line
                pending = venv / ".pending-requirements.txt"
                pending.write_text(pins, encoding="utf-8")
                async for line in _uv(["pip", "sync", str(pending), "--python", str(venv / "bin" / "python")], cwd=folder, out=[]):
                    yield line
                pending.unlink(missing_ok=True)
                (venv / MARKER).write_text(EnvSynced(requirements_sha256=txt_sha, python=PYTHON_VERSION).model_dump_json())
        except (RuntimeError, OSError, TimeoutError) as exc:
            message = f"sync did not finish in {SYNC_TIMEOUT_S:.0f} s" if isinstance(exc, TimeoutError) else str(exc)
            yield message
            yield EnvSyncResult(status="failed", pins=None, in_sha256=in_sha, txt_sha256=None, error=message)
            return
        yield EnvSyncResult(status="ok", pins=pins, in_sha256=in_sha, txt_sha256=txt_sha, error=None)
```

Two points the implementer must keep:
- The marker is removed **before** the install and written **after** it, so an interrupted install reads "not built".
- `pip compile` runs with `cwd=environment/`, so a relative `-r other.txt` in the `.in` works (R10).

Check the real exit text of `uv pip compile` for a missing package in the test run and keep the assertion on the package name only.

- [ ] **Step 7: App — `_serve` and NDJSON**

Refactor `app.py`: move the cancel-on-disconnect logic of `_run` into one helper and use it for `/run` and `/env/sync`.

```python
async def _serve(receive, tasks: set[asyncio.Task], work) -> tuple[bool, object]:
    """Run `work` (a coroutine) until it ends or the client goes away.
    Returns (finished, result). A client that goes away cancels the work
    and waits for its kill path (8B: the app-wide set closes uvicorn's
    shutdown window)."""
    task = asyncio.create_task(work)
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    gone = asyncio.create_task(_disconnected(receive))
    try:
        done, _ = await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        await _stop(task, gone)
        raise
    if task in done:
        gone.cancel()
        return True, task.result()
    await _stop(task, gone)
    return False, None
```

`_run` becomes: read and validate the body; `project, key = check_project(...)`; `check_paths(..., project=project)`; `python = venv_dir(envs_root, key) / "bin" / "python"`; if `read_marker(envs_root, key) is None` → 400 `env_not_built`; then `finished, result = await _serve(receive, tasks, run_script(..., python=python))` and send the JSON when finished.

`/env/sync`: validate `SyncRequest`; `check_project`; create the generator; **pull the first item before the response starts**, inside `try/except RequestRefused` → 400, or 409 for `env_busy`. Then start the NDJSON response and pump the generator inside `_serve`:

```python
async def _ndjson_start(send) -> None:
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"application/x-ndjson")]})


async def _ndjson_line(send, payload: dict) -> None:
    data = json.dumps(payload, separators=(",", ":")).encode() + b"\n"
    await send({"type": "http.response.body", "body": data, "more_body": True})


async def _pump(send, first, rest) -> None:
    for item in (first,):
        await _emit(send, item)
    async for item in rest:
        await _emit(send, item)
    await send({"type": "http.response.body", "body": b"", "more_body": False})


async def _emit(send, item) -> None:
    if isinstance(item, EnvSyncResult):
        await _ndjson_line(send, {"result": item.model_dump()})
    else:
        await _ndjson_line(send, {"line": item})
```

Handle a generator that ends at its first item (a failed sync yields a line first, so this cannot happen; assert it with a clear `RuntimeError` if it does). `/env/state` answers `EnvStateAnswer(synced=read_marker(...))`; `/env/delete` calls `check_project(..., must_exist=False)` then `forget` and answers `{"ok": true}`. `create_app(*, projects_root, envs_root, python)`; the module docstring says "seven routes" in place of "four routes at most (8C adds three)".

- [ ] **Step 8: Entry point**

`__main__.py` reads `WOCAI_ENVS_ROOT` (default `/data/envs`) and `WOCAI_ENV_PYTHON` (default `/usr/local/bin/python3.12`) and passes both to `create_app`. `(envs_root / "venvs").mkdir(parents=True, exist_ok=True)` and the same for `cache` at startup.

- [ ] **Step 9: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_env.py tests/test_worker_app.py tests/test_worker_runner.py -q`
Expected: PASS.

**The whole suite is red from here to the end of Task 6.** `RunRequest.project_root` is required and `/run` needs a built venv, so every test that runs a script through the app fails until Task 3 passes `project_root` and Task 6 gives the run tests an environment. Tasks 2–5 run only their own test files; Task 6 Step 8 makes the whole suite green again. Say so in each task report.

- [ ] **Step 10: Commit**

```bash
git add backend/wocai/worker backend/tests/test_worker_env.py backend/tests/test_worker_app.py backend/tests/test_worker_runner.py backend/tests/worker_harness.py
git commit -m "8C: worker environment routes — uv compile, venv, sync, NDJSON log; scripts run in their project's venv"
```

---

### Task 3: WorkerClient — `project_root`, `env_state`, `sync`, `forget`

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/runtime/worker_client.py`, `backend/wocai/runtime/tools.py:410` (pass `project_root`)
- Test: `backend/tests/test_worker_client.py`

**Interfaces:**
- Consumes: Task 2's schema.
- Produces:

```python
class WorkerBusy(WorkerRefused): ...           # 409 env_busy

class WorkerClient:
    async def run(self, *, project_root: Path, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits) -> ScriptResult
    async def env_state(self, project_root: Path) -> EnvSynced | None
    async def sync(self, project_root: Path, *, mode: SyncMode, on_line: Callable[[str], Awaitable[None]]) -> EnvSyncResult
    async def forget(self, project_root: Path) -> None
```

Every method: 400 → `WorkerRefused(code)`; 409 → `WorkerBusy(code)`; anything else → `WorkerUnavailable`. `sync` has one total deadline `SYNC_TIMEOUT_S + _GRACE_S`, a cap of 16 KiB per line and 4 MiB over the whole answer, and requires exactly one final `result` frame.

- [ ] **Step 1: Write the failing tests**

Add to `test_worker_client.py` (the fake worker servers in that file already exist for the 8B tests; reuse their pattern — a tiny `asyncio.start_unix_server` that writes a canned HTTP answer):

```python
async def test_sync_streams_lines_in_order_then_returns_the_result(script_worker, tmp_path):
    project = tmp_path / "p"; (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("tinyprint\n")
    seen = []
    async def on_line(line): seen.append(line)
    result = await worker_client().sync(project, mode="sync", on_line=on_line)
    assert result.status == "ok" and "tinyprint==2.0" in result.pins
    assert seen


async def test_env_state_is_none_before_a_sync(script_worker, tmp_path):
    (tmp_path / "q").mkdir()
    assert await worker_client().env_state(tmp_path / "q") is None


async def test_forget_after_sync_leaves_no_state(script_worker, tmp_path):
    project = tmp_path / "f"; (project / "environment").mkdir(parents=True)
    (project / "environment" / "requirements.in").write_text("")
    async def ignore(_): pass
    await worker_client().sync(project, mode="sync", on_line=ignore)
    await worker_client().forget(project)
    assert await worker_client().env_state(project) is None


async def test_a_sync_answer_with_no_result_frame_is_unavailable(tmp_path):
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"x"}\n')
    with pytest.raises(WorkerUnavailable, match="no result"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_sync_line_over_the_cap_is_unavailable(tmp_path):
    sock = await fake_worker(tmp_path, chunked_body=b'{"line":"' + b"x" * 20_000 + b'"}\n')
    with pytest.raises(WorkerUnavailable, match="line too long"):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_409_is_worker_busy(tmp_path):
    sock = await fake_worker(tmp_path, status=409, body=b'{"error":"env_busy"}')
    with pytest.raises(WorkerBusy):
        await WorkerClient(socket=sock).sync(tmp_path, mode="sync", on_line=noop)


async def test_a_missing_socket_is_unavailable_for_every_method(tmp_path):
    client = WorkerClient(socket=tmp_path / "none.sock")
    with pytest.raises(WorkerUnavailable):
        await client.env_state(tmp_path)
    with pytest.raises(WorkerUnavailable):
        await client.forget(tmp_path)
```

`fake_worker(tmp_path, *, status=200, body=b"", chunked_body=None)` — extend the file's existing fake with a `Transfer-Encoding: chunked` answer when `chunked_body` is given. `noop` is `async def noop(_): pass`. Every existing `run(...)` call in the file passes `project_root=` and first calls `ready_venv(...)`.

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_client.py -q`
Expected: FAIL (`sync` does not exist).

- [ ] **Step 3: Implement**

Pull the shared part of `run()` into `_post(self, path, body: bytes, *, deadline, cap) -> tuple[int, bytes]` (the streaming read with the cap and `asyncio.timeout`) and `_raise_for(status, data)` (400 → `WorkerRefused`, 409 → `WorkerBusy`, not 200 → `WorkerUnavailable`). `run`, `env_state` and `forget` use them (`env_state`/`forget`: deadline 10 s, cap 64 KiB). `sync` reads with `response.aiter_lines()`:

```python
    async def sync(self, project_root: Path, *, mode: SyncMode, on_line) -> EnvSyncResult:
        body = SyncRequest(project_root=str(project_root), mode=mode).model_dump_json()
        deadline = SYNC_TIMEOUT_S + self._grace_s
        total = 0
        result: EnvSyncResult | None = None
        try:
            async with asyncio.timeout(deadline):
                async with httpx.AsyncClient(transport=self._transport(), timeout=self._timeout(deadline)) as client:
                    async with client.stream("POST", "http://worker/env/sync", content=body,
                                             headers={"content-type": "application/json"}) as response:
                        if response.status_code != 200:
                            self._raise_for(response.status_code, await response.aread())
                        async for line in response.aiter_lines():
                            total += len(line)
                            if len(line) > _LINE_CAP or total > _SYNC_ANSWER_CAP:
                                raise WorkerUnavailable("line too long" if len(line) > _LINE_CAP else "answer too large")
                            if not line.strip():
                                continue
                            frame = json.loads(line)
                            if "line" in frame:
                                await on_line(str(frame["line"]))
                            elif "result" in frame and result is None:
                                result = EnvSyncResult.model_validate(frame["result"])
                            else:
                                raise WorkerUnavailable("malformed answer")
        except (TimeoutError, httpx.ReadTimeout) as exc:
            raise WorkerUnavailable(f"no answer before the deadline ({deadline:.0f} s)") from exc
        except httpx.HTTPError as exc:
            raise WorkerUnavailable(f"{type(exc).__name__}: {exc}") from exc
        except (ValueError, ValidationError) as exc:
            raise WorkerUnavailable("malformed answer") from exc
        if result is None:
            raise WorkerUnavailable("no result frame in the answer")
        return result
```

`_LINE_CAP = 16_384`, `_SYNC_ANSWER_CAP = 4 * 1024 * 1024`. Update the module docstring (the client has four calls now). In `runtime/tools.py` `_tool_run_script`: `self._executor.run(project_root=self._scope.project_root, script=…, …)`.

- [ ] **Step 4: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_worker_client.py tests/test_worker_env.py tests/test_worker_app.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/wocai/runtime/worker_client.py backend/wocai/runtime/tools.py backend/tests/test_worker_client.py
git commit -m "8C: WorkerClient — project_root on run, env_state, a streamed sync with caps and one deadline, forget"
```

---

### Task 4: Store — the environment files, `kind`, kind-aware Outputs and tray

**Agent:** backend-developer.

**Files:**
- Modify: `backend/wocai/store/scaffold.py`, `store/mirror.py:43-59`, `store/watcher.py:36-55`, `store/store.py` (`apply` after `CreateProject` `:1095-1100`; `_output_view` `:448-478`; `_unplaced` `:488-533`; `_latest_run_id` `:1035`; a new `read_environment`), `store/runstate.py`, `store/commands/agents.py:518-525`, `store/commands/__init__.py`
- Create: `backend/wocai/store/commands/environment.py`
- Modify: `backend/wocai/assistant/tools.py:874-897` (`_assert_assistant_writable`)
- Modify: every `RunState(` construction in `backend/wocai/` and `backend/tests/` (add `kind="agent"`)
- Test: `test_scaffold.py`, `test_watcher.py`, `test_pin_output.py`, `test_read_model.py`, `test_run_store.py`, new `test_environment_store.py`, `test_assistant_authoring_tools.py`

**Interfaces:**
- Produces (`wocai.store.runstate`):

```python
RunKind = Literal["agent", "script"]
ScriptEnd = Literal["exit", "timeout", "killed", "cancelled", "infrastructure"]

class ScriptRecord(BaseModel):
    path: str                     # project-relative, under agents/<agent>/
    args: list[str]
    exit_code: int | None = None
    ended: ScriptEnd | None = None
    duration_s: float | None = None
    made: list[str] = Field(default_factory=list)   # run-folder files the script made

class RunState(BaseModel):
    run_id: str
    project: str
    agent: str
    kind: RunKind                 # required (R1)
    ...                           # the existing fields
    script: ScriptRecord | None = None   # set on kind == "script" only

SCRIPT_STREAM_FILES = frozenset({"stdout.txt", "stderr.txt"})
```

- Produces (`wocai.store.store.ProjectStore`):

```python
class EnvLogInfo(BaseModel):
    name: str                     # 20260927-101500-sync.log
    path: str                     # environment/logs/<name>
    mode: Literal["sync", "update", "install"]
    ok: bool

class EnvironmentFiles(BaseModel):
    in_sha256: str | None         # None: no requirements.in
    txt_sha256: str | None
    txt_in_sha256: str | None     # the hash named in requirements.txt's header, or None
    logs: list[EnvLogInfo]        # newest first

def read_environment(self, project_id: str) -> EnvironmentFiles
```

- Produces (commands): `WriteEnvironmentLog(project, name, text)`, `DeleteEnvironmentLog(project, name)`, both in `NEVER_UNDOABLE`; the name must match `^\d{8}-\d{6}(-\d+)?-(sync|update|install)\.log$`.
- Constants in `wocai.store.layout` (or `scaffold.py` if `layout.py` has no such group — keep one home): `ENV_DIR = "environment"`, `ENV_IN = "environment/requirements.in"`, `ENV_TXT = "environment/requirements.txt"`, `ENV_LOGS = "environment/logs"`, `DEFAULT_REQUIREMENTS = "numpy\npandas\nopenpyxl\npillow\npypdf\n"`.

- [ ] **Step 1: Write the failing tests**

`test_scaffold.py`:

```python
def test_a_new_project_has_the_default_requirements_in(tmp_path):
    scaffold_project(tmp_path / "p")
    assert (tmp_path / "p/environment/requirements.in").read_text() == "numpy\npandas\nopenpyxl\npillow\npypdf\n"
```

`test_environment_store.py`:

```python
"""The environment's files as the store reads them (Phase 8C)."""

import hashlib

from wocai.store.commands import Author, DeleteEnvironmentLog, WriteEnvironmentLog
from wocai.store.paths import PathError

USER = Author(kind="user", id="local")


async def test_read_environment_reports_hashes_header_and_logs(store, project):
    root = store.project_root(project)
    in_text = "tinyprint\n"
    (root / "environment/requirements.in").write_text(in_text)
    in_sha = hashlib.sha256(in_text.encode()).hexdigest()
    pins = f"# wocai: requirements.in sha256={in_sha}\ntinyprint==2.0\n"
    (root / "environment/requirements.txt").write_text(pins)
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log",
                                          text=f"# wocai: sync ok in={in_sha} txt=x\nline\n"), USER)
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101600-update.log",
                                          text="# wocai: update failed in=- txt=-\nboom\n"), USER)
    env = store.read_environment(project)
    assert env.in_sha256 == in_sha
    assert env.txt_sha256 == hashlib.sha256(pins.encode()).hexdigest()
    assert env.txt_in_sha256 == in_sha
    assert [(log.name, log.mode, log.ok) for log in env.logs] == [
        ("20260927-101600-update.log", "update", False), ("20260927-101500-sync.log", "sync", True)]


async def test_a_log_write_is_recorded_but_never_undoable(store, project):
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log", text="# wocai: sync ok in=- txt=-\n"), USER)
    entry = store.history(project).entries[-1]
    assert entry.never_undoable


async def test_a_log_name_outside_the_pattern_is_refused(store, project):
    for bad in ("../x.log", "notes.txt", "20260927-101500-sync.log/x"):
        with pytest.raises(PathError):
            await store.apply(WriteEnvironmentLog(project=project, name=bad, text=""), USER)


async def test_delete_environment_log_removes_it(store, project):
    await store.apply(WriteEnvironmentLog(project=project, name="20260927-101500-sync.log", text="# wocai: sync ok in=- txt=-\n"), USER)
    await store.apply(DeleteEnvironmentLog(project=project, name="20260927-101500-sync.log"), USER)
    assert store.read_environment(project).logs == []
```

(Use the fixtures the store tests already share — `store`, `project` — or add them to this file the way `test_run_store.py` builds them. Check the real name of the history reader: `store.history(...)` or `read_history`; use the one in `store.py`.)

`test_read_model.py`:

```python
async def test_outputs_ignore_a_newer_finished_script_run(store, project_with_agent):
    # an agent run finished with report.md, then a script run finished later and also wrote report.md
    ...  # build both runs with CreateRunFolder + WriteRunState(kind=...) + the file, as the other tests in this file do
    view = output_of(store.get_project(project), "report.md")
    assert view.resolved_path == f"agents/a/runs/{agent_run}/report.md"


async def test_the_tray_lists_the_latest_run_of_each_kind(store, project_with_agent):
    ...  # agent run leaves extra.txt undeclared; a later script run leaves made.txt
    unplaced = store.get_project(project).unplaced
    assert f"agents/a/runs/{agent_run}/extra.txt" in unplaced
    assert f"agents/a/runs/{script_run}/made.txt" in unplaced
    assert f"agents/a/runs/{script_run}/stdout.txt" not in unplaced
```

Write out the "…" set-up lines in full, copying the helper calls the existing tests in `test_read_model.py` use to create runs.

`test_pin_output.py`:

```python
async def test_a_pin_to_a_script_run_is_refused(store, project_with_agent):
    ...  # a finished script run whose folder holds report.md
    with pytest.raises(PathError, match="script run"):
        await store.apply(UpdateAgentSettings(project=project, agent="a", pin=Pin(name="report.md", run_id=script_run)), USER)
```

`test_run_store.py`:

```python
def test_a_run_json_without_kind_does_not_validate():
    with pytest.raises(ValidationError):
        RunState.model_validate({"run_id": "r", "project": "p", "agent": "a", "created_at": "2026-09-27T00:00:00Z"})
```

`test_watcher.py`:

```python
async def test_a_hand_edit_of_requirements_in_is_an_undoable_disk_edit(...):
    ...  # write environment/requirements.in on disk, run the reconcile the other watcher tests run
    assert entry.author.kind == "disk_edit" and not entry.never_undoable


async def test_a_new_environment_log_on_disk_is_not_a_history_entry(...):
    ...  # a file appears under environment/logs; reconcile; no new entry, but a refresh was signalled
```

`test_assistant_authoring_tools.py`:

```python
async def test_write_file_refuses_the_pins_and_the_logs(toolset):
    for path in ("environment/requirements.txt", "environment/logs/20260927-101500-sync.log"):
        result = await toolset.dispatch("write_file", {"path": path, "text": "x"})
        assert result.is_error and "Sync" in result.content


async def test_write_file_may_edit_requirements_in(toolset):
    result = await toolset.dispatch("write_file", {"path": "environment/requirements.in", "text": "tinyprint\n"})
    assert not result.is_error
```

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_scaffold.py tests/test_environment_store.py tests/test_read_model.py tests/test_pin_output.py tests/test_run_store.py tests/test_watcher.py tests/test_assistant_authoring_tools.py -q`
Expected: FAIL.

- [ ] **Step 3: `runstate.py`**

Add `RunKind`, `ScriptEnd`, `ScriptRecord`, `SCRIPT_STREAM_FILES` as in Interfaces. `RunState.kind: RunKind` goes right after `agent`, with the docstring: "`agent`: a run of the agent's workflow. `script`: one script run with no model (Phase 8C). Required: an old run.json without it does not validate (R1, no legacy)." `script: ScriptRecord | None = None` goes after `script_limits`. Add `SCRIPT_STREAM_FILES` to the docstring of `RUNTIME_OWNED` as "the runtime also writes these two in a script run"; do **not** add them to `RUNTIME_OWNED` (an agent may write a file named `stdout.txt` in its own run folder).

Then add `kind="agent"` to every `RunState(` in `backend/wocai/runtime/runs.py` and in the tests. Run: `grep -rn "RunState(" backend/wocai backend/tests` and fix each hit.

- [ ] **Step 4: Scaffold, mirror, surface, watcher**

`scaffold_project`: add `"environment"` to the folders and:

```python
    if not confined.exists(project_root, ENV_IN):
        confined.write_text(project_root, ENV_IN, DEFAULT_REQUIREMENTS)
```

(use the `confined` write helper the module already has for `canvas.json`'s folder; if `confined` has no text writer, write through the same primitive `write_canvas` uses).

`store.apply`, after `CreateProject`: next to the mirror refresh of `canvas.json`, `self._mirror(project).refresh(ENV_IN)` (use the same call the `canvas.json` line uses).

`mirror.on_surface`: `environment/requirements.in` and `environment/requirements.txt` are on the surface; nothing under `environment/logs/` is.

`watcher._relevant`: a file added or deleted under `environment/logs/` signals a refresh (the same branch `runs/` uses), never a history entry.

- [ ] **Step 5: `read_environment` and the log commands**

`store.py`: `read_environment` reads with `confined`, hashes raw bytes (`hashlib.sha256(data).hexdigest()`, the same as `FileContent.sha`), reads the header with `PINS_HEADER` from `wocai.worker.schema`, and parses each log's first line `# wocai: <mode> <ok|failed> …`. A log whose first line does not parse is listed with `ok=False` and the mode from its name.

`commands/environment.py`:

```python
"""Environment logs (Phase 8C): records of what a sync did, like run files —
logged, never undoable, deleted explicitly (SPEC §7)."""

LOG_NAME = re.compile(r"^\d{8}-\d{6}(-\d+)?-(sync|update|install)\.log$")


class WriteEnvironmentLog(Command):
    project: str
    name: str
    text: str


class DeleteEnvironmentLog(Command):
    project: str
    name: str


def _log_path(name: str) -> str:
    if not LOG_NAME.match(name):
        raise PathError("invalid_name", f"{name!r} is not an environment log name")
    return f"{ENV_LOGS}/{name}"


def _write_environment_log(tx: Tx, cmd: WriteEnvironmentLog) -> CommandResult:
    relpath = _log_path(cmd.name)
    resolve_in_project(tx.root, relpath)
    if confined.exists(tx.root, relpath):
        raise PathError("name_conflict", f"{relpath} already exists")
    tx.mkdir(ENV_LOGS)
    tx.write_text(relpath, cmd.text)
    return CommandResult(changed_paths=[relpath])


def _delete_environment_log(tx: Tx, cmd: DeleteEnvironmentLog) -> CommandResult:
    relpath = _log_path(cmd.name)
    resolve_in_project(tx.root, relpath)
    if not confined.is_file(tx.root, relpath):
        raise PathError("not_found", f"No log {cmd.name!r}")
    tx.delete(relpath)
    return CommandResult(changed_paths=[relpath])


FILE_HANDLERS[WriteEnvironmentLog] = _write_environment_log
FILE_HANDLERS[DeleteEnvironmentLog] = _delete_environment_log
```

(Check the real `Tx` names for "make a folder if missing" and "delete a file" in `tx.py` and use them.) Import the module in `commands/__init__.py` and export both classes. In `store.py`: `NEVER_UNDOABLE = frozenset({CreateRunFolder, DeleteRun, WriteEnvironmentLog, DeleteEnvironmentLog})`.

- [ ] **Step 6: Kind-aware Outputs, pins and tray**

`_output_view`: `succeeded` keeps only `state.kind == "agent"`. The pinned branch is unchanged (a pin can never name a script run, see below).

`commands/agents.py`, in the pin branch after the file check:

```python
            state = read_run_state(tx.root, cmd.agent, pin.run_id)
            if state is not None and state.kind == "script":
                raise PathError("invalid_name", f"Run {pin.run_id!r} is a script run; an Output can pin only an agent run")
```

Use the helper `commands/runs.py` or `store.py` already has to read one `run.json`; if the only reader is on `ProjectStore`, add a small `read_run_state(root, agent, run_id) -> RunState | None` in `commands/runs.py` that `store.py` then also uses (one reader).

`_unplaced`: replace `_latest_run_id` with `_latest_run_ids(root, slug, runs) -> list[str]`: the newest run folder of each kind, where the kind comes from the run index (`runs[slug][id].kind`); a folder whose `run.json` is not written yet counts as the newest of kind `agent` if it is the newest folder of all (the agent run that is just starting — the reason `_latest_run_id` used names only). For a script run, exclude `SCRIPT_STREAM_FILES` too. Delete `_latest_run_id` if nothing else uses it.

- [ ] **Step 7: The Assistant's write guard**

In `_assert_assistant_writable`, refuse `environment/requirements.txt` and anything under `environment/logs/` with: "`{path}` is written by Sync. Edit `environment/requirements.in`, then call sync_environment."

- [ ] **Step 8: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: every test passes except the ones that run a script through the app (see Task 2 Step 9) — list them in the task report. Every test must still **collect** without errors. Any other failure is fixed here.

- [ ] **Step 9: The old projects (R1) — ask the user first**

The volume holds projects whose `run.json` files have no `kind`. Show the user this list and wait for a yes:

```bash
docker exec wocai sh -c 'ls /data/projects; for f in /data/projects/*/agents/*/runs/*/run.json; do echo "$f"; done'
```

On the user's yes: delete `exit-8a` and `exit-8b` through the API (the store's delete path, so history and the watcher agree):

```bash
curl -s -X DELETE -H 'Origin: http://localhost:8700' http://localhost:8700/api/projects/exit-8a
curl -s -X DELETE -H 'Origin: http://localhost:8700' http://localhost:8700/api/projects/exit-8b
```

and add `"kind": "agent"` to each `run.json` of the project `test` with one command in the app container (a one-time data fix, not code):

```bash
docker exec wocai python -c "
import json, pathlib
for p in pathlib.Path('/data/projects/test').glob('agents/*/runs/*/run.json'):
    d = json.loads(p.read_text()); d.setdefault('kind', 'agent'); p.write_text(json.dumps(d, indent=2) + '\n'); print(p)
"
```

Do the same for the development projects folder `./projects` if it holds projects with runs (ask again). Record in the task report what was deleted and fixed.

- [ ] **Step 10: Commit**

```bash
git add backend
git commit -m "8C: store — environment files and logs, RunState.kind (required) and ScriptRecord, kind-aware Outputs, pins and tray"
```

---

### Task 5: EnvironmentManager

**Agent:** agent-runtime-specialist.

**Files:**
- Create: `backend/wocai/runtime/environment.py`, `backend/tests/test_environment_manager.py`
- Modify: `backend/tests/conftest.py` or a new `backend/tests/env_helpers.py` (the `ready_env` helper)

**Interfaces:**
- Consumes: `WorkerClient.env_state/sync/forget` (Task 3); `ProjectStore.read_environment`, `WriteEnvironmentLog`, `WriteFile` (Task 4); `ConfigStore.redactor()`.
- Produces:

```python
EnvState = Literal["missing", "stale", "not_built", "failed", "syncing", "ready"]

class EnvironmentView(BaseModel):
    project: str
    state: EnvState
    live: SyncMode | None             # the mode of the sync now running, if any
    in_path: str                      # "environment/requirements.in"
    txt_path: str
    last_failed_log: str | None       # path of the newest log, when it records a failure
    logs: list[EnvLogInfo]

class SyncOutcome(BaseModel):
    view: EnvironmentView
    log_path: str
    log_tail: str                     # the last 4,000 characters
    pins_diff: str                    # "added a==1; removed b; changed c 1.0→2.0" or "no change"
    ok: bool

class EnvironmentManager:
    def __init__(self, *, store: ProjectStore, worker: WorkerClient, config: ConfigStore,
                 busy: Callable[[str], str | None], emit_view=None, emit_line=None) -> None
    async def view(self, project: str) -> EnvironmentView
    def live_mode(self, project: str) -> SyncMode | None          # synchronous
    def start_sync(self, project: str, *, update: bool, author: Author) -> asyncio.Task[SyncOutcome]
    async def sync(self, project: str, *, update: bool, author: Author) -> SyncOutcome
    async def ensure_ready(self, project: str) -> None             # for run starts (R7)
    async def forget(self, project_root: Path) -> None            # best effort
    async def wait_idle(self, project: str) -> None               # tests and project delete
```

`emit_view(project, view)` and `emit_line(project, line)` are async callables (the WebSocket emit, Task 7). Errors: `PathError("environment_busy", …)` when a run or a sync holds the project; `PathError("environment_not_ready", …)` from `ensure_ready`; `PathError("worker_unavailable", …)` when the worker cannot answer `view`.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_environment_manager.py` (the fixture `env` builds a real `ProjectStore` on `tmp_path`, a `WorkerClient` on the session worker, a `ConfigStore` on `tmp_path/"config"`, and `busy=lambda p: None` unless a test replaces it; `project` is a created project with the default `.in`):

```python
async def test_a_new_project_is_stale_then_ready_after_sync(env, project):
    assert (await env.view(project)).state == "stale"
    outcome = await env.sync(project, update=False, author=USER)
    assert outcome.ok and outcome.view.state == "ready"
    assert "added numpy==1.0" in outcome.pins_diff
    assert store.read_file(project, "environment/requirements.txt").text.startswith("# wocai: requirements.in sha256=")


async def test_missing_in_is_missing_and_sync_writes_the_default(env, project):
    delete_file(project, "environment/requirements.in")
    assert (await env.view(project)).state == "missing"
    await env.sync(project, update=False, author=USER)
    assert store.read_file(project, "environment/requirements.in").text == DEFAULT_REQUIREMENTS


async def test_the_pins_write_is_undoable_and_the_log_is_a_record(env, project):
    outcome = await env.sync(project, update=False, author=USER)
    entries = store.history(project).entries
    pins = next(e for e in entries if "environment/requirements.txt" in e.paths)
    log = next(e for e in entries if outcome.log_path in e.paths)
    assert not pins.never_undoable and log.never_undoable


async def test_an_edit_of_the_in_file_makes_it_stale(env, project):
    await env.sync(project, update=False, author=USER)
    write(project, "environment/requirements.in", "tinyprint\n")
    assert (await env.view(project)).state == "stale"


async def test_a_hand_edit_of_the_pins_is_not_built_and_a_deleted_one_is_stale(env, project):
    await env.sync(project, update=False, author=USER)
    text = store.read_file(project, "environment/requirements.txt").text
    write(project, "environment/requirements.txt", text + "# note\n")
    assert (await env.view(project)).state == "not_built"
    delete_file(project, "environment/requirements.txt")
    assert (await env.view(project)).state == "stale"


async def test_a_failed_sync_reads_failed_and_names_its_log(env, project):
    write(project, "environment/requirements.in", "no-such-package-xyz\n")
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok
    view = await env.view(project)
    assert view.state == "failed" and view.last_failed_log == outcome.log_path
    assert "no-such-package-xyz" in outcome.log_tail


async def test_a_failed_update_that_left_a_working_venv_reads_ready(env, project):
    write(project, "environment/requirements.in", "tinyprint\n")
    await env.sync(project, update=False, author=USER)
    # an Update that fails before it touches the venv: point find-links nowhere is not possible
    # per call, so make the .in unresolvable and restore it after the failed Update
    ...  # write a bad .in, Update (fails), write the good .in back → pins current, venv built
    assert (await env.view(project)).state == "ready"


async def test_the_in_file_changed_during_a_sync_leaves_the_state_stale(env, project, monkeypatch):
    # Review Focus 1: the pins name the .in the worker read.
    first_line = asyncio.Event()
    async def edit_on_first_line(project_id, line):
        if not first_line.is_set():
            first_line.set()
            write(project, "environment/requirements.in", "tinyprint\n")
    env._emit_line = edit_on_first_line
    await env.sync(project, update=False, author=USER)
    assert (await env.view(project)).state == "stale"


async def test_sync_is_refused_while_a_run_is_live(env, project):
    env._busy = lambda p: "a/20260927-101500"
    with pytest.raises(PathError, match="environment_busy|in progress"):
        await env.sync(project, update=False, author=USER)


async def test_two_run_starts_join_one_install(env, project, spy_worker):
    await env.sync(project, update=False, author=USER)
    await env.forget(store.project_root(project))
    assert (await env.view(project)).state == "not_built"
    await asyncio.gather(env.ensure_ready(project), env.ensure_ready(project))
    assert spy_worker.sync_calls == 1
    assert (await env.view(project)).state == "ready"


async def test_ensure_ready_refuses_stale_missing_failed_and_a_user_sync(env, project):
    with pytest.raises(PathError, match="press Sync"):
        await env.ensure_ready(project)                       # stale (new project)
    task = env.start_sync(project, update=False, author=USER)
    with pytest.raises(PathError, match="sync is running"):
        await env.ensure_ready(project)
    await task


async def test_a_worker_that_dies_during_a_sync_ends_it_failed_and_frees_the_slot(env, project, dead_worker_client):
    # Review Focus 3.
    env._worker = dead_worker_client
    outcome = await env.sync(project, update=False, author=USER)
    assert not outcome.ok and "script worker unavailable" in outcome.log_tail
    assert env.live_mode(project) is None


async def test_log_lines_are_redacted(env, project, config_with_key):
    ...  # a configured key "sk-test-0123456789abcdef" is in the .in as a comment; uv echoes nothing
    #     of comments, so instead feed a line through the emit path: call env._line(project, "sk-…", buffer)
    #     and assert the stored and emitted text says [redacted]
```

Fill the `...` bodies in full when you write the file; each names its set-up. `spy_worker` wraps the real client and counts `sync` calls. `dead_worker_client` is a `WorkerClient(socket=tmp_path/"none.sock")`.

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_environment_manager.py -q`
Expected: FAIL (module missing).

- [ ] **Step 3: Implement `runtime/environment.py`**

Key parts (write the rest in the same style):

```python
class EnvironmentManager:
    def __init__(self, *, store, worker, config, busy, emit_view=None, emit_line=None) -> None:
        self._store, self._worker, self._config = store, worker, config
        self._busy = busy
        self._emit_view, self._emit_line = emit_view, emit_line
        # One slot per project, set synchronously (no await between the
        # check and the claim), so two Sync presses cannot both start.
        self._live: dict[str, tuple[SyncMode, asyncio.Task[SyncOutcome]]] = {}

    def live_mode(self, project: str) -> SyncMode | None:
        slot = self._live.get(project)
        return slot[0] if slot else None

    async def view(self, project: str) -> EnvironmentView:
        files = self._store.read_environment(project)
        failed_log = files.logs[0].path if files.logs and not files.logs[0].ok else None
        state: EnvState
        if self.live_mode(project) is not None:
            state = "syncing"
        elif files.in_sha256 is None:
            state = "missing"
        elif files.txt_in_sha256 != files.in_sha256:
            state = "failed" if failed_log else "stale"
        else:
            synced = await self._state_of(project)
            if synced is None or synced.requirements_sha256 != files.txt_sha256:
                state = "failed" if failed_log else "not_built"
            else:
                state = "ready"
        return EnvironmentView(project=project, state=state, live=self.live_mode(project),
                               in_path=ENV_IN, txt_path=ENV_TXT,
                               last_failed_log=failed_log if state == "failed" else None,
                               logs=files.logs)

    def start_sync(self, project: str, *, update: bool, author: Author) -> asyncio.Task[SyncOutcome]:
        self._claim(project)                       # raises environment_busy
        mode: SyncMode = "update" if update else "sync"
        task = asyncio.create_task(self._run(project, mode, author))
        self._live[project] = (mode, task)
        task.add_done_callback(lambda _: self._live.pop(project, None))
        return task

    def _claim(self, project: str) -> None:
        if project in self._live:
            raise PathError("environment_busy", "A sync is already running in this project.")
        run = self._busy(project)
        if run:
            raise PathError("environment_busy", f"Run {run} is in progress. Sync when it has ended.")

    async def ensure_ready(self, project: str) -> None:
        slot = self._live.get(project)
        if slot is not None:
            mode, task = slot
            if mode != "install":
                raise PathError("environment_not_ready", "A sync is running in this project. Start the run when it has ended.")
            await asyncio.shield(task)             # R7: join the install
        view = await self.view(project)
        if view.state == "ready":
            return
        if view.state == "not_built":
            if project not in self._live:
                task = asyncio.create_task(self._run(project, "install", SYSTEM_AUTHOR))
                self._live[project] = ("install", task)
                task.add_done_callback(lambda _: self._live.pop(project, None))
            outcome = await asyncio.shield(self._live[project][1]) if project in self._live else None
            if outcome is not None and not outcome.ok:
                raise PathError("environment_not_ready", f"Installing the environment failed. Read {outcome.log_path}, then press Sync.")
            return
        where = f" The last sync failed: read {view.last_failed_log}." if view.last_failed_log else ""
        raise PathError("environment_not_ready",
                        f"The environment is not synced — press Sync (Environment panel).{where}")
```

`_run(project, mode, author)`:
1. `await self._notify(project)` (state `syncing`).
2. If `mode != "install"` and the `.in` is missing: `WriteFile(ENV_IN, DEFAULT_REQUIREMENTS)` as `author`.
3. `redact = self._config.redactor()`; `buffer: list[str] = []`; for each line: `line = redact(line)`, append, `await self._emit_line(project, line)`.
4. `result = await self._worker.sync(root, mode=mode, on_line=…)`; on `WorkerUnavailable` / `WorkerRefused` / `WorkerBusy`: a failed result with the message `script worker unavailable: …` (or `refused (<code>)`, or `busy`) appended to the buffer.
5. If ok and the pins differ from the file on disk: `WriteFile(ENV_TXT, result.pins)` as `author` (the pins are not redacted: their hash must match).
6. `name = f"{stamp}-{mode}.log"` (UTC `%Y%m%d-%H%M%S`, add `-2`, `-3` … if the name exists); text = `f"# wocai: {mode} {'ok' if ok else 'failed'} in={in_sha or '-'} txt={txt_sha or '-'}\n" + "\n".join(buffer) + "\n"`; `WriteEnvironmentLog` as `author`.
7. `pins_diff(old_text, new_text)`: parse `name==version` lines (skip comments and `# via` lines, lower-case names) and build the one-line diff.
8. `await self._notify(project)`; return the `SyncOutcome` (`log_tail = text[-4000:]`).

`SYSTEM_AUTHOR = Author(kind="agent_run", id="environment-install")` — an auto-install writes only a log (the pins are unchanged), and a record needs a non-undoable author. Check `Author`'s `id` rules; use a valid id.

`_state_of(project)` wraps `self._worker.env_state(root)` and turns `WorkerUnavailable` into `PathError("worker_unavailable", "The script worker is not available.")`.

`forget(project_root)`: `try: await self._worker.forget(project_root) except (WorkerUnavailable, WorkerRefused): log.warning(...)`.

`wait_idle(project)`: await the slot's task if any.

- [ ] **Step 4: The `ready_env` test helper**

`backend/tests/env_helpers.py`:

```python
async def ready_env(store, project: str) -> None:
    """Sync a test project's environment against the local wheels, so a run
    can start (Phase 8C). The default requirements.in resolves offline."""
    from wocai.runtime.environment import EnvironmentManager
    from wocai.store.commands import Author
    from wocai.store.config import ConfigStore
    from tests.worker_harness import worker_client
    manager = EnvironmentManager(store=store, worker=worker_client(),
                                 config=ConfigStore(store.root.parent / "config"), busy=lambda p: None)
    outcome = await manager.sync(project, update=False, author=Author(kind="user", id="local"))
    assert outcome.ok, outcome.log_tail
```

(Use the real `ConfigStore` constructor and the real attribute for the store's projects root.)

- [ ] **Step 5: Run the tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_environment_manager.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add backend/wocai/runtime/environment.py backend/tests/test_environment_manager.py backend/tests/env_helpers.py
git commit -m "8C: EnvironmentManager — derived state, Sync/Update, install joined by run starts, redacted logs as records"
```

---

### Task 6: RunManager — the environment check, script runs, the venv for agents

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/runtime/runs.py`, `runtime/report.py`, `runtime/scope.py`, `runtime/tools.py`, `backend/wocai/main.py` (construction and the watcher's attribution), `backend/wocai/assistant/tools.py:436-456` (`snapshot` uses the latest **agent** run)
- Create: `backend/tests/test_script_runs.py`
- Modify: every test that starts a run (`grep -rln "\.start(\|start_run\|RunManager(" backend/tests`) — add `await ready_env(store, project)` after the project is made, and pass `environments=` to every `RunManager(`

**Interfaces:**
- Consumes: `EnvironmentManager.ensure_ready`, `live_mode` (Task 5); `RunState.kind`, `ScriptRecord` (Task 4); `WorkerClient.run(project_root=…)` (Task 3).
- Produces:

```python
class RunManager:
    def __init__(self, *, store, config, models, executor: WorkerClient, environments: EnvironmentManager, emit=None)
    def busy(self, project: str) -> str | None                     # any live or starting run, any kind
    def active_run_for(self, project: str, agent: str) -> str | None       # agent runs only
    def live_script_run_for(self, project: str, agent: str) -> str | None
    async def start_script(self, project: str, agent: str, path: str, args: list[str], requested_by: Author) -> RunState
```

Report helpers in `runtime/report.py`: `script_header(*, run_id, agent, path, created_at) -> str` (`# Script run <run_id> — <agent>` then `- Script: <path>` and `- Started: <created_at>`), `script_section(*, when, command, exit_code, ended, duration_s, made) -> str` (`## Script — <when>` then one bullet each; `made` as a list or "none").

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_script_runs.py` (fixtures as in `test_run_manager.py`: a store, a project with agent `a`, `await ready_env(store, project)`, a `RunManager` with the session worker):

```python
async def test_a_script_run_makes_a_complete_run_folder(runs, store, project):
    write(project, "agents/a/workspace/hello.py",
          "import pathlib, sys\nprint('hi', *sys.argv[1:])\npathlib.Path('made.txt').write_text('x')\n")
    state = await runs.start_script(project, "a", "agents/a/workspace/hello.py", ["x y"], USER)
    state = await runs.wait(project, "a", state.run_id, timeout_s=60)
    assert state.kind == "script" and state.status == "finished"
    assert state.script.exit_code == 0 and state.script.ended == "exit"
    assert state.script.made == ["made.txt"]
    folder = f"agents/a/runs/{state.run_id}"
    assert store.read_file(project, f"{folder}/stdout.txt").text == "hi x y\n"
    report = store.read_file(project, f"{folder}/run-report.md").text
    assert "## Script — " in report and "exit code 0" in report


async def test_a_crashing_script_is_a_failed_but_complete_record(runs, store, project):
    write(project, "agents/a/workspace/crash.py", "raise SystemExit('boom')\n")
    state = await runs.wait(project, "a", (await runs.start_script(project, "a", "agents/a/workspace/crash.py", [], USER)).run_id, 60)
    assert state.status == "failed" and state.script.exit_code == 1
    assert "boom" in store.read_file(project, f"agents/a/runs/{state.run_id}/stderr.txt").text


async def test_a_script_run_and_an_agent_run_of_one_agent_run_together(runs, project, slow_fake_llm):
    agent_run = await runs.start(project, "a", USER)
    script_run = await runs.start_script(project, "a", "agents/a/workspace/hello.py", [], USER)
    assert runs.active_run_for(project, "a") == agent_run.run_id
    assert runs.live_script_run_for(project, "a") in (script_run.run_id, None)


async def test_resume_refuses_a_script_run(runs, project):
    ...  # a failed script run
    with pytest.raises(PathError, match="script run"):
        await runs.resume(project, "a", run_id, USER)


async def test_a_run_refuses_to_start_on_a_stale_environment(runs, store, project):
    write(project, "environment/requirements.in", "tinyprint\n")
    with pytest.raises(PathError, match="press Sync"):
        await runs.start(project, "a", USER)
    assert store.list_runs(project, "a") == []           # no folder left behind


async def test_a_run_refuses_to_start_during_a_user_sync(runs, envs, project):
    task = envs.start_sync(project, update=False, author=USER)
    with pytest.raises(PathError, match="sync is running"):
        await runs.start(project, "a", USER)
    await task


async def test_a_not_built_environment_installs_then_the_run_starts(runs, envs, store, project):
    await envs.forget(store.project_root(project))
    state = await runs.start(project, "a", USER)
    assert state.status == "running"
    assert any(log.mode == "install" for log in store.read_environment(project).logs)


async def test_a_script_outside_the_agent_folder_is_refused(runs, project):
    with pytest.raises(PathError):
        await runs.start_script(project, "a", "files/x.py", [], USER)


async def test_a_script_run_whose_worker_is_down_fails_as_infrastructure(runs_with_dead_worker, project):
    ...  # the environment check passes through a stub EnvironmentManager whose ensure_ready returns
    assert state.status == "failed" and state.script.ended == "infrastructure"
```

`test_run_manager.py` / `test_phase2_integration.py`: the crashing-script self-recovery test still passes — its script now runs in the venv (proof that agent scripts use it: add one assertion that `sys.prefix` printed by a script contains `/venvs/`).

`test_agent_scope.py`:

```python
def test_an_agent_may_read_the_pins(scope):
    assert scope.resolve_read("environment/requirements.txt")
    with pytest.raises(PathError):
        scope.resolve_read("environment/requirements.in")
```

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_script_runs.py -q`
Expected: FAIL.

- [ ] **Step 3: Kind-aware keys**

In `RunManager.__init__` add `self._environments = environments` and `self._kinds: dict[str, RunKind] = {}` (key → kind, set in `_spawn` and `_spawn_script`, popped with `_tasks`). Then:

```python
    def active_run_for(self, project, agent):
        prefix = f"{project}/{agent}/"
        return next((key.split("/")[2] for key in self._tasks
                     if key.startswith(prefix) and self._kinds.get(key) == "agent"), None)

    def live_script_run_for(self, project, agent):
        prefix = f"{project}/{agent}/"
        return next((key.split("/")[2] for key in self._tasks
                     if key.startswith(prefix) and self._kinds.get(key) == "script"), None)

    def busy(self, project):
        live = next(iter(self.live_run_ids(project)), None)
        if live:
            return live
        return next((f"{key.split('/', 1)[1]} (starting)" for key in self._starting
                     if key.startswith(f"{project}/")), None)
```

`assert_no_live_run(project, agent)` uses `busy`-like logic for the agent: any kind. `live_run_ids` is unchanged (both kinds).

`main.py`: `live_run_for=lambda project, agent: runs.active_run_for(project, agent) or runs.live_script_run_for(project, agent)` for the watcher's attribution.

- [ ] **Step 4: The environment check**

`start`: first line `await self._environments.ensure_ready(project)`, then `_preflight`. `_preflight` refuses when `self._environments.live_mode(project) in ("sync", "update")` with `PathError("environment_not_ready", "A sync is running in this project. …")` — synchronous, before the claim. `resume`: the same two checks; and after the read, `if state.kind == "script": raise PathError("name_conflict", f"Run {run_id} is a script run. Start a new script run instead.")`.

- [ ] **Step 5: `start_script`**

```python
    async def start_script(self, project, agent, path, args, requested_by):
        if not (path.startswith(f"agents/{agent}/") and path.endswith(".py")):
            raise PathError("invalid_name", f"{path} is not a script of agent {agent!r} (a .py file under agents/{agent}/).")
        script = self._store.resolve_file(project, path)          # use the store's existing resolver; not_found if absent
        await self._environments.ensure_ready(project)
        self._refuse_while_stopping()
        if self._environments.live_mode(project) in ("sync", "update"):
            raise PathError("environment_not_ready", "A sync is running in this project. Start the run when it has ended.")
        run_id = self._mint_run_id(project, agent)
        author = _runtime_author(run_id)
        defaults = self._config.app_settings().defaults
        limits = ScriptLimits(timeout_s=defaults.script_timeout_s, memory_cap_mb=defaults.script_memory_cap_mb,
                              output_cap_bytes=defaults.script_output_cap_bytes)
        state = RunState(run_id=run_id, project=project, agent=agent, kind="script", status="running",
                         created_at=_now(), script_limits=limits, script=ScriptRecord(path=path, args=list(args)))
        await self._store.apply(CreateRunFolder(project=project, agent=agent, run_id=run_id), author)
        await self._append(project, agent, run_id, RUN_REPORT_FILE,
                           script_header(run_id=run_id, agent=agent, path=path, created_at=state.created_at), author)
        await self._persist(state, author)
        self._spawn_script(state, script, author)
        return state
```

`_spawn_script` follows `_spawn`'s supervisor (cancel → `cancelled` with `ended="cancelled"`; the last-line-of-defence arm; the workspace reconcile in `finally`; pop `_tasks`, `_inner`, `_kinds`). `_drive_script`:

```python
    async def _drive_script(self, state, script: Path, author):
        await self._notify(state)
        redact = self._config.redactor()
        root = self._store.project_root(state.project)
        folder = run_dir(state.agent, state.run_id)
        try:
            result = await self._executor.run(project_root=root, script=script, cwd=root / folder,
                                              args=state.script.args, limits=state.script_limits)
        except (WorkerUnavailable, WorkerRefused) as exc:
            state.script.ended = "infrastructure"
            reason = redact(f"script worker unavailable ({self._executor.socket}): {exc}") \
                if isinstance(exc, WorkerUnavailable) else f"script worker refused ({exc.code})"
            await self._write_script_section(state, author)
            await self._finish(state, "failed", reason, author)
            return
        await self._append(state.project, state.agent, state.run_id, "stdout.txt", redact(result.stdout), author)
        await self._append(state.project, state.agent, state.run_id, "stderr.txt", redact(result.stderr), author)
        state.script.exit_code = result.exit_code
        state.script.duration_s = result.duration_s
        state.script.ended = "timeout" if result.timed_out else "killed" if result.killed and result.exit_code is None else "exit"
        state.script.made = sorted(
            name for name, what in self._store.list_dir_entries(state.project, folder)   # the store's listing
            if what == "file" and name not in RUNTIME_OWNED and name not in SCRIPT_STREAM_FILES)
        await self._write_script_section(state, author)
        if result.exit_code == 0 and state.script.ended == "exit":
            await self._finish(state, "finished", None, author)
        else:
            why = {"timeout": f"timed out after {state.script_limits.timeout_s:.0f} s",
                   "killed": "killed"}.get(state.script.ended, f"exit code {result.exit_code}")
            await self._finish(state, "failed", why, author)
```

Split the truncation note off before redacting, as `runtime/tools.py` `_stream` does (8B final review) — reuse that helper; do not copy it. `_finish` for a script run with `status == "cancelled"` sets `state.script.ended = "cancelled"` and writes the script section (it has no stages). Use the real store listing method (`list_dir` returns names only; if kinds are needed use `confined.listdir` through a store method that exists, or add `ProjectStore.list_run_files(project, agent, run_id) -> list[str]` — files only).

- [ ] **Step 6: The agent side**

`AgentScope`: add `resolve_in_project(self.project_root, "environment/requirements.txt")` to `self._granted`, and name it in `readable_roots()` ("the project's installed packages: environment/requirements.txt"). `AgentToolset` already passes `project_root` (Task 3). `snapshot()` in `assistant/tools.py`: the latest run with `kind == "agent"`, plus `latest_script_run` (id and status) when one exists.

- [ ] **Step 7: Every run test gets an environment**

Add `environments=` to every `RunManager(` in `backend/tests` and `backend/wocai/main.py` (in `main.py`: `environments = EnvironmentManager(store=store, worker=executor, config=config, busy=lambda project: runs.busy(project), emit_view=…, emit_line=…)` built **before** `runs`; the lambda binds `runs` late). Add `await ready_env(store, project)` to each test fixture that creates a project and starts runs. Prefer one change in a shared fixture over many per-test lines.

- [ ] **Step 8: Run all backend tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add backend
git commit -m "8C: RunManager — environment check at every start, script runs beside agent runs, agents run scripts in the venv"
```

---

### Task 7: API — environment routes, script-run route, events, errors, project lifecycle

**Agent:** backend-developer.

**Files:**
- Create: `backend/wocai/api/environment.py`, `backend/tests/test_environment_api.py`
- Modify: `backend/wocai/api/runs.py`, `api/projects.py`, `api/__init__.py`, `api/schema.py:26-63`, `backend/wocai/main.py:45-78` and `:145-160`, `backend/openapi.json`
- Test: `test_run_api.py`, `test_project_lifecycle.py`, `test_openapi_dump.py`

**Interfaces:**
- Routes:
  - `GET /api/projects/{project_id}/environment` → `EnvironmentView`
  - `POST /api/projects/{project_id}/environment/sync` body `SyncBody{update: bool = False}` → `EnvironmentView` (the sync runs in the background; the answer says `syncing`)
  - `DELETE /api/projects/{project_id}/environment/logs/{name}` → `EnvironmentView`
  - `POST /api/projects/{project_id}/agents/{agent}/script-runs` body `ScriptRunBody{path: str, args: list[str] = []}` → `RunView`
- Events: `environment.changed` → `EnvironmentView.model_dump()`; `environment.line` → `EnvironmentLinePayload(line=…)` (add the model to `_EXTRA_MODELS`).
- Errors (`_STATUS_FOR_CODE`): `environment_busy` 409, `environment_not_ready` 409, `worker_unavailable` 503.
- Project create (R2): after the store creates the project, `environments.start_sync(project, update=False, author=author)`; the answer does not wait. Rename/delete (R9): refuse with `environment_busy` when `environments.live_mode(project)` is set; after success, `await environments.forget(old_root)`.

- [ ] **Step 1: Write the failing tests**

`test_environment_api.py` (use the app fixture the other API tests use, with the session worker):

```python
async def test_creating_a_project_starts_a_sync_that_reaches_ready(client, app_state):
    await client.post("/api/projects", json={"name": "envp"})
    await app_state.environments.wait_idle("envp")
    view = (await client.get("/api/projects/envp/environment")).json()
    assert view["state"] == "ready"
    assert view["logs"][0]["mode"] == "sync" and view["logs"][0]["ok"]


async def test_sync_answers_syncing_and_a_second_press_is_409(client, app_state, project):
    await app_state.environments.wait_idle(project)
    first = await client.post(f"/api/projects/{project}/environment/sync", json={"update": False})
    second = await client.post(f"/api/projects/{project}/environment/sync", json={"update": False})
    assert first.json()["state"] == "syncing"
    assert second.status_code == 409 and second.json()["code"] == "environment_busy"
    await app_state.environments.wait_idle(project)
    assert len(store.read_environment(project).logs) == 2        # the create sync + this one


async def test_the_websocket_carries_lines_and_state(ws_client, project):
    ...  # connect to /ws?project=…, press Sync, collect frames until environment.changed with ready;
    #     assert at least one environment.line frame came before it


async def test_a_script_run_route_starts_a_script_run(client, project):
    ...  # write agents/a/workspace/s.py; POST script-runs {path, args: ["1"]}
    assert body["kind"] == "script" and body["script"]["args"] == ["1"]


async def test_the_worker_down_is_503(client_with_dead_worker, project):
    r = await client_with_dead_worker.get(f"/api/projects/{project}/environment")
    assert r.status_code == 503 and r.json()["code"] == "worker_unavailable"


async def test_deleting_a_log(client, project, app_state):
    await app_state.environments.wait_idle(project)
    name = store.read_environment(project).logs[0].name
    r = await client.delete(f"/api/projects/{project}/environment/logs/{name}")
    assert r.status_code == 200 and r.json()["logs"] == []
```

`test_project_lifecycle.py`:

```python
async def test_deleting_a_project_removes_its_venv(client, app_state, worker):
    await client.post("/api/projects", json={"name": "gone"})
    await app_state.environments.wait_idle("gone")
    root = app_state.store.project_root("gone")
    assert await worker.env_state(root) is not None
    await client.delete("/api/projects/gone")
    assert await worker.env_state_by_path(root) is None     # see note
```

Note: after the delete the folder does not exist, so `env_state` would be refused. Check the venv folder directly under the session envs root instead: `not (envs_root / "venvs" / key).exists()`, with `key` the project path relative to the session projects root.

```python
async def test_a_project_is_not_deleted_during_a_sync(client, app_state, project):
    app_state.environments.start_sync(project, update=False, author=USER)
    r = await client.delete(f"/api/projects/{project}")
    assert r.status_code == 409 and r.json()["code"] == "environment_busy"
```

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_environment_api.py tests/test_project_lifecycle.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

`api/environment.py`: the three routes; dependencies `get_environments` (from app state, the same pattern as `get_runs`) and `current_author`. The sync route: `environments.start_sync(...)` then `return await environments.view(project_id)`. `api/runs.py`: the script-run route calls `runs.start_script(...)` and returns `run_view(state)`. `api/projects.py`: create → start the sync (catch nothing: a failure is a failed log, and the task never raises out of `_run` — make sure `_run` catches everything and records it); rename and delete → the busy refusal, then `forget(old_root)` after the store command. `main.py`: build `EnvironmentManager` with `emit_view=lambda project, view: hub.broadcast(project, "environment.changed", view.model_dump(), SYSTEM_AUTHOR_DICT)` and `emit_line=lambda project, line: hub.broadcast(project, "environment.line", {"line": line}, SYSTEM_AUTHOR_DICT)` (use the same author payload `run.changed` uses); put it on app state; add the three error codes.

Regenerate the schema: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend python -m wocai.api.schema > backend/openapi.json`.

- [ ] **Step 4: Run all backend tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS (`test_openapi_dump.py` matches the regenerated file).

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "8C: environment and script-run routes, environment events, error codes; a new project syncs; delete and rename forget the venv"
```

---

### Task 8: Assistant — `run_script`, `sync_environment`, the prompt

**Agent:** agent-runtime-specialist.

**Files:**
- Modify: `backend/wocai/assistant/tools.py` (docstring `:3`, `:12`; `ASSISTANT_TOOL_SPECS`; two `_tool_*` methods; `__init__` gains `environments`), `assistant/service.py:191-199`, `assistant/prompt.py:22-33`, `:62-65`, `:116-157`
- Test: `test_assistant_authoring_tools.py`, `test_assistant_prompt.py`, new `test_phase8c_assistant.py`

**Interfaces:**
- Consumes: `RunManager.start_script`, `RunManager.wait` (Task 6); `EnvironmentManager.sync` (Task 5).
- Produces tool specs:

```python
ToolSpec(
    name="run_script",
    description=(
        "Run one Python script of an agent (a .py file under agents/<agent>/) in the project's "
        "environment, as a script run with its own run folder, and wait for it. Returns the exit "
        "code, how it ended, the last 4,000 characters of stdout and stderr, and the paths of "
        "stdout.txt, stderr.txt and the files the script made. Read more with read_file."
    ),
    parameters={"type": "object", "properties": {
        "path": {"type": "string", "description": "Project-relative path of the script."},
        "args": {"type": "array", "items": {"type": "string"}, "description": "Command-line arguments."}},
        "required": ["path"], "additionalProperties": False},
)
ToolSpec(
    name="sync_environment",
    description=(
        "Apply environment/requirements.in: compile the pins into environment/requirements.txt and "
        "install them. update=true moves every pin to the newest allowed version. Waits. Returns the "
        "state, the last 4,000 characters of the log, the log path and a one-line diff of the pins."
    ),
    parameters={"type": "object", "properties": {"update": {"type": "boolean"}},
                "additionalProperties": False},
)
```

- [ ] **Step 1: Write the failing tests**

`test_phase8c_assistant.py` (fake LLM, the harness `test_phase3_integration.py` uses):

```python
async def test_the_assistant_edits_syncs_runs_and_reads_the_output(harness):
    project = await harness.project_with_agent("a")
    script = ("from tinyprint import VERSION\nprint('v', VERSION)\n"
              "import sys\nsys.stderr.write('e' * 9000)\n")
    harness.llm.script([
        call("write_file", {"path": "environment/requirements.in", "text": "tinyprint\n"}),
        call("sync_environment", {}),
        call("write_file", {"path": "agents/a/workspace/v.py", "text": script}),
        call("run_script", {"path": "agents/a/workspace/v.py"}),
        call("read_file", {"path": "{stdout_path}"}),   # filled from the previous result by the harness
        reply("Done."),
    ])
    turn = await harness.turn(project, "use tinyprint")
    sync_result, run_result = harness.results_of("sync_environment")[0], harness.results_of("run_script")[0]
    assert sync_result["state"] == "ready" and "added tinyprint==2.0" in sync_result["pins_diff"]
    assert run_result["exit_code"] == 0 and run_result["stdout_tail"] == "v 2.0\n"
    assert len(run_result["stderr_tail"]) == 4000
    await harness.undo_turn(project, turn)
    assert harness.read(project, "environment/requirements.in") == DEFAULT_REQUIREMENTS
    assert harness.read(project, "environment/requirements.txt") == harness.pins_before_turn


async def test_run_script_on_a_path_outside_an_agent_is_a_tool_error(harness): ...
async def test_sync_environment_during_a_run_is_a_tool_error_naming_the_run(harness): ...
async def test_a_worker_failure_is_a_tool_error_not_a_failed_turn(harness): ...
```

Write the three short tests in full (each: the one call, then `assert result.is_error and "<expected words>" in result.content`). If the harness cannot template `{stdout_path}`, read the path from the result in the test and script the `read_file` call after the first turn step — follow what the harness supports.

`test_assistant_prompt.py`: the prompt names both tools, says "edit environment/requirements.in, then sync_environment", and no longer says "You do not run scripts yourself".

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_phase8c_assistant.py tests/test_assistant_prompt.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

`_tool_run_script`: derive the agent from `agents/<agent>/…` (else `_error("run_script runs a .py file under agents/<agent>/.")`); `state = await self._runs.start_script(self._project, agent, path, args, self._author)`; `state = await self._runs.wait(self._project, agent, state.run_id, timeout_s=state.script_limits.timeout_s + 30)`; read `stdout.txt` / `stderr.txt` with `self._store.read_file` (missing → ""); return `_ok(run_id=…, status=state.status, exit_code=…, ended=…, stdout_tail=out[-4000:], stderr_tail=err[-4000:], stdout_path=…, stderr_path=…, made=[f"{folder}/{n}" for n in state.script.made])`. Record the changelog line the way `_tool_start_run` does. Catch `PathError` (already an error result through `dispatch`) and `WorkerUnavailable`/`WorkerRefused` → `_error("The script worker is not available: …")`.

`_tool_sync_environment`: `outcome = await self._environments.sync(self._project, update=bool(arguments.get("update")), author=self._author)`; return `_ok(state=outcome.view.state, ok=outcome.ok, log_path=…, log_tail=…, pins_diff=…)`. Record the changelog ("synced the environment" / "updated the environment").

`AssistantToolset.__init__` gains `environments`; `service.py` passes the app's manager. Docstring: "Eighteen tools". `prompt.py`: `IDENTITY` — replace "You do not run scripts yourself; agents do" with "You can run an agent's script yourself (run_script) to test it before a full agent run". `OBJECT_MODEL` — add the environment: "environment/requirements.in (what the project wants; you edit it), environment/requirements.txt (exact pins, written by sync_environment; never edit it), one venv per project that every agent's scripts run in; agents cannot change it". `WORKING_AGREEMENT` — add the loop: "To add a package: edit environment/requirements.in, call sync_environment, then run_script the script that needs it, read its output, fix, repeat. Finish with one full agent run."

- [ ] **Step 4: Run all backend tests**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend
git commit -m "8C: the Assistant's run_script and sync_environment (18 tools), and the edit-sync-run loop in its prompt"
```

---

### Task 9: Frontend — Environment panel, Run action, `script` badge, e2e

**Agent:** frontend-developer.

**Files:**
- Regenerate: `frontend/src/api/generated.ts` (`cd frontend && npm run gen:api`)
- Modify: `frontend/src/api/runTypes.ts` / `types.ts` (aliases `EnvironmentView`, `EnvState`, `EnvLogInfo`), `api/client.ts` (four calls), `api/ws.ts:62-82` (two events)
- Create: `frontend/src/environment/environmentStore.ts`, `EnvironmentPanel.tsx`, `EnvironmentPanel.test.tsx`, `environmentStore.test.ts`; `frontend/src/runs/RunScriptDialog.tsx`, `RunScriptDialog.test.tsx`, `frontend/src/runs/splitArgs.ts`, `splitArgs.test.ts`
- Modify: `shell/layout.ts:8,23,25-32,80-111`, `shell/Layout.tsx:184-195`, `canvas/nodes/ObjectNode.tsx:39-60`, `windows/FileWindow.tsx:407`, `windows/paths.ts:14`, `runs/RunMonitor.tsx:71-102`, `store/runStore.ts:21-57` and its users (`AgentNode.tsx:412`, `Canvas.tsx:79`, `OutputPin.tsx:53`, `AgentSettings.tsx:73`)
- Modify: `backend/tests/e2e_backend.py:86-101`, `frontend/e2e/happy-path.spec.ts`

**Interfaces:**
- Consumes: Task 7's routes and events.
- Produces: `useEnvironmentStore` with `{ views: Record<string, EnvironmentView>, lines: Record<string, string[]>, load(project), sync(project, update), deleteLog(project, name), applyView(view), appendLine(project, line) }` (lines are cleared when a new sync starts, kept at most 2,000 per project); `splitArgs(text: string): string[]` (shell-like: spaces split, single and double quotes group, a backslash escapes the next character; an unclosed quote is an error thrown as `Error("unclosed quote")`); `RunScriptDialog({ project, agent, path, onClose })`; panel id `"environment"`.

- [ ] **Step 1: Write the failing tests**

`splitArgs.test.ts`:

```ts
import { describe, expect, it } from 'vitest'
import { splitArgs } from './splitArgs'

describe('splitArgs', () => {
  it('splits on spaces and keeps quoted groups', () => {
    expect(splitArgs(`a "b c" 'd e' f\\ g`)).toEqual(['a', 'b c', 'd e', 'f g'])
  })
  it('gives no argument for an empty line', () => {
    expect(splitArgs('   ')).toEqual([])
  })
  it('refuses an unclosed quote', () => {
    expect(() => splitArgs('"a')).toThrow('unclosed quote')
  })
})
```

`environmentStore.test.ts`: `applyView` stores the view; a view whose `state` becomes `syncing` clears that project's lines; `appendLine` caps at 2,000.

`EnvironmentPanel.test.tsx`: for each state render the badge text (`Ready`, `Not synced`, `Not built`, `Failed`, `Syncing…`, `No requirements.in`); Sync and Update are disabled while `syncing`; the live log shows the lines; a `Failed` state shows a link to `last_failed_log`; each past log has Open and Delete; Delete calls `api.deleteEnvironmentLog`.

`RunScriptDialog.test.tsx`: typing `x "y z"` and pressing Run calls `api.startScriptRun(project, agent, path, ['x', 'y z'])` and then opens the run in the monitor; an unclosed quote shows the error and does not call the API.

`runStore` tests: `activeRun`, `latestRun`, `runsForAgent` and `liveAgentKey` ignore `kind === 'script'` unless asked (`{ kind: 'script' }` / `'any'`).

`RunMonitor` test: a script run row shows a `script` badge.

- [ ] **Step 2: Run to see them fail**

Run: `cd frontend && npm test`
Expected: FAIL (new files missing).

- [ ] **Step 3: Implement**

- `npm run gen:api`, then the aliases and the client calls: `getEnvironment(project)`, `syncEnvironment(project, update)`, `deleteEnvironmentLog(project, name)`, `startScriptRun(project, agent, path, args)`.
- `ws.ts`: `environment.changed` → `useEnvironmentStore.getState().applyView(payload)`; `environment.line` → `appendLine(project, payload.line)`.
- Panel: add `environment` to `PanelId`/`PANEL_IDS`/`PANEL_LABELS` ("Environment"), placed as a tab in the `runs` group; register the component in `Layout.tsx`. The panel loads the view on mount and when the project changes; shows the badge, two buttons that open `requirements.in` and `requirements.txt` in file windows (the existing open-file action), Sync and Update, the live log (`<pre>` with the latest lines, scrolled to the end), the past logs (newest first; Open opens the file read-only; Delete asks for confirmation), and "Open in VS Code" links on the environment folder and each log (`OpenInVsCode`).
- A refused run start whose error `code` is `environment_not_ready` opens the Environment panel (where the run start's error is shown today — find the one handler in the agent node / run button and add the panel open there).
- `windows/paths.ts`: `isEnvironmentLog(path)` → read-only like `isRunFile`; `requirements.txt` stays editable (Q12: a human may edit it).
- Run action: `ObjectNode` of type script with a path under `agents/<a>/` gets a small "Run" button; `FileWindow` shows "Run" in the header for a `.py` path under `agents/<a>/`, next to `OpenInVsCode`. Both open `RunScriptDialog`.
- `runStore` kind filters (default `'agent'`), and update the four users to keep today's behavior.
- `RunMonitor`: a `script` badge on rows with `kind === 'script'`; the row's detail shows the script path and exit code in place of the stage list.

- [ ] **Step 4: e2e**

`backend/tests/e2e_backend.py`: build the default wheels at startup into `/tmp/e2e/wheels` with `tests.wheels.build_test_index`, and start the worker with `envs_root=/tmp/e2e/envs, wheels=/tmp/e2e/wheels` (offline). `happy-path.spec.ts`: after the project is created, open the Environment panel and wait for the badge `Ready` (the create sync, R2) before the run; assert the panel lists one `sync` log.

- [ ] **Step 5: Run the checks**

Run: `cd frontend && npm test && npm run lint && npm run build && npm run e2e`
Expected: all pass; e2e 3 passed.

- [ ] **Step 6: Commit**

```bash
git add frontend backend/tests/e2e_backend.py
git commit -m "8C: Environment panel, Run on scripts, script badge and kind filters; e2e waits for the new project's sync"
```

---

### Task 10: SPEC deltas, docs, exit check

**Agent:** the controller, with the backend-developer for the checks.

**Files:**
- Modify: `Wocai/SPEC.md` (§3, §4, §5, §6, §9 `:623-624`, §11, §13), `Wocai/USER-GUIDE.md`, `.claude/CLAUDE.md`, `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md`
- Create: `.docs/plans/phase-8c-exit-test.md`

- [ ] **Step 1: SPEC**

Apply C1–C8 as the design lists them, and C9–C19, one per ruling (R1 = C9 … R11 = C19). §11 gets R10's known limits. §13: tests use local wheels, never the network. Update the CR-009 text in `.docs/todo.md` to list C9–C19.

- [ ] **Step 2: User guide**

A section "The project environment": Sync and Update, what each file is, the first sync of a new project, "wheels only — the image has no compiler", "`wocai-envs` is not in the backup; it is rebuilt by Sync", "never put a token in an index URL in `requirements.in`: the project folder is portable". The one-time upgrade: `docker compose up -d --build` creates `wocai-envs`; press Sync in each project.

- [ ] **Step 3: Architecture and CLAUDE.md**

`.docs/architecture.md`: the environment component, the three worker routes, `environment/` in the on-disk contract, the `kind` field. `.claude/CLAUDE.md`: the status paragraph (8C built and exit-tested), the stack line (`runtime/environment.py`, uv), the Assistant tool count (18), the volumes (`wocai-envs`, worker only), the Context Files line (the 8C plan and exit record).

- [ ] **Step 4: Backlog**

`.docs/todo.md`: TASK-069 (stage run) and TASK-070 (chain run) exist; add TASK-073 "Agents install packages — revisit after use (8C design backlog)" — **Low**.

- [ ] **Step 5: Automated suites**

Run the backend suite, `npm test`, `npm run lint`, `npm run build`, `npm run e2e`, both `docker compose config -q`. Record the counts.

- [ ] **Step 6: Production upgrade and checks (the user runs the upgrade)**

Ask the user to run `docker compose up -d --build`. Then run:

```bash
docker inspect wocai-worker --format '{{range .Mounts}}{{.Destination}} {{end}}'     # + /data/envs
docker inspect wocai --format '{{range .Mounts}}{{.Destination}} {{end}}'            # no /data/envs
docker exec wocai python -c "import pandas" ; echo "exit=$?"                         # exit=1: pandas left the image
docker exec wocai-worker sh -c 'uv --version'
```

Manual checks (with the user's approval for any token spend):
1. Create a project: the Environment panel goes `Syncing…` → `Ready` with a real PyPI sync through the proxy; the log is there.
2. `docker exec wocai-worker sh -c 'stat -c %h /data/envs/venvs/<project>/lib/python3.12/site-packages/numpy/__init__.py'` > 1 (hardlinked from the cache).
3. Edit `requirements.in` (add `tqdm`): the badge says `Not synced`; Run on an agent refuses and opens the panel; Sync → `Ready`.
4. Run on a script under `agents/<a>/workspace/`: a script run with a `script` badge, `stdout.txt`, the report section.
5. The Assistant: "add requests and test it with a script" — it edits `.in`, syncs, runs the script, reads the output (a live model; the user approves the spend).
6. During a sync, start a script run in the same project that starts 100 threads: no `EAGAIN` in the sync log (pids_limit, G27).
7. Delete the project: `/data/envs/venvs/<project>` is gone.

- [ ] **Step 7: Exit record and housekeeping**

Write `.docs/plans/phase-8c-exit-test.md` (suites, checks, discrepancies as BUGs). Move TASK-067 to `.docs/todo_done.md`; mark CR-009 C applied; update the tallies.

- [ ] **Step 8: Commit**

```bash
git add Wocai .docs .claude/CLAUDE.md
git commit -m "8C: SPEC deltas C1–C19, user guide, docs, exit record"
```
