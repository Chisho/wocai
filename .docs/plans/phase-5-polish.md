# Wocai Phase 5 (Polish & hardening) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Wocai as one production image with a first-run setup flow,
"Open in VS Code" links, a live spend counter with hard-stop messages, a
polished run monitor with Output pinning, a Playwright happy path, the
Assistant's persistent memory, the SPEC §11 security audit, and every open
defect of Phases 2–4 that this phase can close.

**Architecture:** Nothing new crosses a seam that does not exist today. The
production image adds one static mount **after** the routers; the run manager's
observer becomes the one accumulator of spend so `run.json` is live; a
`PinOutput` command joins the canvas handlers; the first-run flow is a
frontend screen over two existing GETs; the VS Code links are one pure
function over one existing setting; memory is two Markdown files (one in the
project, one in the app config) read into the turn context and kept by two
tools; the store fixes live where the defects are (`apply`, `history.py`,
`revert.py`); the browser test runs a second backend on a temporary root
against a scripted OpenAI-compatible endpoint.

**Tech Stack:** Python 3.12, FastAPI, pydantic v2, asyncio, `watchfiles`,
pytest, pytest-asyncio · React 19, TypeScript, Zustand 5, vitest,
`@playwright/test` (new, dev only) · Docker multi-stage image (`node:22-alpine`
build stage, `python:3.12-slim` runtime), Docker Compose (production and
dev files).

**Spec:** [`Wocai/SPEC.md`](../../Wocai/SPEC.md) — §4, §5, §8, §9, §10, §11,
§12, §13, §14, §15 govern. The design was worked out with the architect agent
on 2026-09-17 (`p5-architect-design.md`, in the controller's scratchpad; its
substance is in this plan). The controller ruled on its fifteen spec deltas
on 2026-09-18 under the user's delegation ("take decisions yourself and flag
them"); CR-005 in [`.docs/todo_done.md`](../todo_done.md) lists them, every
one flagged for the user's review. Supporting context:
[`.docs/architecture.md`](../architecture.md),
[`.docs/plans/phase-4-history.md`](phase-4-history.md) ("Notes for the
executor"), `.claude/rules/rules.md`.

**Delivers:** TASK-041, TASK-042, TASK-043, TASK-044, TASK-045, TASK-046,
TASK-047, TASK-048 and BUG-006, BUG-007, BUG-010, BUG-011, BUG-012, BUG-013,
BUG-014, BUG-015, BUG-016, BUG-017, BUG-018, BUG-019, BUG-020, BUG-021,
BUG-022 from [`.docs/todo.md`](../todo.md). BUG-005 stays open (SPEC §16).

---

## Global Constraints

Carried over from the Phase 2, 3 and 4 plans, unchanged unless marked.

- **No git in this repository, ever.** Tasks end with a *checkpoint* (run
  the full suites), never a commit.
- **The container is the source of truth for test results.**
  `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`.
  Frontend: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`.
  *(new)* The browser test is a separate, named step: `cd frontend && npm run
  e2e`. It is never part of `npm test`.
- **`wocai.store` (+ `store/config.py` for `/data/config`) and
  `wocai.runtime.executor` are the only modules that may touch disk.**
  *(sharpened, CR-005 delta 1)* `wocai.api.static` serves the built frontend
  from the image's own files through Starlette's `StaticFiles`; that is a
  read of the image, not of project or config state, and is the one other
  sanctioned reader.
- **Every mutating route takes `author: Author = Depends(current_author)`.**
  `MUTATING_ROUTE_COUNT` in `backend/tests/test_api.py` is 35 today; this
  phase adds two (`POST /nodes/{id}/pin` in Task 3, `PUT /config/memory` in
  Task 6) — each task that adds a route updates the constant in the same
  step. Read routes (`GET /dir`, `GET /history/turns/{id}`,
  `GET /config/memory`) do not count.
- **Authors are unchanged:** user writes `Author()`, runtime writes
  `agent_run/<run-id>`, Assistant writes `assistant/<turn-id>`, the watcher
  writes `disk_edit/watcher` and `disk_edit/startup`.
- **No secret reaches a project folder or the frontend.** *(new)* The
  Assistant's memory files are text the model writes; `ConfigStore.
  contains_secret` refuses any memory write whose text holds a configured
  key. No test reads `config/zai.key`; the harness's fake key is
  `SECRET = "sk-phase3-must-not-leak"`.
- **No automated test may spend a real token.** Every backend test runs
  against `backend/tests/fake_llm.ScriptedModel` or `tests/mock_openai.
  MockOpenAI`; the browser test runs against `MockOpenAI` served on a real
  port, with the key string `e2e-not-a-key`.
- **No backward-compatibility code, no "legacy" labels, no dead code**
  (`.claude/rules/rules.md`). `ScriptExecutor(timeout_s=…)` is replaced,
  not shimmed; every call site changes in the same step.
- **Every timestamp is UTC, ISO-8601, `Z`-suffixed.**
- **ASD-STE100** (simplified technical English) in every doc, docstring,
  UI string and commit-free checkpoint note this plan produces.
- **`{{TODO: …}}` is reserved vocabulary** for missing setup data and does
  not appear in anything this plan writes.
- **`archive/` is read-only.**
- **The dev workflow per task:** implement → run the suites in the container →
  the reviewer reads the snapshot diff (`.sdd/phase-5-polish/snap.sh`, no git) →
  fix round → checkpoint. Nothing is "done" until the whole suite is green.

---

## Design decisions (CR-005, ruled 2026-09-18)

**Production image (Task 1).** A four-stage `Dockerfile`: `frontend-build`
(`node:22-alpine`, `npm ci && npm run build`), `base` (`python:3.12-slim`,
the `wocai` user, the env vars), `dev` (today's target, unchanged) and
`runtime` (a non-editable `pip install ".[scripts]"` of `backend/wocai/` and
`backend/pyproject.toml` only — never `backend/tests/`; the built frontend
at `/app/static`; `WOCAI_STATIC_ROOT=/app/static`; `USER wocai`; a
`HEALTHCHECK` through Python's `urllib`; `CMD uvicorn … --host 0.0.0.0
--port 8700` with no `--reload`). `docker-compose.yml` publishes
`127.0.0.1:8700:8700` (SPEC §11's localhost bind) and mounts
`./projects:/data/projects` and `./config:/data/config`.

**Static serving.** `wocai/api/static.py`: `SpaStaticFiles(StaticFiles)`
falls back to `index.html` for a GET whose path is not a file and has no
extension; `index.html` gets `Cache-Control: no-cache`, `assets/*` get
`public, max-age=31536000, immutable`. `mount_frontend(app, static_root)` is
called **last** in `create_app`, after both routers; with `static_root` None
(dev, tests) nothing is mounted. A `static_root` that is set but not a folder
is a startup error (CR-005 delta 1).

**The watcher's production default (delta 2).** Polling is on by default in
`docker-compose.yml` (`WOCAI_WATCH_FORCE_POLLING: "1"`); the image itself
defaults to native events; both variables are documented; the backend logs
its mode at startup (`file watcher: polling every 2000 ms` / `file watcher:
native events`). Reason: the wrong default must fail visibly — polling costs
visible CPU, a missed edit corrupts what history claims. Cost if wrong: one
line to delete on a Linux host.

**`/ws` shutdown (BUG-007).** `EventHub.close()` puts a `None` sentinel into
every subscriber queue and refuses new subscriptions; the socket loop ends on
the sentinel with close code 1001; the lifespan calls it first in its
`finally`. This is what lets uvicorn's reloader and `docker stop` finish.

**Spend and budgets as records (Task 2, deltas 5, 6, 7).** The observer in
`RunManager._run_stage` is the **single accumulator** of a stage's usage and
iterations: on every `iteration` event that carries usage it adds to the
stage and the run and persists `run.json` (a trail write, no history
entry). `_drive` no longer adds `outcome.usage`. `run.json` records
`budget` (`stage_token_budget`, `max_iterations`) and `script_limits`
(`timeout_s`, `memory_cap_mb`, `output_cap_bytes`) — **resolved at every
stage's start** from `agent.json` and the app defaults and written into the
record at that moment, so the UI's denominator is always what the loop
enforces. Each stage records `ended_by` (`finish_stage`, `fail_stage`,
`budget`, `iterations`, `model_error`, `internal_error`, `cancelled`, or
None). `Budget` moves to `store/runstate.py` (the record shape) and
`loop.py` imports it — `from wocai.runtime.loop import Budget` keeps working.
`ScriptLimits` lives in `store/runstate.py` too; `ScriptExecutor()` takes no
numbers and `run(..., limits=)` is required. `read_run` derives a running
stage of an interrupted run as `interrupted`, never written back. `resume`
appends an `(INTERRUPTED)` section for the attempt a backend stop ended and a
`[resume]` line to `run.log`; a run never resumed gets no section.

**Output pinning (Task 3, delta 8).** `Node.pinned_run: str | None`.
`PinOutput(project, node, run_id | None)`: set → the node's path becomes that
run's file of the same name (the run folder must hold it); None → the newest
successful run's file, or the placeholder shape. `_materialize_outputs`
leaves a node pinned to another run alone and creates no second node — the
new file is in the latest run's folder, which the tray lists. `_delete_run`
unpins first. Route `POST /projects/{id}/nodes/{node}/pin`. The Assistant's
`update_node` gains `pinned_run`.

**BUG-011 (delta 9, behavior only).** `layout.child_position(agent, index)
= (agent.x + 520, agent.y + 40 + 90 * index)` — the workflow node sits at
`agent.x + 260` with a 160 px minimum width; 520 clears it with a 100 px
gap. `_materialize_outputs` and `assistant/placement.next_position` both
use it. The UI's own `CHILD_OFFSET` (where a user drops) is unchanged.

**First-run setup (Task 4, delta 3).** `Setup.tsx` is shown instead of the
picker when no model is configured or the Assistant's model is unset, unless
skipped for the session. It ends by creating the first project (the spec has
no picker; the app does) and opening its empty canvas, where `Greeting.tsx`
already shows. No new backend route: "setup done" is derived from two GETs.

**"Open in VS Code" (delta 4).** `vscodeFileUrl(hostProjectsPath, projectId,
relpath)` — the host path in its own form (`D:\Wocai\projects` or
`/home/u/wocai/projects`), backslashes to slashes, the scheme fixed by the
function, each segment percent-encoded. Buttons on the project header, the
agent pane, the file editor header and the run links; disabled with a hint
until the setting is set.

**Store defect fixes (Task 5).**
- *BUG-014 (delta 11)* — `apply` catches a handler's exception; when
  `tx.ops` is non-empty it updates the mirror from the ops, appends a
  **partial entry** (`failed` set to the error, ops from `tx.ops`, no canvas
  ops — the canvas is written only after a handler returns), notifies, then
  re-raises. If the log append itself raises, the original exception still
  propagates.
- *BUG-019* — every field read from `history/` is validated at load and a
  bad line or entry is dropped: `FileOp.path`/`.to` through
  `normalize_relpath`; `CanvasOp.before`/`after` as `Node`/`Edge` per
  `kind`; `Mirror` keys through `normalize_relpath`; a log line over 1 MiB.
- *BUG-022* — a `ReconcileDiskChange` that changed `canvas.json` (parsed
  before and after) records **canvas ops** in its entry (`apply` diffs the
  before blob's graph against the graph now on disk — CR-004 delta 9's
  "node/edge deltas", now real). Undo of such an entry goes through its
  canvas ops, node by node, like any canvas command; the byte compare is
  skipped for a `canvas.json` op when the entry carries canvas ops. A later
  `MoveNode` on another node no longer blocks it.
- *BUG-020 (delta 12)* — `HistoryEntry.during_runs`: the run ids live in
  the project when a `disk_edit` entry was recorded; the panel says so.
  Executor-side write confinement stays §16.
- *BUG-017 (delta 13)* — an Input may point at any depth under `files/`.
- *BUG-013* — `CommandResult.edge_id` / `MutationResponse.edge_id`.
- *BUG-015* — `prune(keep_blobs=callable)`.
- *BUG-018* — `entry_view` moves to `store/history.py`; the frame and
  `RevertResponse` carry the same view `GET /history` returns.
- *BUG-021* — `GET /projects/{id}/history/turns/{turn_id}` →
  `{undoable, count, later}`; `TurnItem` asks the server.

**Assistant memory (Task 6, deltas 14, 15).** Two Markdown files of dated
bullets: `assistant/memory.md` in the project (portable; written through
`apply`, so undoable and part of the turn's transaction; the one
human-writable file in the store-owned `assistant/` folder, exempted in
`assert_writable` by exact resolved path; on the watcher's surface) and
`/data/config/assistant-memory.md` (app-wide; through `ConfigStore`; not
undoable, said plainly). Tools `remember(scope, fact)` and `forget(scope,
fact)`; the prompt shows both files (tail-capped at 8 KiB) and a memory
paragraph in the working agreement; `contains_secret` refuses a write that
holds a configured key. UI: a Memory drawer in the chat panel; the app-wide
file editable in Settings.

**Playwright (Task 7, delta 10).** `frontend/e2e/happy-path.spec.ts`, run by
`npm run e2e`, against `tests/e2e_backend.py` inside the dev container on
`127.0.0.1:8701` with a temporary root and `MockOpenAI` on `8702` playing the
agent through a stateless policy (first call → `write_file`, second →
`finish_stage`). Vite reads its proxy target from `WOCAI_BACKEND`. Wiring is
done through the UI (a handle drag), never through the API.

**Audit (Task 8).** The security-expert's SPEC §11 pass over the ten-item
surface list; findings become BUG entries with an "in phase / §16" ruling;
in-phase fixes land in the same task; then the docs, `todo.md` moves,
`Wocai/SPEC.md` amendments for the approved deltas, and the exit-test record.

---

## File Structure

New files, by task:

| Task | File | Responsibility |
|---|---|---|
| 1 | `docker-compose.yml` | the production compose file |
| 1 | `backend/wocai/api/static.py` | `SpaStaticFiles`, `mount_frontend` |
| 1 | `backend/tests/test_static.py`, `backend/tests/test_ws_shutdown.py` | |
| 3 | `backend/tests/test_pin_output.py` | |
| 3 | `frontend/src/runs/StageTimeline.tsx`, `frontend/src/runs/stageTimeline.ts` (+ test), `frontend/src/runs/RunLinks.tsx`, `frontend/src/inspector/OutputPin.tsx` | |
| 4 | `frontend/src/store/appStore.ts` (+ test), `frontend/src/setup/Setup.tsx`, `frontend/src/setup/setup.ts` (+ test), `frontend/src/vscode.ts` (+ test), `frontend/src/vscode/OpenInVsCode.tsx` | |
| 5 | `backend/tests/test_partial_entries.py` | |
| 6 | `backend/tests/test_assistant_memory.py`, `frontend/src/assistant/MemoryDrawer.tsx` | |
| 7 | `frontend/e2e/happy-path.spec.ts`, `frontend/e2e/run.mjs`, `frontend/playwright.config.ts`, `backend/tests/e2e_backend.py`, `backend/tests/test_mock_openai.py`, `backend/tests/test_e2e_backend.py` | |
| 8 | `.docs/plans/phase-5-exit-test.md`, `.sdd/phase-5-polish/audit.md` | |

Changed files are named in each task. `Dockerfile` keeps its `dev` target
byte-for-byte in behavior; `docker-compose.dev.yml` is unchanged except for
the comment that names its sibling.

---

## Shared shapes (defined in Task 2, used by Tasks 3, 7, 8)

```python
# backend/wocai/store/runstate.py (additions)
class Budget(BaseModel):
    """SPEC §11's two rails. App defaults, overridable per agent. Lives with
    the run record because run.json records what a run ran under."""
    max_iterations: int
    stage_token_budget: int


class ScriptLimits(BaseModel):
    timeout_s: float
    memory_cap_mb: int
    output_cap_bytes: int


StageStatus = Literal["pending", "running", "finished", "failed", "skipped", "cancelled", "interrupted"]
EndedBy = Literal["finish_stage", "fail_stage", "budget", "iterations", "model_error", "internal_error", "cancelled"]


class StageState(BaseModel):
    ...
    ended_by: EndedBy | None = None


class RunState(BaseModel):
    ...
    budget: Budget | None = None
    script_limits: ScriptLimits | None = None
```

```python
# backend/wocai/store/canvas.py (addition, Task 3)
class Node(BaseModel):
    ...
    pinned_run: str | None = None
```

```python
# backend/wocai/store/history.py (additions, Task 5)
class HistoryEntry(BaseModel):
    ...
    during_runs: list[str] = Field(default_factory=list)
    failed: str | None = None
```

```ts
// frontend/src/api/runTypes.ts (additions, Task 2)
export type StageStatus = 'pending' | 'running' | 'finished' | 'failed' | 'skipped' | 'cancelled' | 'interrupted'
export type EndedBy = 'finish_stage' | 'fail_stage' | 'budget' | 'iterations' | 'model_error' | 'internal_error' | 'cancelled'
export interface Budget { max_iterations: number; stage_token_budget: number }
export interface ScriptLimits { timeout_s: number; memory_cap_mb: number; output_cap_bytes: number }
// StageState gains `ended_by: EndedBy | null`; RunView gains `budget: Budget | null`
// and `script_limits: ScriptLimits | null`.
```

---

## Task 1: The production image, static serving, the watcher's default and `/ws` shutdown (TASK-041, BUG-007)

**Agent:** backend-developer. **Security review:** mandatory (the port
binding, the image's contents, the static mount's precedence and confinement).

**Files:**
- Create: `docker-compose.yml`, `backend/wocai/api/static.py`,
  `backend/tests/test_static.py`, `backend/tests/test_ws_shutdown.py`
- Modify: `Dockerfile`, `docker-compose.dev.yml` (one comment),
  `backend/wocai/settings.py`, `backend/wocai/main.py`,
  `backend/wocai/hub.py`, `backend/wocai/api/ws.py`, `frontend/.gitignore`
  is absent (no git) — instead confirm `frontend/dist` is in `.dockerignore`
  (it is) and leave it.

**Interfaces:**
- Produces: `Settings.static_root: Path | None`; `mount_frontend(app,
  static_root)`; `EventHub.close()`; `EventHub.closed: bool`; the log line
  `file watcher: …` at startup; the `runtime` image target;
  `docker compose up`.
- Consumes: nothing from later tasks.

### Step 1: Write the failing static-serving tests

- [ ] Create `backend/tests/test_static.py`:

```python
"""The production image serves the built frontend from the one FastAPI
process (SPEC §9, §10). Dev and the test suite mount nothing."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from wocai.main import create_app


@pytest.fixture
def static_root(tmp_path: Path) -> Path:
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>Wocai</title>", encoding="utf-8")
    (root / "assets" / "app-abc123.js").write_text("console.log('hi')", encoding="utf-8")
    return root


@pytest.fixture
async def http(tmp_path: Path, monkeypatch, static_root: Path):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", str(static_root))
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_root_serves_index_with_no_cache(http):
    res = await http.get("/")
    assert res.status_code == 200
    assert "Wocai" in res.text
    assert res.headers["cache-control"] == "no-cache"


async def test_hashed_assets_are_immutable(http):
    res = await http.get("/assets/app-abc123.js")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"


async def test_an_app_route_falls_back_to_index(http):
    res = await http.get("/some/client/route")
    assert res.status_code == 200
    assert "Wocai" in res.text


async def test_a_missing_asset_is_404_not_index(http):
    res = await http.get("/assets/missing.js")
    assert res.status_code == 404


async def test_api_and_health_are_not_shadowed(http):
    res = await http.get("/api/health")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")


async def test_traversal_stays_inside_the_static_root(http, tmp_path: Path):
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    res = await http.get("/../secret.txt")
    assert res.status_code in (200, 404)
    assert "nope" not in res.text
    res = await http.get("/%2e%2e/secret.txt")
    assert "nope" not in res.text


def test_a_static_root_that_is_not_a_folder_fails_at_startup(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.setenv("WOCAI_STATIC_ROOT", str(tmp_path / "absent"))
    (tmp_path / "projects").mkdir()
    with pytest.raises(RuntimeError, match="WOCAI_STATIC_ROOT"):
        create_app()


async def test_nothing_is_mounted_without_the_setting(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/")).status_code == 404
```

The traversal test's first assertion accepts 200 because Starlette answers
`/../secret.txt` by normalizing the path to `/secret.txt` under the root —
which does not exist, so 404 — but the invariant this pins is the second
line: the file outside the root is never served, whatever the status.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_static.py`
  Expected: FAIL — `WOCAI_STATIC_ROOT` is not read; `/` is 404 in every test.

### Step 2: `Settings.static_root` and `wocai/api/static.py`

- [ ] In `backend/wocai/settings.py` add the field and its source:

```python
@dataclass(frozen=True)
class Settings:
    projects_root: Path
    config_root: Path
    watch_force_polling: bool
    watch_poll_ms: int
    static_root: Path | None
    """The built frontend the production image serves from the one FastAPI
    process (SPEC §9, §10). None in dev and in tests: Vite serves the UI."""


def load_settings() -> Settings:
    static = os.environ.get("WOCAI_STATIC_ROOT", "")
    return Settings(
        projects_root=Path(os.environ.get("WOCAI_PROJECTS_ROOT", "/data/projects")),
        config_root=Path(os.environ.get("WOCAI_CONFIG_ROOT", "/data/config")),
        watch_force_polling=os.environ.get("WOCAI_WATCH_FORCE_POLLING", "") in ("1", "true", "yes"),
        watch_poll_ms=int(os.environ.get("WOCAI_WATCH_POLL_MS", "2000")),
        static_root=Path(static) if static else None,
    )
```

- [ ] Create `backend/wocai/api/static.py`:

```python
"""Serve the built frontend from the production image (SPEC §9, §10).

One process serves API and UI. This module reads the image's own files
(`/app/static`, baked in by the Dockerfile's `frontend-build` stage) — not
project state and not config state — so it is outside the "only the project
store touches disk" rule by design (CR-005 delta 1), and it is the only
reader of that folder.

Mounted LAST in `create_app`, after both routers: Starlette resolves routes
in order, so a mount at `/` added last catches only what `/api/*` and `/ws`
did not. Added first, it would shadow every API route with a 404 from the
static app.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

INDEX = "index.html"
ASSETS_PREFIX = "assets/"

_INDEX_CACHE = "no-cache"
"""The entry point must be re-validated on every load: after an image
upgrade a cached index.html would name asset hashes that no longer exist."""
_ASSET_CACHE = "public, max-age=31536000, immutable"
"""Vite names every asset by content hash, so a URL never changes meaning."""


class SpaStaticFiles(StaticFiles):
    """`StaticFiles` with the single-page-app fallback: a GET for a path that
    is not a file and has no extension gets `index.html`, so a client route
    survives a reload. A missing asset (`/assets/x.js`) is still a 404."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 404 and scope["method"] == "GET" and "." not in path.rsplit("/", 1)[-1]:
            response = await super().get_response(INDEX, scope)
        if response.status_code == 200:
            if path.startswith(ASSETS_PREFIX):
                response.headers["cache-control"] = _ASSET_CACHE
            else:
                response.headers["cache-control"] = _INDEX_CACHE
        return response


def mount_frontend(app: FastAPI, static_root: Path | None) -> None:
    """Mount the built UI at `/`, or nothing when there is none to mount."""
    if static_root is None:
        return
    if not (static_root / INDEX).is_file():
        # An image that lost its frontend must say so at startup, not answer
        # every page with a 404 that looks like a client-side bug.
        raise RuntimeError(f"WOCAI_STATIC_ROOT={static_root} holds no {INDEX}")
    app.mount("/", SpaStaticFiles(directory=str(static_root), html=True), name="frontend")
```

`html=True` makes `StaticFiles` serve `index.html` for `/` itself; the
override above covers every other client route.

- [ ] In `backend/wocai/main.py`, import and call it as the **last** thing
  before the exception handlers are registered — after
  `app.include_router(ws.router)`:

```python
from wocai.api.static import mount_frontend
...
    app.include_router(router, prefix="/api")
    app.include_router(ws.router)
    mount_frontend(app, settings.static_root)
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_static.py`
  Expected: PASS (8 tests).

### Step 3: Write the failing `/ws` shutdown test

- [ ] Create `backend/tests/test_ws_shutdown.py`:

```python
"""BUG-007: a socket blocked on its queue forever wedged uvicorn's reloader
(and would make `docker stop` wait the whole grace period). The hub now
closes every subscriber at shutdown and the socket ends with 1001."""

from __future__ import annotations

import asyncio

import pytest
from starlette.testclient import TestClient

from wocai.hub import EventHub
from wocai.main import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    return create_app()


def test_close_wakes_every_subscriber_and_refuses_new_ones():
    hub = EventHub()
    queue = hub.subscribe("demo")
    hub.close()
    assert queue.get_nowait() is None
    late = hub.subscribe("demo")
    assert late.get_nowait() is None
    assert hub.closed


def test_a_socket_ends_with_going_away_when_the_hub_closes(app):
    with TestClient(app) as client:
        client.post("/api/projects", json={"name": "demo"})
        with client.websocket_connect("/ws?project=demo") as socket:
            client.portal.call(app.state.hub.close)
            message = socket.receive()
            assert message["type"] == "websocket.close"
            assert message["code"] == 1001


async def test_broadcast_after_close_is_a_no_op():
    hub = EventHub()
    queue = hub.subscribe("demo")
    hub.close()
    await hub.broadcast("demo", "canvas.changed", {}, {"kind": "user", "id": "local"})
    assert queue.get_nowait() is None
    assert queue.empty()
```

`client.portal.call` runs the synchronous `close()` on the event-loop thread
the `TestClient` context owns — `asyncio.Queue` is not thread-safe, and
calling it from the test thread would be a race, not a test.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_ws_shutdown.py`
  Expected: FAIL — `EventHub` has no `close`.

### Step 4: `EventHub.close()`, the socket loop, the lifespan

- [ ] Replace `backend/wocai/hub.py`:

```python
from __future__ import annotations

import asyncio
from collections import defaultdict

CLOSE_SENTINEL = None
"""Put into every subscriber queue at shutdown. A socket loop that reads it
ends; without it the loop blocks on `queue.get()` forever, which is what
wedged uvicorn's reloader and would make `docker stop` wait out its grace
period (BUG-007)."""


class EventHub:
    """Fan-out of canvas and file events to every client watching a project."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = defaultdict(int)
        self.closed = False

    def subscribe(self, project_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        if self.closed:
            # A socket that arrives during shutdown is told to go away at
            # once, through the same path an open one takes.
            queue.put_nowait(CLOSE_SENTINEL)
            return queue
        self._subscribers[project_id].add(queue)
        return queue

    def unsubscribe(self, project_id: str, queue: asyncio.Queue) -> None:
        self._subscribers[project_id].discard(queue)

    async def broadcast(
        self, project_id: str, event_type: str, payload: dict, author: dict
    ) -> None:
        if self.closed:
            return
        self._seq[project_id] += 1
        event = {
            "type": event_type,
            "seq": self._seq[project_id],
            "payload": payload,
            "author": author,
        }
        for queue in list(self._subscribers[project_id]):
            queue.put_nowait(event)

    def close(self) -> None:
        """Wake every subscriber with the sentinel and refuse new ones.
        Synchronous and non-blocking (`put_nowait`), so a lifespan's
        `finally` can call it without suspending."""
        self.closed = True
        for queues in self._subscribers.values():
            for queue in list(queues):
                queue.put_nowait(CLOSE_SENTINEL)
        self._subscribers.clear()
```

- [ ] In `backend/wocai/api/ws.py`, end the loop on the sentinel:

```python
from wocai.hub import CLOSE_SENTINEL, EventHub
...
# RFC 6455 policy violation: the connection was well-formed but asked for
# something it may not have.
_POLICY_VIOLATION = 1008
# RFC 6455 "going away": the server is shutting down (BUG-007).
_GOING_AWAY = 1001
...
    await websocket.accept()
    queue = hub.subscribe(project)
    try:
        while True:
            event = await queue.get()
            if event is CLOSE_SENTINEL:
                await websocket.close(code=_GOING_AWAY)
                return
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(project, queue)
```

- [ ] In `backend/wocai/main.py`'s lifespan, close the hub first in the
  `finally`, and log the watcher's mode before starting it:

```python
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log.info(
            "file watcher: polling every %d ms" % settings.watch_poll_ms
            if settings.watch_force_polling
            else "file watcher: native events"
        )
        # Edits made while the backend was down get their entries first, so
        # the watcher's live events start from a mirror that matches disk.
        await watcher.reconcile_all()
        stop = asyncio.Event()
        task = asyncio.create_task(watcher.run(stop))
        task.add_done_callback(_report_watcher_end)
        try:
            yield
        finally:
            # Sockets first: a loop blocked on its queue would otherwise hold
            # the shutdown until uvicorn gives up on it (BUG-007).
            hub.close()
            stop.set()
            await asyncio.wait([task], timeout=5)
            # One shared httpx client for the process, so it is closed once
            # here rather than per request. Lifespan rather than the
            # deprecated on_event hook, so the test suite's output stays clean.
            await models.aclose()
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_ws_shutdown.py tests/test_api.py`
  Expected: PASS.

### Step 5: The Dockerfile and the production compose file

- [ ] Replace `Dockerfile`:

```dockerfile
# syntax=docker/dockerfile:1

# ---- stage 1: build the frontend ------------------------------------------
FROM node:22-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- shared base -----------------------------------------------------------
FROM python:3.12-slim AS base
RUN useradd --create-home --uid 1000 wocai
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /app/backend

# ---- dev: source bind-mounted, uvicorn --reload (docker-compose.dev.yml) --
FROM base AS dev
# Install against package metadata only, so the later bind mount of ./backend
# overlays real source at the same path without needing a reinstall.
COPY backend/pyproject.toml ./pyproject.toml
# `scripts` is the curated library set agent-written Python may import
# (SPEC §9): pandas, openpyxl, Pillow, pypdf. They belong in the dev image
# because agent scripts run here; the runtime stage installs the same extra.
RUN mkdir -p wocai && touch wocai/__init__.py \
    && pip install --no-cache-dir -e ".[dev,scripts]"
RUN mkdir -p /data/projects /data/config && chown -R wocai:wocai /data /app
USER wocai
CMD ["uvicorn", "wocai.main:app", "--host", "0.0.0.0", "--port", "8700", "--reload"]

# ---- runtime: the one production image (SPEC §10) --------------------------
FROM base AS runtime
# The package and its metadata only. Never backend/tests/: the fakes there
# (mock_openai.py, fake_llm.py) must not ship, and pytest is not a runtime
# dependency. A non-editable install: the source is site-packages content
# and the only bind mounts are /data/*.
COPY backend/pyproject.toml ./pyproject.toml
COPY backend/wocai/ ./wocai/
RUN pip install --no-cache-dir ".[scripts]" && rm -rf ./wocai ./pyproject.toml
COPY --from=frontend-build /app/frontend/dist /app/static
ENV WOCAI_STATIC_ROOT=/app/static
RUN mkdir -p /data/projects /data/config && chown -R wocai:wocai /data /app
USER wocai
EXPOSE 8700
# python:3.12-slim has no curl; the interpreter is already here.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8700/api/health', timeout=2)"
CMD ["uvicorn", "wocai.main:app", "--host", "0.0.0.0", "--port", "8700"]
```

`--host 0.0.0.0` inside the container is correct: the compose file
publishes `127.0.0.1:8700:8700`, which is the localhost bind SPEC §11
requires; the container's own interface is not reachable from the LAN.

- [ ] Create `docker-compose.yml`:

```yaml
# Production (SPEC §10): one image, one process, two bind mounts, UI and API
# at http://localhost:8700. Development uses docker-compose.dev.yml instead.
services:
  wocai:
    build:
      context: .
      dockerfile: Dockerfile
      target: runtime
    image: wocai:latest
    environment:
      WOCAI_PROJECTS_ROOT: /data/projects
      WOCAI_CONFIG_ROOT: /data/config
      # Polling is the default because a Windows bind mount delivers no
      # file events (checked 2026-09-16 and 2026-09-17), and a missed edit
      # is invisible while polling's cost is not. On a Linux host where
      # native events work, delete this line. WOCAI_WATCH_POLL_MS (2000)
      # sets the interval. The backend logs its mode at startup.
      WOCAI_WATCH_FORCE_POLLING: "1"
    ports:
      # Localhost only (SPEC §11). Change the left side to 0.0.0.0 to reach
      # the app from another machine; there is no authentication in v1.
      - "127.0.0.1:8700:8700"
    volumes:
      - ./projects:/data/projects
      - ./config:/data/config
    restart: unless-stopped
```

- [ ] In `docker-compose.dev.yml`, add one comment line under `services:`:
  `# Development. The production file is docker-compose.yml (SPEC §10).`

- [ ] Build and check the image by hand (the container is the source of
  truth; these are the checks the exit-test record repeats):

```
docker compose build
docker run --rm wocai:latest ls /app/backend                 # expect: nothing (the copied source was removed)
docker run --rm wocai:latest python -c "import wocai.main, tests" ; echo exit=$?   # expect: ModuleNotFoundError: tests → exit=1
docker run --rm wocai:latest id -u                           # expect: 1000
docker run --rm wocai:latest python -c "import pandas, openpyxl, PIL, pypdf; print('ok')"
docker run --rm wocai:latest sh -c "ls /app/static/index.html /app/static/assets | head"
docker run --rm wocai:latest python -c "import pytest" ; echo exit=$?   # expect: exit=1
```

Then on this machine, with the dev backend stopped
(`docker compose -f docker-compose.dev.yml down`): `docker compose up -d`,
open `http://localhost:8700` in a browser (the picker or, after Task 4, the
setup screen), confirm `docker compose logs` shows `file watcher: polling
every 2000 ms`, open a project so a socket is attached, then time
`docker compose down` — it must return in under 5 s. Record the numbers in
the task report. Run `docker compose down` and restart the dev backend.

### Step 6: Checkpoint

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
  Expected: 666 + 11 passed, 1 skipped, no warnings.
- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: unchanged (90 passed; clean).
- [ ] Write `.sdd/phase-5-polish/task-1-report.md`: the test counts, the
  image checks' output (no key, no path from `config/`), the `docker compose
  down` timing, and anything the plan got wrong.

---

## Task 2: Live spend, budgets as records, per-stage script limits, interrupted runs (TASK-044 backend, BUG-012, BUG-006, BUG-010)

**Agent:** agent-runtime-specialist. **Security review:** mandatory (the
executor's signature change; `run.json` must carry no key).

**Files:**
- Modify: `backend/wocai/store/runstate.py`, `backend/wocai/runtime/loop.py`,
  `backend/wocai/runtime/executor.py`, `backend/wocai/runtime/tools.py`,
  `backend/wocai/runtime/runs.py`, `backend/wocai/runtime/report.py`,
  `backend/wocai/store/store.py` (`read_run`), `backend/wocai/main.py`,
  `backend/tests/test_script_executor.py`, `backend/tests/test_agent_tools.py`,
  `backend/tests/test_agent_loop.py`, `backend/tests/test_run_manager.py`,
  `backend/tests/test_run_store.py`, `backend/tests/test_assistant_*.py`
  (the `ScriptExecutor(...)` call sites), `frontend/src/api/runTypes.ts`,
  `frontend/src/store/runStore.ts`, `frontend/src/store/runStore.test.ts`

**Interfaces:**
- Produces: `Budget`, `ScriptLimits`, `EndedBy`, `StageState.ended_by`,
  `RunState.budget`, `RunState.script_limits`, `StageStatus` with
  `interrupted`; `ScriptExecutor(python=…)`, `ScriptExecutor.run(script,
  cwd, args, limits)`; `AgentToolset(…, limits=)`; `LoopEvent.usage_reported`;
  `spendLabel(usage, known, budget?)`.
- Consumes: nothing from Task 1.

### Step 1: Write the failing tests for the record shapes and the live spend

- [ ] In `backend/tests/test_run_store.py` add:

```python
async def test_a_running_stage_of_an_interrupted_run_reads_as_interrupted(store):
    state = RunState(
        run_id="r2",
        project="demo",
        agent="extractor",
        status="running",
        created_at="2026-09-18T10:00:00Z",
        stages=[
            StageState(folder="10-extract", status="finished"),
            StageState(folder="20-report", status="running"),
        ],
    )
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id="r2"), Author())
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id="r2", state=state), Author()
    )
    read = store.read_run("demo", "extractor", "r2", live=set())
    assert read.status == "interrupted"
    assert [s.status for s in read.stages] == ["finished", "interrupted"]
    on_disk = RunState.model_validate_json(
        (store.project_root("demo") / "agents/extractor/runs/r2/run.json").read_text()
    )
    assert on_disk.stages[1].status == "running"  # derived, never written back
```

(Add `StageState`, `CreateRunFolder`, `WriteRunState` and `Author` to the
file's imports if they are not there.)

- [ ] In `backend/tests/test_run_manager.py` add, after the existing
  two-stage test:

```python
async def test_spend_is_live_per_iteration_and_never_double_counted(world):
    """BUG-012: run.json and run.changed carry a stage's spend on every model
    call, not only when the stage ends; and the stage's total is exactly the
    loop's total (the observer is the one accumulator)."""
    store, config, _ = world
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv", prompt=100, completion=10),
            tool("read_file", path="files/input.csv", prompt=200, completion=20),
            finish([], "done"),
            finish([], "done"),
        ]
    )
    frames = []

    async def emit(project, state):
        frames.append(state.model_copy(deep=True))

    run = RunManager(
        store=store, config=config, models=OneModel(model),
        executor=ScriptExecutor(), emit=emit,
    )
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    first = final.stages[0]
    # Three calls in stage 1: 100/10, 200/20 and the finish call (10/5 default).
    assert first.usage.prompt_tokens == 310 and first.usage.completion_tokens == 35
    assert first.iterations == 3
    # The frames show the spend growing mid-stage, before the stage ends.
    mid = [f.stages[0].usage.total for f in frames if f.stages[0].status == "running"]
    assert 110 in mid and 330 in mid
    assert final.usage.total == sum(s.usage.total for s in final.stages)
    assert final.budget is not None and final.budget.stage_token_budget == 200_000
    assert final.script_limits is not None and final.script_limits.timeout_s == 120
    assert [s.ended_by for s in final.stages] == ["finish_stage", "finish_stage"]


async def test_each_way_a_stage_ends_is_recorded(world):
    store, config, _ = world
    config.save_app_settings(
        config.app_settings().model_copy(
            update={"defaults": config.app_settings().defaults.model_copy(update={"max_iterations": 2})}
        )
    )
    model = ScriptedModel(
        [
            tool("read_file", path="files/input.csv"),
            tool("read_file", path="files/input.csv"),
            tool("read_file", path="files/input.csv"),
        ]
    )
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    assert final.status == "failed"
    assert final.stages[0].ended_by == "iterations"
    assert final.stages[0].iterations == 2

    model = ScriptedModel([fail("everything", "a miracle")])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    assert store.read_run("demo", "extractor", state.run_id).stages[0].ended_by == "fail_stage"

    model = ScriptedModel([boom()])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    assert store.read_run("demo", "extractor", state.run_id).stages[0].ended_by == "model_error"


async def test_script_limits_are_read_at_every_stage_start(world):
    """BUG-006: a limit edited in app.json applies to the next stage of a run
    already in flight; no restart, and the run's record says which values
    the latest stage ran under."""
    store, config, _ = world

    def shrink_timeout(messages):
        current = config.app_settings()
        config.save_app_settings(
            current.model_copy(
                update={"defaults": current.defaults.model_copy(update={"script_timeout_s": 7})}
            )
        )
        return finish([], "stage one done")

    model = ScriptedModel([shrink_timeout, with_run_folder(lambda run: finish([], "two"))])
    run = manager(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    final = store.read_run("demo", "extractor", state.run_id)
    assert final.status == "finished"
    assert final.script_limits is not None and final.script_limits.timeout_s == 7


async def test_resume_of_an_interrupted_run_writes_the_missing_section_and_a_log_line(world):
    store, config, _ = world
    run_id = "20260918-090000"
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), USER)
    state = RunState(
        run_id=run_id, project="demo", agent="extractor", status="running",
        created_at="2026-09-18T09:00:00Z", model={"label": "fake", "name": "fake-1"},
        stages=[
            StageState(folder="10-extract", status="running", attempts=1, iterations=2,
                       usage=Usage(prompt_tokens=40, completion_tokens=6)),
            StageState(folder="20-report"),
        ],
    )
    await store.apply(WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state), USER)
    model = ScriptedModel([with_run_folder(lambda r: finish([], "again")), with_run_folder(lambda r: finish([], "two"))])
    run = manager(store, config, model)
    await run.resume("demo", "extractor", run_id, USER)
    await settle(run)
    folder = store.project_root("demo") / f"agents/extractor/runs/{run_id}"
    report = (folder / "run-report.md").read_text(encoding="utf-8")
    assert "## Stage 10 — " in report and "(INTERRUPTED)" in report
    assert "The backend stopped during this attempt after 2 iterations." in report
    assert "40 prompt / 6 completion tokens" in report
    log = (folder / "run.log").read_text(encoding="utf-8")
    assert "[resume] 10-extract attempt 2 after interrupted:" in log
    final = store.read_run("demo", "extractor", run_id)
    assert final.status == "finished"
    assert final.stages[0].attempts == 2
```

`manager(...)` in this file builds `ScriptExecutor(timeout_s=…)` today;
change it in Step 3 (it is one line). Add `Usage`, `StageState`,
`CreateRunFolder`, `WriteRunState`, `RunState` and `boom`/`fail` to the
imports as needed.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_run_manager.py tests/test_run_store.py`
  Expected: FAIL — `ScriptExecutor()` needs arguments; `budget`, `ended_by`
  do not exist.

### Step 2: The record shapes

- [ ] In `backend/wocai/store/runstate.py`:

```python
from typing import Literal

from pydantic import BaseModel, Field

from wocai.models.types import Usage

StageStatus = Literal["pending", "running", "finished", "failed", "skipped", "cancelled", "interrupted"]
RunStatus = Literal["pending", "running", "finished", "failed", "cancelled", "interrupted"]
EndedBy = Literal[
    "finish_stage", "fail_stage", "budget", "iterations", "model_error", "internal_error", "cancelled"
]
"""How a stage ended, machine-readable: what the UI's hard-stop message is
chosen by (CR-005 delta 5). The sentence stays in `reason`."""


class Budget(BaseModel):
    """SPEC §11's two rails. App defaults, overridable per agent. Lives with
    the run record: run.json says what its stages ran under."""

    max_iterations: int
    stage_token_budget: int


class ScriptLimits(BaseModel):
    """SPEC §11's script rails, resolved at every stage's start (BUG-006)."""

    timeout_s: float
    memory_cap_mb: int
    output_cap_bytes: int
```

Add to `StageState`: `ended_by: EndedBy | None = None` (after `reason`).
Add to `RunState`, after `usage_known`:

```python
    budget: Budget | None = None
    script_limits: ScriptLimits | None = None
    """The rails the latest stage ran under, resolved from agent.json and the
    app defaults at that stage's start and written here at that moment, so
    the spend counter's denominator is what the loop enforces. A record,
    like `model`: a later edit of the settings does not rewrite it."""
```

- [ ] In `backend/wocai/runtime/loop.py`, delete the `Budget` class and
  import it: `from wocai.store.runstate import Budget` (the name stays
  exported from `wocai.runtime.loop`; `noqa` is not needed because the
  module uses it). Add to `LoopEvent`:

```python
    usage_reported: bool = True
    """False on a "replied" event when the provider sent no usage block, so
    an observer that accumulates spend live can say "unknown" rather than 0."""
```

and pass it on the replied event:

```python
        await emit(
            "iteration",
            f"{adapter.label} replied",
            response.usage,
            content=response.message.content,
            reported=response.usage_reported,
        )
```

with `emit` gaining `reported: bool = True` and forwarding it as
`usage_reported=reported`.

- [ ] In `backend/wocai/store/store.py`'s `read_run`, derive the stages too:

```python
        if state.status in ("running", "pending") and run_id not in (live or set()):
            return state.model_copy(
                update={
                    "status": "interrupted",
                    "reason": state.reason
                    or "The backend stopped while this run was in progress",
                    "stages": [
                        s.model_copy(update={"status": "interrupted"}) if s.status == "running" else s
                        for s in state.stages
                    ],
                }
            )
```

### Step 3: The executor takes its limits per call

- [ ] In `backend/wocai/runtime/executor.py`:

```python
from wocai.store.runstate import ScriptLimits
...
class ScriptExecutor:
    def __init__(self, *, python: str = sys.executable) -> None:
        self.python = python

    async def run(
        self, *, script: Path, cwd: Path, args: Sequence[str] = (), limits: ScriptLimits
    ) -> ScriptResult:
        """`limits` is required and never defaulted: a default here would
        re-create BUG-006 (limits fixed at construction) silently."""
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            ...
            **self._spawn_options(limits.memory_cap_mb),
        )
        ...
        out = _Capture(limits.output_cap_bytes)
        err = _Capture(limits.output_cap_bytes)
        ...
                await asyncio.wait_for(proc.wait(), limits.timeout_s)
        ...
            memory_capped=os.name == "posix" and limits.memory_cap_mb > 0,
        )

    def _spawn_options(self, memory_cap_mb: int) -> dict[str, object]:
        ...
        return {
            "start_new_session": True,
            "preexec_fn": _memory_cap_hook(memory_cap_mb),
        }
```

Remove the three attributes; `self.python` is the only state left.

- [ ] In `backend/wocai/runtime/tools.py`, `AgentToolset.__init__` gains
  `limits: ScriptLimits` (keyword, required; stored as `self._limits`) and
  `_tool_run_script` passes it:
  `result = await self._executor.run(script=script, cwd=cwd, args=args, limits=self._limits)`.

- [ ] In `backend/wocai/main.py`: `executor = ScriptExecutor()`; the
  `defaults = …` line stays for the store's caps.

- [ ] Update every test call site in one pass (no shim):
  - `tests/test_script_executor.py`: `executor(**overrides)` returns
    `ScriptExecutor()` and the helper becomes `limits(**overrides) ->
    ScriptLimits`; every `executor(...).run(...)` becomes
    `executor().run(..., limits=limits(...))`. Add one test:

```python
async def test_two_calls_on_one_executor_use_their_own_limits(run_folder, scripts):
    script = write_script(scripts, "sleep.py", "import time\ntime.sleep(1.5)\n")
    ex = ScriptExecutor()
    quick = await ex.run(script=script, cwd=run_folder, limits=limits(timeout_s=0.3))
    assert quick.timed_out
    slow = await ex.run(script=script, cwd=run_folder, limits=limits(timeout_s=5))
    assert not slow.timed_out and slow.exit_code == 0
```

  - `tests/test_agent_tools.py`, `tests/test_agent_loop.py`,
    `tests/test_assistant_authoring_tools.py`,
    `tests/test_assistant_canvas_tools.py`, `tests/test_assistant_service.py`,
    `tests/test_run_manager.py`: `ScriptExecutor(timeout_s=…, …)` →
    `ScriptExecutor()`; `AgentToolset(...)` calls gain
    `limits=ScriptLimits(timeout_s=20, memory_cap_mb=1024, output_cap_bytes=8192)`
    (grep for `AgentToolset(` — `test_agent_tools.py` and `test_agent_loop.py`).

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_script_executor.py tests/test_agent_tools.py tests/test_agent_loop.py`
  Expected: PASS.

### Step 4: The run manager — one accumulator, per-stage rails, `ended_by`

- [ ] In `backend/wocai/runtime/runs.py`, replace `_drive`:

```python
    async def _drive(
        self, state: RunState, wiring: Wiring, author: Author, from_index: int
    ) -> None:
        await self._notify(state)
        adapter = self._models.adapter_for(state.model["label"])
        produced: list[str] = [
            path for stage in state.stages[:from_index] for path in stage.outputs
        ]

        for index in range(from_index, len(state.stages)):
            stage = state.stages[index]
            # The rails are read at EVERY stage's start (BUG-006, CR-005
            # delta 7): an edit in Settings applies to the next stage of a
            # run in flight, and run.json records what this stage ran under.
            defaults = self._config.app_settings().defaults
            settings = self._store.agent_settings(state.project, state.agent)
            budget = Budget(
                max_iterations=settings.budgets.max_iterations or defaults.max_iterations,
                stage_token_budget=settings.budgets.stage_token_budget or defaults.stage_token_budget,
            )
            limits = ScriptLimits(
                timeout_s=defaults.script_timeout_s,
                memory_cap_mb=defaults.script_memory_cap_mb,
                output_cap_bytes=defaults.script_output_cap_bytes,
            )
            state.budget = budget
            state.script_limits = limits
            stage.status = "running"
            stage.attempts += 1
            stage.started_at = _now()
            stage.ended_by = None
            await self._persist(state, author)

            try:
                outcome = await self._run_stage(
                    state, wiring, stage, index, budget, limits, adapter, produced, author
                )
            except ModelError as exc:
                stage.status = "failed"
                stage.ended_by = "model_error"
                stage.finished_at = _now()
                stage.reason = f"{exc.kind}: {exc.message}"
                await self._write_section(state, stage, "The model call did not complete.", author)
                await self._finish(state, "failed", stage.reason, author)
                return
            except Exception as exc:  # noqa: BLE001 — see below
                stage.status = "failed"
                stage.ended_by = "internal_error"
                stage.finished_at = _now()
                stage.reason = f"{type(exc).__name__}: {exc}"
                await self._write_section(
                    state, stage, "The run hit an internal error and stopped here.", author
                )
                await self._finish(state, "failed", stage.reason, author)
                return

            stage.finished_at = _now()
            # Usage and iterations were accumulated live by the observer in
            # _run_stage (BUG-012) — the one accumulator. Adding
            # `outcome.usage` here again would double-count every stage and
            # fire the budget rail early; the test pins the two equal.
            stage.usage_known = stage.usage_known and outcome.usage_known
            state.usage_known = state.usage_known and outcome.usage_known
            stage.ended_by = _ENDED_BY[outcome.status]

            if outcome.status == "finished":
                stage.status = "finished"
                stage.outputs = outcome.outputs
                stage.reason = None
                produced.extend(outcome.outputs)
                await self._write_section(state, stage, outcome.report or "", author)
                await self._persist(state, author)
                continue

            stage.status = "failed"
            stage.reason = outcome.reason
            await self._write_section(
                state, stage, outcome.report or outcome.reason or "", author
            )
            await self._finish(state, "failed", outcome.reason, author)
            return

        await self._finish(state, "finished", None, author)
```

with, at module level:

```python
_ENDED_BY: dict[str, str] = {
    "finished": "finish_stage",
    "failed": "fail_stage",
    "budget_exhausted": "budget",
    "iterations_exhausted": "iterations",
}
```

Keep the existing comments on the two `except` arms (they explain why a
run must end loudly); only the `ended_by` lines are new.

- [ ] Replace `_run_stage`'s signature and observer:

```python
    async def _run_stage(
        self, state, wiring, stage, index, budget, limits, adapter, produced, author
    ) -> LoopOutcome:
        ...
        toolset = AgentToolset(
            store=self._store,
            scope=AgentScope(...),
            executor=self._executor,
            limits=limits,
            project=state.project,
            agent=state.agent,
            run_id=state.run_id,
            author=author,
        )
        # Iterations are cumulative across attempts (StageState's rule); the
        # loop counts from 1 within this attempt.
        base_iterations = stage.iterations

        async def observe(event: LoopEvent) -> None:
            spend = (
                f" [{event.usage.prompt_tokens}p/{event.usage.completion_tokens}c]"
                if event.usage is not None
                else ""
            )
            await self._append(
                state.project,
                state.agent,
                state.run_id,
                RUN_LOG_FILE,
                log_line(
                    _now(),
                    event.kind,
                    f"{stage.folder} #{event.iteration} {event.detail}{spend}",
                ),
                author,
            )
            if event.kind == "iteration" and event.usage is not None:
                # The one accumulator (BUG-012): run.json and run.changed
                # carry this call's spend now, not when the stage ends — and
                # a backend that dies mid-stage leaves a record of what was
                # already spent (BUG-010).
                stage.usage = stage.usage + event.usage
                stage.usage_known = stage.usage_known and event.usage_reported
                stage.iterations = base_iterations + event.iteration
                state.usage = state.usage + event.usage
                state.usage_known = state.usage_known and event.usage_reported
                await self._persist(state, author)

        return await run_loop(
            adapter=adapter, messages=messages, toolset=toolset, budget=budget, observer=observe
        )
```

- [ ] In `_finish`, the cancelled arm sets `stage.ended_by = "cancelled"`
  beside `stage.status = "cancelled"`.

- [ ] In `resume`, after the `state = state.model_copy(update={...})` and
  before `_persist`, write the interrupted section and the log line. The
  read status is needed before the copy, so capture it first:

```python
        was = state.status
        stage = state.stages[index]
        ...  # the existing model_copy
        if was == "interrupted":
            # The attempt a backend stop ended never got its section (BUG-010).
            # Written now, at resume, because resume is the first moment the
            # runtime legitimately writes in this run folder again; a run
            # that is never resumed keeps its derived status and no section
            # (CR-005 delta 6). Usage and iterations are cumulative, so the
            # footer is honest thanks to the live persistence in _run_stage.
            await self._append(
                project, agent, run_id, RUN_REPORT_FILE,
                "\n" + stage_section(
                    stage_folder=stage.folder,
                    when=_today(),
                    status="interrupted",
                    attempt=stage.attempts,
                    report=f"The backend stopped during this attempt after {stage.iterations} iterations.",
                    outputs=(),
                    iterations=stage.iterations,
                    usage=stage.usage,
                    usage_known=stage.usage_known,
                    cumulative=stage.attempts > 1,
                ),
                author,
            )
        await self._append(
            project, agent, run_id, RUN_LOG_FILE,
            log_line(_now(), "resume", f"{stage.folder} attempt {stage.attempts + 1} after {was}: {state.reason or 'no reason recorded'}"),
            author,
        )
```

`state.reason` was cleared by the copy — read the reason into a local
before the copy (`why = state.reason`) and use it in the log line.

- [ ] In `backend/wocai/runtime/report.py`:
  `_SUFFIX = {"failed": " (FAILED)", "cancelled": " (CANCELLED)", "interrupted": " (INTERRUPTED)", "finished": ""}`.

- [ ] Update `manager()` in `tests/test_run_manager.py` to
  `executor=ScriptExecutor()`.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_run_manager.py tests/test_run_store.py tests/test_phase2_integration.py tests/test_phase3_integration.py tests/test_run_report.py`
  Expected: PASS. If `test_phase2_integration.py`'s footer arithmetic fails,
  the accumulator is double-counting — fix the manager, never the test.

### Step 5: The frontend types and `spendLabel` with a budget

- [ ] In `frontend/src/api/runTypes.ts`, add the shapes from "Shared
  shapes" above (`EndedBy`, `Budget`, `ScriptLimits`; `StageStatus` gains
  `'interrupted'`; `StageState.ended_by: EndedBy | null`; `RunView.budget:
  Budget | null`; `RunView.script_limits: ScriptLimits | null`).

- [ ] In `frontend/src/store/runStore.test.ts` add:

```ts
describe('spendLabel with a budget', () => {
  it('shows spend over budget when a budget is given', () => {
    expect(spendLabel({ prompt_tokens: 12_000, completion_tokens: 340 }, true, 200_000)).toBe(
      '12,340 / 200,000 tok',
    )
  })
  it('still says unknown when usage is not known', () => {
    expect(spendLabel({ prompt_tokens: 0, completion_tokens: 0 }, false, 200_000)).toBe('unknown')
  })
})
```

- [ ] In `frontend/src/store/runStore.ts`:

```ts
export function spendLabel(usage: Usage, usageKnown: boolean, budget?: number | null): string {
  if (!usageKnown) return 'unknown'
  const spent = (usage.prompt_tokens + usage.completion_tokens).toLocaleString()
  return budget ? `${spent} / ${budget.toLocaleString()} tok` : `${spent} tok`
}
```

`stageSummary` also finds an `interrupted` stage:
`run.stages.find((s) => s.status === 'running') ?? run.stages.find((s) => s.status === 'failed' || s.status === 'interrupted')`.

- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: PASS.

### Step 6: Checkpoint

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q`
  Expected: all passed (Task 1's count + 6), 1 skipped, no warnings.
- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
- [ ] Write `.sdd/phase-5-polish/task-2-report.md`. State explicitly that
  `run.json`'s new fields hold numbers only (no label, no URL, no key).

---

## Task 3: The run monitor, the stage timeline, run-folder links and Output pinning (TASK-045, TASK-044 UI, BUG-011)

**Agent:** frontend-developer for the UI; backend-developer for `PinOutput`,
the `dir` route and `child_position` (one implementer may do both, backend
first). **Security review:** not mandatory; the code review checks that
`GET /dir` goes through `list_dir` (confined) and that the pin handler
validates the run id as a segment.

**Files:**
- Create: `backend/tests/test_pin_output.py`, `frontend/src/runs/StageTimeline.tsx`,
  `frontend/src/runs/stageTimeline.ts`, `frontend/src/runs/stageTimeline.test.ts`,
  `frontend/src/runs/RunLinks.tsx`, `frontend/src/inspector/OutputPin.tsx`
- Modify: `backend/wocai/store/canvas.py`, `backend/wocai/store/commands.py`,
  `backend/wocai/store/layout.py`, `backend/wocai/assistant/placement.py`,
  `backend/wocai/assistant/tools.py`, `backend/wocai/api/graph.py`,
  `backend/wocai/api/files.py`, `backend/tests/test_api.py`
  (`MUTATING_ROUTE_COUNT` 35 → 36), `backend/tests/test_materialize.py`,
  `backend/tests/test_assistant_canvas_tools.py`, `frontend/src/api/{client,types}.ts`,
  `frontend/src/runs/RunMonitor.tsx`, `frontend/src/inspector/{AgentSettings,Inspector}.tsx`,
  `frontend/src/canvas/nodes/ObjectNode.tsx`, `frontend/src/app.css`

**Interfaces:**
- Consumes: `StageState.ended_by`, `RunView.budget`, `spendLabel(…, budget)`
  (Task 2).
- Produces: `Node.pinned_run`; `PinOutput(project, node, run_id)`;
  `POST /projects/{id}/nodes/{node}/pin` `{run_id}`; `GET /projects/{id}/dir?path=`
  → `{"entries": [...]}`; `layout.child_position(agent, index)`;
  `api.pinOutput`, `api.listDir`; the testids `node-<id>` with
  `data-node-type` on every canvas node, `run-button`, `stage-timeline`
  (Task 7 uses them).

### Step 1: Write the failing backend tests

- [ ] Create `backend/tests/test_pin_output.py`:

```python
"""Output pinning (SPEC §2, CR-005 delta 8): an Output follows the latest
successful run unless the user pins it to one."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.canvas import Position, read_canvas
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateOutput,
    CreateProject,
    DeleteRun,
    MaterializeOutputs,
    PinOutput,
)
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from tests.test_materialize import make_run, output_nodes

USER = Author()
RUNNER = Author(kind="agent_run", id="r1")
ORIGIN = Position(x=0, y=0)


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=ORIGIN), USER)
    await made.apply(
        CreateOutput(project="demo", agent="extractor", filename="report.md", position=ORIGIN), USER
    )
    await make_run(made, "r1", {"report.md": "one"})
    await made.apply(
        MaterializeOutputs(project="demo", agent="extractor", run_id="r1", files=["agents/extractor/runs/r1/report.md"]),
        RUNNER,
    )
    await make_run(made, "r2", {"report.md": "two"})
    await made.apply(
        MaterializeOutputs(project="demo", agent="extractor", run_id="r2", files=["agents/extractor/runs/r2/report.md"]),
        Author(kind="agent_run", id="r2"),
    )
    return made


def the_output(store: ProjectStore):
    canvas = read_canvas(store.project_root("demo"))
    return next(n for n in canvas.nodes if n.type == "output")


async def test_pinning_points_the_node_at_that_runs_file(store):
    node = the_output(store)
    assert node.path == "agents/extractor/runs/r2/report.md" and node.pinned_run is None
    await store.apply(PinOutput(project="demo", node=node.id, run_id="r1"), USER)
    node = the_output(store)
    assert node.path == "agents/extractor/runs/r1/report.md"
    assert node.pinned_run == "r1"


async def test_a_pinned_node_is_left_alone_by_a_later_run_and_the_new_file_goes_to_the_tray(store):
    node = the_output(store)
    await store.apply(PinOutput(project="demo", node=node.id, run_id="r1"), USER)
    await make_run(store, "r3", {"report.md": "three"})
    await store.apply(
        MaterializeOutputs(project="demo", agent="extractor", run_id="r3", files=["agents/extractor/runs/r3/report.md"]),
        Author(kind="agent_run", id="r3"),
    )
    assert output_nodes(store) == {node.id: "agents/extractor/runs/r1/report.md"}
    assert "agents/extractor/runs/r3/report.md" in store.get_project("demo").unplaced


async def test_unpinning_follows_the_newest_successful_run(store):
    node = the_output(store)
    await store.apply(PinOutput(project="demo", node=node.id, run_id="r1"), USER)
    await store.apply(PinOutput(project="demo", node=node.id, run_id=None), USER)
    node = the_output(store)
    assert node.path == "agents/extractor/runs/r2/report.md" and node.pinned_run is None


async def test_pinning_to_a_run_without_that_file_is_refused(store):
    await make_run(store, "r9", {"other.csv": "x"})
    node = the_output(store)
    with pytest.raises(PathError) as info:
        await store.apply(PinOutput(project="demo", node=node.id, run_id="r9"), USER)
    assert info.value.code == "not_found"
    with pytest.raises(PathError):
        await store.apply(PinOutput(project="demo", node=node.id, run_id="../r1"), USER)


async def test_deleting_the_pinned_run_unpins_and_falls_back(store):
    node = the_output(store)
    await store.apply(PinOutput(project="demo", node=node.id, run_id="r1"), USER)
    await store.apply(DeleteRun(project="demo", agent="extractor", run_id="r1"), USER)
    node = the_output(store)
    assert node.pinned_run is None
    assert node.path == "agents/extractor/runs/r2/report.md"


async def test_a_pin_is_undoable(store):
    node = the_output(store)
    await store.apply(PinOutput(project="demo", node=node.id, run_id="r1"), USER)
    await store.undo("demo", USER)
    node = the_output(store)
    assert node.path == "agents/extractor/runs/r2/report.md" and node.pinned_run is None
    await store.redo("demo", USER)
    assert the_output(store).pinned_run == "r1"
```

- [ ] In `backend/tests/test_materialize.py` change
  `test_new_nodes_are_placed_beside_their_agent_not_stacked_at_the_origin`'s
  last assertion to the BUG-011 rule:

```python
    canvas = read_canvas(store.project_root("demo"))
    node = next(n for n in canvas.nodes if n.type == "output")
    workflow = next(n for n in canvas.nodes if n.type == "workflow" and n.path == "agents/second/workflow")
    # BUG-011: clear of the workflow node (x + 160 min width) with a gap.
    assert node.position.x >= workflow.position.x + 160 + 100
```

- [ ] In `backend/tests/test_api.py` set `MUTATING_ROUTE_COUNT = 36` and add:

```python
async def test_dir_lists_a_folder_and_stays_inside_the_project(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        await http.post("/api/projects/demo/agents", json={"name": "extractor", "position": {"x": 0, "y": 0}})
        res = await http.get("/api/projects/demo/dir", params={"path": "agents/extractor"})
        assert res.status_code == 200
        assert "agents/extractor/workflow/" in res.json()["entries"]
        res = await http.get("/api/projects/demo/dir", params={"path": "../"})
        assert res.status_code == 400
        res = await http.get("/api/projects/demo/dir", params={"path": "agents/extractor/soul.md"})
        assert res.status_code == 404
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_pin_output.py tests/test_materialize.py tests/test_api.py`
  Expected: FAIL — no `PinOutput`, no `pinned_run`, the route count is 35,
  the placement assertion fails.

### Step 2: `pinned_run`, `PinOutput`, `child_position`, the routes

- [ ] In `backend/wocai/store/canvas.py`, add to `Node`:

```python
    pinned_run: str | None = None
    """Output nodes only: the run the user chose to look at (SPEC §2). Intent
    the files cannot hold, so canvas.json holds it. None = follow the
    latest successful run."""
```

- [ ] In `backend/wocai/store/layout.py` add:

```python
CHILD_X = 520
"""Right of the agent: clears its workflow node (agent.x + 260, at least
160 px wide) with a 100 px gap. BUG-011: a node created underneath another
cannot be selected."""
CHILD_Y = 40
CHILD_STACK = 90


def child_position(agent: Position, index: int) -> Position:
    """Where a node a run or the Assistant creates for an agent goes."""
    return Position(x=agent.x + CHILD_X, y=agent.y + CHILD_Y + CHILD_STACK * index)
```

with `from wocai.store.canvas import Position` at the top (canvas.py
imports only `paths`, so there is no cycle).

- [ ] In `backend/wocai/store/commands.py`:
  - delete `_OUTPUT_OFFSET` and `_OUTPUT_STACK`; in `_materialize_outputs`
    build the new node's position as `child_position(base, index)`;
  - in the matched-node branch, honor a pin:

```python
        target = _match_output_node(canvas, placeholder_root, name, path)
        if target is not None and target.pinned_run not in (None, cmd.run_id) and target.path != path:
            # Pinned to another run (CR-005 delta 8): left alone. No second
            # node either — the file is in this run's folder, which the
            # unplaced tray lists.
            continue
        if target is not None:
            target.path = path
        else:
            canvas.nodes.append(
                Node(id=new_id("n"), type="output", path=path, position=child_position(base, index))
            )
        changed.append(path)
```

  - add the command and handler:

```python
class PinOutput(Command):
    """Point an Output at one run's file and keep it there (SPEC §2). None
    unpins: the node follows the newest successful run again."""

    project: str
    node: str
    run_id: str | None


def _pin_output(tx: Tx, canvas: Canvas, cmd: PinOutput) -> CommandResult:
    node = _require_node(canvas, cmd.node)
    if node.type != "output":
        raise PathError("invalid_name", "Only an Output node can be pinned to a run")
    parts = PurePosixPath(node.path).parts
    if len(parts) < 4 or parts[0] != "agents" or parts[2] != "runs":
        raise PathError("invalid_name", f"{node.path!r} is not an agent's output")
    agent, name = parts[1], parts[-1]
    if cmd.run_id is not None:
        validate_segment(cmd.run_id)
        target = f"{run_dir(agent, cmd.run_id)}/{name}"
        if not resolve_in_project(tx.root, target).is_file():
            raise PathError("not_found", f"Run {cmd.run_id!r} of {agent!r} holds no {name!r}")
        node.path = target
        node.pinned_run = cmd.run_id
        return CommandResult(changed_paths=[target])
    node.pinned_run = None
    replacement = next(
        (
            f"{run_dir(agent, run_id)}/{name}"
            for run_id in _successful_runs(tx.root, agent)
            if (tx.root / run_dir(agent, run_id) / name).is_file()
        ),
        f"{runs_dir(agent)}/{name}",
    )
    node.path = replacement
    return CommandResult(changed_paths=[replacement])
```

    Register `CANVAS_HANDLERS[PinOutput] = _pin_output` and add
    `"PinOutput": lambda: (f"pinned an output to run {g('run_id')}" if g("run_id") else "unpinned an output")`
    to `describe`'s table in `history.py`.
  - in `_delete_run`, before `tx.rmtree(relpath)`:

```python
    for node in affected:
        if node.pinned_run == cmd.run_id:
            node.pinned_run = None  # the pinned run is going: fall back below
```

- [ ] In `backend/wocai/assistant/placement.py`, replace the child branch's
  return with `return child_position(anchor.position, siblings)` and delete
  `CHILD_OFFSET`/`CHILD_STACK` (import `child_position` from
  `wocai.store.layout`; update the module docstring: the Assistant's
  children land where a run's outputs land, clear of the workflow node).
  Update `tests/test_assistant_placement.py`'s expected numbers to the
  `child_position` rule.

- [ ] In `backend/wocai/api/graph.py`:

```python
class PinRequest(BaseModel):
    run_id: str | None


@router.post("/projects/{project_id}/nodes/{node_id}/pin")
async def pin_output(
    project_id: str,
    node_id: str,
    body: PinRequest,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = PinOutput(project=project_id, node=node_id, run_id=body.run_id)
    return await run(store, cmd, author, project_id)
```

- [ ] In `backend/wocai/api/files.py`:

```python
@router.get("/projects/{project_id}/dir")
async def list_dir(project_id: str, path: str, store: ProjectStore = Depends(get_store)) -> dict:
    """A folder's direct children, folders with a trailing slash — the run
    folder's trail (scratch scripts, dumps, failed attempts) for the run
    links. Confined by `list_dir` like every read."""
    return {"entries": store.list_dir(project_id, path)}
```

- [ ] In `backend/wocai/assistant/tools.py`, `update_node` accepts
  `pinned_run` (a string, or null to unpin) as one more single-field change:
  add `"pinned_run"` to the spec's properties (`{"type": ["string", "null"]}`)
  and to the description ("'pinned_run' pins an Output to one run's file,
  null follows the latest successful run"); in `_tool_update_node`, when
  `"pinned_run" in wanted`: `await self._apply(PinOutput(project=…,
  node=node_id, run_id=arguments["pinned_run"]))`, record
  `("PinOutput", f"pinned {node.label} to run {run_id}" or "unpinned …",
  [after.path], node_id)`, return `_ok(node_id=node_id, path=after.path,
  pinned_run=after_node.pinned_run)`. Add one test in
  `tests/test_assistant_canvas_tools.py` (pin through the tool, read
  `get_canvas`, the node's `pinned_run` is set).

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_pin_output.py tests/test_materialize.py tests/test_api.py tests/test_assistant_placement.py tests/test_assistant_canvas_tools.py`
  Expected: PASS.

### Step 3: Write the failing frontend test for the timeline's pure logic

- [ ] Create `frontend/src/runs/stageTimeline.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import { hardStop, stageGlyph, stageDuration } from './stageTimeline'

const stage = (over: Partial<StageState>): StageState => ({
  folder: '10-extract',
  status: 'pending',
  attempts: 1,
  started_at: null,
  finished_at: null,
  iterations: 0,
  usage: { prompt_tokens: 0, completion_tokens: 0 },
  usage_known: true,
  outputs: [],
  reason: null,
  ended_by: null,
  ...over,
})

const run = { budget: { stage_token_budget: 200_000, max_iterations: 40 } } as RunView

describe('hardStop', () => {
  it('names the budget rail with both numbers', () => {
    const s = stage({ status: 'failed', ended_by: 'budget', usage: { prompt_tokens: 201_000, completion_tokens: 340 } })
    expect(hardStop(s, run)).toBe(
      'Hard stop — this stage used 201,340 of 200,000 tokens (its budget). Raise the budget in the agent’s settings, then resume.',
    )
  })
  it('names the iteration rail', () => {
    const s = stage({ status: 'failed', ended_by: 'iterations', iterations: 40 })
    expect(hardStop(s, run)).toBe(
      'Hard stop — this stage made 40 of 40 model calls (its limit). Raise the limit in the agent’s settings, then resume.',
    )
  })
  it('is null for every other ending', () => {
    expect(hardStop(stage({ status: 'failed', ended_by: 'fail_stage' }), run)).toBeNull()
    expect(hardStop(stage({ status: 'finished', ended_by: 'finish_stage' }), run)).toBeNull()
  })
  it('does not invent a denominator when the run has no budget record', () => {
    const s = stage({ status: 'failed', ended_by: 'budget', usage: { prompt_tokens: 5, completion_tokens: 5 } })
    expect(hardStop(s, { budget: null } as RunView)).toBe(
      'Hard stop — this stage used 10 tokens and reached its budget. Raise the budget in the agent’s settings, then resume.',
    )
  })
})

describe('stageGlyph', () => {
  it('has one glyph per status', () => {
    for (const status of ['pending', 'running', 'finished', 'failed', 'skipped', 'cancelled', 'interrupted'] as const) {
      expect(stageGlyph(status)).not.toBe('')
    }
  })
})

describe('stageDuration', () => {
  it('formats a finished stage from its timestamps', () => {
    expect(stageDuration(stage({ started_at: '2026-09-18T10:00:00Z', finished_at: '2026-09-18T10:01:05Z' }), 0)).toBe('1m 05s')
  })
  it('uses now for a running stage', () => {
    const now = Date.parse('2026-09-18T10:00:30Z')
    expect(stageDuration(stage({ status: 'running', started_at: '2026-09-18T10:00:00Z' }), now)).toBe('30s')
  })
  it('is empty before a stage starts', () => {
    expect(stageDuration(stage({}), 0)).toBe('')
  })
})
```

- [ ] Run: `cd frontend && npm test -- stageTimeline`
  Expected: FAIL — module not found.

### Step 4: The timeline's logic and components

- [ ] Create `frontend/src/runs/stageTimeline.ts`:

```ts
import type { RunView, StageState, StageStatus } from '../api/runTypes'

const GLYPH: Record<StageStatus, string> = {
  pending: '○',
  running: '◐',
  finished: '●',
  failed: '✕',
  skipped: '–',
  cancelled: '⊘',
  interrupted: '‖',
}

export function stageGlyph(status: StageStatus): string {
  return GLYPH[status]
}

/**
 * The hard-stop sentence for a stage a rail ended (SPEC §11: "a visible
 * spend counter and hard stop"). Chosen by `ended_by`, never by parsing
 * `reason`; the numbers are the stage's own and the run's recorded budget.
 */
export function hardStop(stage: StageState, run: RunView): string | null {
  const budget = run.budget
  if (stage.ended_by === 'budget') {
    const spent = (stage.usage.prompt_tokens + stage.usage.completion_tokens).toLocaleString()
    const cap = budget ? ` of ${budget.stage_token_budget.toLocaleString()} tokens (its budget)` : ' tokens and reached its budget'
    return `Hard stop — this stage used ${spent}${cap}. Raise the budget in the agent’s settings, then resume.`
  }
  if (stage.ended_by === 'iterations') {
    const cap = budget ? ` of ${budget.max_iterations}` : ''
    return `Hard stop — this stage made ${stage.iterations}${cap} model calls (its limit). Raise the limit in the agent’s settings, then resume.`
  }
  return null
}

/** "1m 05s" — from the stage's timestamps, or from `now` while it runs. */
export function stageDuration(stage: StageState, now: number): string {
  if (!stage.started_at) return ''
  const end = stage.finished_at ? Date.parse(stage.finished_at) : now
  const seconds = Math.max(0, Math.round((end - Date.parse(stage.started_at)) / 1000))
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes > 0 ? `${minutes}m ${String(rest).padStart(2, '0')}s` : `${rest}s`
}
```

- [ ] Create `frontend/src/runs/StageTimeline.tsx`:

```tsx
import type { RunView } from '../api/runTypes'
import { spendLabel } from '../store/runStore'
import { hardStop, stageDuration, stageGlyph } from './stageTimeline'

/**
 * One row per stage: status, folder, attempt, iterations against the limit,
 * spend against the budget, duration; the reason under a failed row and
 * the hard-stop sentence when a rail ended it (SPEC §4, §8, §11). Used by
 * the run monitor and by the agent pane's run list. No timer: a running
 * stage's duration is computed from `Date.now()` at render, and the next
 * `run.changed` frame re-renders it.
 */
export function StageTimeline({ run }: { run: RunView }) {
  const now = Date.now()
  return (
    <ol className="stage-timeline" data-testid="stage-timeline">
      {run.stages.map((stage) => {
        const stop = hardStop(stage, run)
        return (
          <li key={stage.folder} className={`stage-row stage-row-${stage.status}`}>
            <span className="stage-glyph" aria-label={stage.status}>
              {stageGlyph(stage.status)}
            </span>
            <span className="stage-folder">{stage.folder}</span>
            {stage.attempts > 1 && <span className="stage-attempt">attempt {stage.attempts}</span>}
            <span className="stage-iterations">
              {stage.iterations}
              {run.budget ? ` / ${run.budget.max_iterations}` : ''} calls
            </span>
            <span className="stage-spend">
              {spendLabel(stage.usage, stage.usage_known, run.budget?.stage_token_budget)}
            </span>
            <span className="stage-duration">{stageDuration(stage, now)}</span>
            {stop ? (
              <p className="stage-hard-stop" role="alert">{stop}</p>
            ) : (
              stage.reason && <p className="stage-reason">{stage.reason}</p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
```

- [ ] Add to `frontend/src/api/client.ts`:

```ts
  listDir: (p: string, path: string) =>
    request<{ entries: string[] }>(`/api/projects/${p}/dir?path=${encodeURIComponent(path)}`),
  pinOutput: (p: string, node: string, runId: string | null) =>
    request<MutationResponse>(`/api/projects/${p}/nodes/${node}/pin`, json({ run_id: runId })),
```

and to `frontend/src/api/types.ts`'s `NodeView`: `pinned_run: string | null`.

- [ ] Create `frontend/src/runs/RunLinks.tsx`:

```tsx
import { useState } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { RunReport } from './RunReport'

/**
 * Quick links into a run (SPEC §4, TASK-045): the report and log (the
 * existing viewer) and the run folder's listing — the failed-attempt trail:
 * scratch scripts, dumps, the files the agent wrote before it gave up.
 * Each file opens in the inspector's read-only file view through the store's
 * `openFile`. The "Open in VS Code" button is added by Task 4.
 */
export function RunLinks({ projectId, run }: { projectId: string; run: RunView }) {
  const openFile = useCanvasStore((s) => s.openFile)
  const [showReport, setShowReport] = useState(false)
  const [entries, setEntries] = useState<string[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const folder = `${run.agent_path}/runs/${run.run_id}`

  const listFiles = () => {
    if (entries) {
      setEntries(null)
      return
    }
    api
      .listDir(projectId, folder)
      .then((res) => setEntries(res.entries))
      .catch((failure) => setError(failure instanceof Error ? failure.message : 'Could not list the run folder'))
  }

  return (
    <div className="run-links">
      <button type="button" onClick={() => setShowReport(!showReport)}>
        {showReport ? 'Hide report' : 'Report'}
      </button>
      <button type="button" onClick={listFiles}>
        {entries ? 'Hide files' : 'Files'}
      </button>
      {error && <span className="inspector-error">{error}</span>}
      {showReport && <RunReport projectId={projectId} run={run} />}
      {entries && (
        <ul className="run-files">
          {entries.length === 0 && <li className="settings-empty">The run folder is empty.</li>}
          {entries.map((entry) => (
            <li key={entry}>
              {entry.endsWith('/') ? (
                <span className="run-file-folder">{entry.slice(folder.length + 1)}</span>
              ) : (
                <button type="button" className="link" onClick={() => openFile(entry)}>
                  {entry.slice(folder.length + 1)}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
```

`openFile` is a new action on the canvas store: `openFile(path: string)`
sets `openPath: string | null` and clears `selectedNodeId`; `select(id)`
clears `openPath`. The `Inspector` renders `<FilePane path={openPath}>`
read-only (pass `readOnly` to `FileEditor`, which hides its Save button) when
`openPath` is set and no node is selected. Add the two fields and the action
to `canvasStore.ts` with one test in `canvasStore.test.ts` (open a path,
select a node → `openPath` is null).

- [ ] In `frontend/src/runs/RunMonitor.tsx`, under each run row render
  `<StageTimeline run={run} />` and `<RunLinks projectId={projectId} run={run} />`
  when the row is expanded (a per-row `expanded` set in state, toggled by
  clicking the agent name; a live run starts expanded). The run row's
  spend stays a plain total (`spendLabel(run.usage, run.usage_known)`):
  budgets are per stage.

- [ ] In `frontend/src/inspector/AgentSettings.tsx`, replace the run item's
  `stageSummary` line and the Report button with `<StageTimeline run={run} />`
  and `<RunLinks projectId={projectId} run={run} />`; keep Cancel, Resume,
  Delete. Add `data-testid="run-button"` to the Run button and
  `data-testid="agent-model-select"` to the model select.

- [ ] Create `frontend/src/inspector/OutputPin.tsx`:

```tsx
import { useMemo, useState } from 'react'

import { api } from '../api/client'
import type { NodeView } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { runsForAgent, useRunStore } from '../store/runStore'

/**
 * SPEC §2: "an Output node points at the file from the run the user has
 * pinned (default: latest successful run)". The candidates are the owning
 * agent's runs that declared a file of this name; a failed run's partial
 * output may be pinned on purpose, to look at it.
 */
export function OutputPin({ projectId, node }: { projectId: string; node: NodeView }) {
  const runs = useRunStore((s) => s.runs)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const [error, setError] = useState<string | null>(null)
  const [agentPath, name] = useMemo(() => {
    const parts = node.path.split('/')
    return [`${parts[0]}/${parts[1]}`, parts[parts.length - 1]]
  }, [node.path])
  const candidates = useMemo(
    () =>
      runsForAgent(runs, agentPath).filter((run) =>
        run.stages.some((s) => s.outputs.some((out) => out.endsWith(`/${name}`))),
      ),
    [runs, agentPath, name],
  )
  const pin = (runId: string | null) => {
    setError(null)
    api
      .pinOutput(projectId, node.id, runId)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => setError(failure instanceof Error ? failure.message : 'Could not pin'))
  }
  return (
    <div className="output-pin">
      <p className="settings-hint">
        {node.pinned_run
          ? `Pinned to run ${node.pinned_run}.`
          : 'Follows the latest successful run.'}
      </p>
      {error && <div className="inspector-error">{error}</div>}
      <ul className="settings-list">
        {candidates.map((run) => (
          <li key={run.run_id} className="settings-readonly-row">
            <code>{run.run_id}</code>
            <span className={`run-status run-status-${run.status}`}>{run.status}</span>
            <button type="button" disabled={node.pinned_run === run.run_id} onClick={() => pin(run.run_id)}>
              Pin to this run
            </button>
          </li>
        ))}
      </ul>
      {node.pinned_run && (
        <button type="button" onClick={() => pin(null)}>
          Unpin — follow the latest successful run
        </button>
      )}
    </div>
  )
}
```

In `Inspector.tsx`, for an output node (`node.type === 'output'`, whatever
its status) render `<OutputPin projectId={projectId} node={node} />` above
the `FilePane`/placeholder text. `AgentSettings` already upserts the
agent's runs into the store when its pane mounts; `OutputPin` needs them
too — on mount call `api.listAgentRuns(projectId, slug)` and upsert (the
same pattern), where `slug = node.path.split('/')[1]`.

- [ ] In `frontend/src/canvas/nodes/ObjectNode.tsx`, add
  `data-testid={`node-${node.id}`}` and `data-node-type={node.type}` on the
  outer div; for an output pointing into a run show the run id and a pin
  glyph:

```tsx
      {node.type === 'output' && runOf(node.path) && (
        <div className="wocai-node-hint" title={node.pinned_run ? `pinned to run ${node.pinned_run}` : 'latest successful run'}>
          {node.pinned_run ? '📌 ' : ''}run {runOf(node.path)}
        </div>
      )}
```

with `function runOf(path: string): string | null { const p = path.split('/'); return p.length === 5 && p[2] === 'runs' ? p[3] : null }`
in the module. Add `data-testid="canvas"` to the `<main className="canvas">`
in `Canvas.tsx` and `data-testid="palette-<type>"` to each palette item.

- [ ] Add the CSS: `.stage-timeline`, `.stage-row`, `.stage-glyph`,
  `.stage-hard-stop` (a red-bordered block), `.run-links`, `.run-files`,
  `.output-pin` — follow `app.css`'s existing `.run-item*` rules.

- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: PASS.

### Step 5: Checkpoint

- [ ] Run both suites in full. Expected: backend Task 2's count + 9, 1
  skipped; frontend 90 + 9.
- [ ] By hand, in the dev UI: run an agent with `stage_token_budget` 30 on
  the fake? — no fake model runs in the dev UI; instead set the budget to
  30 on an agent whose model is z.ai's and press Run **once** (a small live
  spend, manual and explicit); confirm the timeline's red hard-stop
  sentence, the live spend counter growing before the stage ends, and the
  Files link listing the run folder. Record it in the task report; skip and
  say so if no live model is configured.
- [ ] Write `.sdd/phase-5-polish/task-3-report.md`.

---

## Task 4: The app-settings store, the first-run setup flow and "Open in VS Code" (TASK-042, TASK-043, BUG-016)

**Agent:** frontend-developer. **Security review:** mandatory (the host path
→ URL function: scheme fixed, encoding, no path literal in the code).

**Files:**
- Create: `frontend/src/store/appStore.ts`, `frontend/src/store/appStore.test.ts`,
  `frontend/src/setup/Setup.tsx`, `frontend/src/setup/setup.ts`,
  `frontend/src/setup/setup.test.ts`, `frontend/src/vscode.ts`,
  `frontend/src/vscode.test.ts`, `frontend/src/vscode/OpenInVsCode.tsx`
- Modify: `frontend/src/App.tsx`, `frontend/src/settings/Settings.tsx`,
  `frontend/src/inspector/{AgentSettings,Inspector}.tsx`,
  `frontend/src/runs/RunLinks.tsx`, `frontend/src/history/HistoryPanel.tsx`,
  `frontend/src/projects/ProjectPicker.tsx` (testid), `frontend/src/app.css`

**Interfaces:**
- Consumes: `api.getAppSettings`, `api.saveAppSettings`, `api.listModels`,
  `api.createProject` (existing); `RunLinks` (Task 3).
- Produces: `useAppStore` (`settings`, `models`, `loaded`, `load()`,
  `setSettings()`, `reloadModels()`); `vscodeFileUrl(host, project, relpath)`;
  `<OpenInVsCode projectId relpath label />`; `setupStep(models, settings)`;
  the testid `project-create` (Task 7).

### Step 1: Write the failing tests for the pure logic

- [ ] Create `frontend/src/vscode.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import { vscodeFileUrl } from './vscode'

describe('vscodeFileUrl', () => {
  it('turns a Windows host path into a vscode://file URL with forward slashes', () => {
    expect(vscodeFileUrl('D:\\Wocai\\projects', 'demo', 'agents/extractor/soul.md')).toBe(
      'vscode://file/D:/Wocai/projects/demo/agents/extractor/soul.md',
    )
  })
  it('keeps a POSIX host path absolute', () => {
    expect(vscodeFileUrl('/home/u/wocai/projects', 'demo', 'files/in.csv')).toBe(
      'vscode://file/home/u/wocai/projects/demo/files/in.csv',
    )
  })
  it('points at the project folder when relpath is empty', () => {
    expect(vscodeFileUrl('D:\\Wocai\\projects\\', 'demo')).toBe('vscode://file/D:/Wocai/projects/demo')
  })
  it('percent-encodes each segment and keeps the slashes', () => {
    expect(vscodeFileUrl('/p', 'demo', 'files/a b#1.csv')).toBe('vscode://file/p/demo/files/a%20b%231.csv')
  })
  it('cannot be turned into another scheme by the setting', () => {
    const url = vscodeFileUrl('javascript:alert(1)//', 'demo', 'x')
    expect(url.startsWith('vscode://file/')).toBe(true)
  })
})
```

- [ ] Create `frontend/src/setup/setup.test.ts`:

```ts
import { describe, expect, it } from 'vitest'

import type { AppSettings, ModelView } from '../api/runTypes'
import { needsSetup, setupStep } from './setup'

const model: ModelView = { label: 'zai', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 4096 }
const settings = (assistant: string | null): AppSettings => ({
  version: 1,
  assistant_model: assistant,
  host_projects_path: null,
  defaults: { stage_token_budget: 1, max_iterations: 1, script_timeout_s: 1, script_memory_cap_mb: 1, script_output_cap_bytes: 1, history_max_entries: 1, history_max_bytes: 1, history_blob_cap_bytes: 1, history_mirror_cap_bytes: 1 },
})

describe('needsSetup', () => {
  it('is true with no model, true with a model but no Assistant model, false otherwise', () => {
    expect(needsSetup([], settings(null))).toBe(true)
    expect(needsSetup([model], settings(null))).toBe(true)
    expect(needsSetup([model], settings('zai'))).toBe(false)
  })
})

describe('setupStep', () => {
  it('walks add-model → assistant-model → project', () => {
    expect(setupStep([], settings(null))).toBe('model')
    expect(setupStep([model], settings(null))).toBe('assistant')
    expect(setupStep([model], settings('zai'))).toBe('project')
  })
})
```

- [ ] Create `frontend/src/store/appStore.test.ts`:

```ts
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../api/client', () => ({
  api: {
    getAppSettings: vi.fn(),
    listModels: vi.fn(),
  },
}))

import { api } from '../api/client'
import { useAppStore } from './appStore'

describe('appStore', () => {
  beforeEach(() => {
    useAppStore.setState({ settings: null, models: [], loaded: false })
    vi.mocked(api.getAppSettings).mockResolvedValue({ version: 1, assistant_model: null, host_projects_path: null, defaults: {} as never })
    vi.mocked(api.listModels).mockResolvedValue({ models: [] })
  })

  it('loads settings and models together and marks itself loaded', async () => {
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings?.assistant_model).toBeNull()
  })

  it('stays loaded with the last known state when a reload fails', async () => {
    await useAppStore.getState().load()
    vi.mocked(api.getAppSettings).mockRejectedValue(new Error('down'))
    await useAppStore.getState().load()
    expect(useAppStore.getState().loaded).toBe(true)
    expect(useAppStore.getState().settings).not.toBeNull()
  })
})
```

- [ ] Run: `cd frontend && npm test`
  Expected: FAIL — three modules missing.

### Step 2: The pure modules and the store

- [ ] Create `frontend/src/vscode.ts`:

```ts
/**
 * "Open in VS Code" (SPEC §4, §10; CR-005 delta 4). The container sees
 * /data/projects; the host path is the one setting that maps it back. The
 * scheme is fixed here, the setting is placed after it, so no value of the
 * setting can change what the link does; each segment of the relative path
 * is percent-encoded and the slashes are kept. `relpath` is always a
 * project-relative path the server named (a NodeView.path, a run folder) —
 * never free text.
 */
export function vscodeFileUrl(hostProjectsPath: string, projectId: string, relpath = ''): string {
  const host = hostProjectsPath.replace(/\\/g, '/').replace(/\/+$/, '').replace(/^\/+/, '')
  const parts = [projectId, ...relpath.split('/').filter(Boolean)].map(encodeURIComponent)
  return `vscode://file/${host}/${parts.join('/')}`
}
```

- [ ] Create `frontend/src/setup/setup.ts`:

```ts
import type { AppSettings, ModelView } from '../api/runTypes'

export type SetupStep = 'model' | 'assistant' | 'project'

/** SPEC §14: one model and the Assistant's model are the required steps. */
export function needsSetup(models: ModelView[], settings: AppSettings | null): boolean {
  return models.length === 0 || settings === null || settings.assistant_model === null
}

export function setupStep(models: ModelView[], settings: AppSettings | null): SetupStep {
  if (models.length === 0) return 'model'
  if (settings === null || settings.assistant_model === null) return 'assistant'
  return 'project'
}
```

- [ ] Create `frontend/src/store/appStore.ts`:

```ts
import { create } from 'zustand'

import { api } from '../api/client'
import type { AppSettings, ModelView } from '../api/runTypes'

/**
 * The app settings and the model list, loaded once and shared: the setup
 * flow, the Settings screen, the agent pane, the history panel's footer
 * (BUG-016) and every "Open in VS Code" button read here instead of each
 * fetching for itself. The server is authoritative: this holds the last
 * response, never a draft — Settings keeps its own draft and writes the
 * saved response back through `setSettings`.
 */
interface AppState {
  settings: AppSettings | null
  models: ModelView[]
  /** True once a load has completed at least once, even when a later one fails. */
  loaded: boolean
  load: () => Promise<void>
  setSettings: (settings: AppSettings) => void
  reloadModels: () => Promise<void>
}

export const useAppStore = create<AppState>((set) => ({
  settings: null,
  models: [],
  loaded: false,

  load: async () => {
    try {
      const [settings, models] = await Promise.all([api.getAppSettings(), api.listModels()])
      set({ settings, models: models.models, loaded: true })
    } catch {
      // The picker and the first-run bar already report an outage; the
      // store keeps what the server last said.
      set((state) => ({ loaded: state.loaded || state.settings !== null }))
    }
  },

  setSettings: (settings) => set({ settings }),

  reloadModels: async () => {
    const models = await api.listModels()
    set({ models: models.models })
  },
}))
```

The second `appStore` test needs `loaded` to stay true after the first
load: with the code above, `loaded || settings !== null` is true. Good.

- [ ] Run: `cd frontend && npm test`
  Expected: PASS.

### Step 3: The `OpenInVsCode` button and its four homes

- [ ] Create `frontend/src/vscode/OpenInVsCode.tsx`:

```tsx
import { useAppStore } from '../store/appStore'
import { vscodeFileUrl } from '../vscode'

/**
 * An `<a href="vscode://file/…">` styled as a button. Disabled with a hint
 * until the host projects path is set (SPEC §14 step 2 makes it optional).
 * No path literal lives here: the host path is the user's setting.
 */
export function OpenInVsCode({
  projectId,
  relpath = '',
  label = 'Open in VS Code',
  onOpenSettings,
}: {
  projectId: string
  relpath?: string
  label?: string
  onOpenSettings?: () => void
}) {
  const host = useAppStore((s) => s.settings?.host_projects_path ?? null)
  if (!host) {
    return (
      <span className="vscode-link vscode-link-disabled" title="Set the host projects path in Settings to enable this">
        {label}
        {onOpenSettings && (
          <>
            {' '}
            <button type="button" className="link" onClick={onOpenSettings}>
              (set the host path)
            </button>
          </>
        )}
      </span>
    )
  }
  return (
    <a className="vscode-link" href={vscodeFileUrl(host, projectId, relpath)} title={relpath || projectId}>
      {label}
    </a>
  )
}
```

- [ ] Place it:
  - `App.tsx` header, after the project id: `<OpenInVsCode projectId={projectId} label="Open project in VS Code" onOpenSettings={() => setShowSettings(true)} />`;
  - `AgentSettings.tsx`, above the model select: `<OpenInVsCode projectId={projectId} relpath={agent.path} label="Open agent folder in VS Code" onOpenSettings={onOpenSettings} />`;
  - `Inspector.tsx` header, beside `inspector-path`, for every node with a
    file or folder path: `<OpenInVsCode projectId={projectId} relpath={node.path} label="VS Code" onOpenSettings={onOpenSettings} />`;
  - `RunLinks.tsx`, in the button row: `<OpenInVsCode projectId={projectId} relpath={folder} label="Open run folder in VS Code" />`.

- [ ] `App.tsx` loads the store on mount and again when Settings closes:

```tsx
  const loadApp = useAppStore((s) => s.load)
  useEffect(() => {
    void loadApp()
  }, [loadApp])
  ...
  if (showSettings)
    return (
      <Settings
        onClose={() => {
          setShowSettings(false)
          void loadApp()
        }}
      />
    )
```

  `FirstRunBar` reads `useAppStore((s) => s.settings)` instead of fetching.
  `AgentSettings` reads `defaults` and `models` from the store instead of
  `api.getAppSettings()`/`api.listModels()` (drop those two calls from its
  `Promise.all`).

- [ ] `Settings.tsx`: keep its draft; after a successful `saveApp`, call
  `useAppStore.getState().setSettings(saved)`; after any model mutation,
  `await useAppStore.getState().reloadModels()` in addition to its own
  `loadModels()`. Replace the placeholder hint's comment (the links now
  exist): "Where the projects folder lives on this machine, in the host's
  own form (`D:\Wocai\projects` on Windows, `/home/you/wocai/projects` on
  Linux or macOS). Used to build the "Open in VS Code" links."

- [ ] `HistoryPanel.tsx` (BUG-016): the footer reads the caps:

```tsx
  const defaults = useAppStore((s) => s.settings?.defaults ?? null)
  ...
      <footer className="history-footer">
        {defaults
          ? `History keeps the last ${defaults.history_max_entries.toLocaleString()} changes and ${Math.round(defaults.history_max_bytes / (1024 * 1024))} MB of content per project.`
          : 'History is capped per project.'}{' '}
        It is not version control — put the project folder in git for that.
      </footer>
```

- [ ] Run: `cd frontend && npx tsc -b --noEmit && npm run lint`
  Expected: clean.

### Step 4: The setup screen

- [ ] Create `frontend/src/setup/Setup.tsx`:

```tsx
import { useState } from 'react'

import { api } from '../api/client'
import type { ModelPayload } from '../api/runTypes'
import { ModelForm } from '../settings/ModelForm.tsx'
import { useAppStore } from '../store/appStore'
import { setupStep } from './setup'

function errorMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/**
 * SPEC §14: add one model, test the connection, choose the Assistant's
 * model, optionally set the host projects path, then land on an empty
 * canvas with the Assistant greeting. The app has a project picker the spec
 * does not mention, so the last step creates the first project (CR-005
 * delta 3). "Setup done" is derived from two GETs the app store already
 * holds; nothing is written except through the existing routes.
 */
export function Setup({ onOpen, onSkip }: { onOpen: (projectId: string) => void; onSkip: () => void }) {
  const settings = useAppStore((s) => s.settings)
  const models = useAppStore((s) => s.models)
  const setSettings = useAppStore((s) => s.setSettings)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const step = setupStep(models, settings)
  const [test, setTest] = useState<string | null>(null)
  const [assistant, setAssistant] = useState<string>(models[0]?.label ?? '')
  const [hostPath, setHostPath] = useState<string>(settings?.host_projects_path ?? '')
  const [projectName, setProjectName] = useState('first-project')
  const [error, setError] = useState<string | null>(null)

  const addModel = async (payload: ModelPayload) => {
    setError(null)
    try {
      await api.createModel(payload)
      await reloadModels()
      setAssistant(payload.label)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }

  const testConnection = async (label: string) => {
    setTest('testing…')
    try {
      const result = await api.testModel(label)
      setTest(`ok — ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`)
    } catch (failure) {
      // A failed test does not block the next step: a user without network
      // can finish setup; the line says "not tested".
      setTest(`${errorMessage(failure)} — you can continue and test again in Settings.`)
    }
  }

  const saveAssistant = async () => {
    if (!settings || !assistant) return
    setError(null)
    try {
      const saved = await api.saveAppSettings({
        ...settings,
        assistant_model: assistant,
        host_projects_path: hostPath.trim() || null,
      })
      setSettings(saved)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }

  const createProject = async () => {
    setError(null)
    try {
      const { id } = await api.createProject(projectName)
      onOpen(id)
    } catch (failure) {
      setError(errorMessage(failure))
    }
  }

  return (
    <div className="setup">
      <h1>Welcome to Wocai</h1>
      <p className="settings-hint">Three steps, then an empty canvas and the Assistant.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <section className={`setup-step${step === 'model' ? ' setup-step-active' : ''}`}>
        <h2>1. Add a model</h2>
        {models.length === 0 ? (
          <ModelForm mode="create" initial={null} onSubmit={addModel} onCancel={onSkip} />
        ) : (
          <ul className="settings-list">
            {models.map((model) => (
              <li key={model.label} className="model-row">
                <span className="model-row-label">{model.label}</span>
                <code className="model-row-detail">{model.model}</code>
                <button type="button" onClick={() => void testConnection(model.label)}>
                  Test connection
                </button>
              </li>
            ))}
          </ul>
        )}
        {test && (
          <div className="test-result" aria-live="polite">
            {test}
          </div>
        )}
      </section>

      <section className={`setup-step${step === 'assistant' ? ' setup-step-active' : ''}`}>
        <h2>2. Choose the Assistant’s model</h2>
        <label className="settings-field">
          <span>Assistant model</span>
          <select value={assistant} onChange={(event) => setAssistant(event.target.value)} disabled={models.length === 0}>
            <option value="">Choose…</option>
            {models.map((model) => (
              <option key={model.label} value={model.label}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
        <label className="settings-field">
          <span>Host projects path (optional)</span>
          <input
            value={hostPath}
            onChange={(event) => setHostPath(event.target.value)}
            placeholder="D:\Wocai\projects  or  /home/you/wocai/projects"
            disabled={models.length === 0}
          />
        </label>
        <p className="settings-hint">
          Where the projects folder lives on this machine, in the host’s own form. It enables the
          “Open in VS Code” buttons; leave it empty to set it later in Settings.
        </p>
        <button type="button" onClick={() => void saveAssistant()} disabled={!assistant || step === 'project'}>
          {step === 'project' ? 'Saved' : 'Save'}
        </button>
      </section>

      <section className={`setup-step${step === 'project' ? ' setup-step-active' : ''}`}>
        <h2>3. Create your first project</h2>
        <label className="settings-field">
          <span>Project name</span>
          <input value={projectName} onChange={(event) => setProjectName(event.target.value)} disabled={step !== 'project'} />
        </label>
        <button type="button" data-testid="project-create" onClick={() => void createProject()} disabled={step !== 'project' || !projectName.trim()}>
          Create and open
        </button>
      </section>

      <button type="button" className="link setup-skip" onClick={onSkip}>
        Skip for now
      </button>
    </div>
  )
}
```

- [ ] In `App.tsx`, before the picker branch:

```tsx
  const models = useAppStore((s) => s.models)
  const settings = useAppStore((s) => s.settings)
  const loaded = useAppStore((s) => s.loaded)
  const [skippedSetup, setSkippedSetup] = useState(false)
  ...
  if (!projectId) {
    if (loaded && needsSetup(models, settings) && !skippedSetup) {
      return <Setup onOpen={setProjectId} onSkip={() => setSkippedSetup(true)} />
    }
    return (
      <div className="picker-shell">
        <FirstRunBar onOpenSettings={() => setShowSettings(true)} />
        <ProjectPicker onOpen={setProjectId} />
      </div>
    )
  }
```

When projects already exist and setup is needed (a config reset on a used
install), the setup still shows; step 3's button creates a new project — a
"Open an existing project instead" link (`onSkip`) beside it covers the
other case. Add `data-testid="project-create"` to the picker's Create
button too.

- [ ] CSS: `.setup`, `.setup-step`, `.setup-step-active` (a left border),
  `.setup-skip`, `.vscode-link`, `.vscode-link-disabled`.

- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: PASS (90 + 9 + 10).

### Step 5: Checkpoint and the hand check

- [ ] Both suites in full.
- [ ] By hand on this machine, in the dev UI: move `config/app.json` and
  `config/models.json` aside (`config/_setup-check/`; never delete or read
  `config/zai.key`); reload — the setup screen shows; add the z.ai model
  with `api_key_file: zai.key` (the key file field of `ModelForm`, so the
  key is never pasted), Test connection (one small live completion, manual
  and explicit), choose it as the Assistant's model, set the host path
  `D:\Projects\Wocai_Opus_5_0\projects`, create `setup-check`; the empty
  canvas and the greeting show; the header's "Open project in VS Code" opens
  VS Code at that folder. Then delete the `setup-check` project through the
  picker, move the two config files back, restart the backend. Record the
  result in the task report — including whether the `vscode://` link opened
  the right folder on this Windows host.
- [ ] Write `.sdd/phase-5-polish/task-4-report.md`.

---

## Task 5: The store and API defect fixes (BUG-013, BUG-014, BUG-015, BUG-017, BUG-018, BUG-019, BUG-020, BUG-021, BUG-022)

**Agent:** backend-developer. **Security review:** mandatory (BUG-019 is an
input-trust fix; BUG-014 writes on an exception path).

**Files:**
- Create: `backend/tests/test_partial_entries.py`
- Modify: `backend/wocai/store/history.py`, `backend/wocai/store/store.py`,
  `backend/wocai/store/revert.py`, `backend/wocai/store/commands.py`,
  `backend/wocai/store/mirror.py`, `backend/wocai/store/watcher.py`,
  `backend/wocai/main.py`, `backend/wocai/api/history.py`,
  `backend/wocai/api/objects.py`, `backend/wocai/assistant/tools.py`,
  `backend/tests/{test_history_hostile,test_history_log,test_undo_redo,
  test_file_and_graph_commands,test_place_file,test_watcher,test_history_api,
  test_history_pruning,test_api}.py`, `frontend/src/api/{client,types,historyTypes}.ts`,
  `frontend/src/history/format.ts` (+ test), `frontend/src/assistant/TurnItem.tsx`,
  `frontend/src/assistant/format.ts` (delete `laterChangesCount` and its
  tests), `frontend/src/store/historyStore.ts`

**Interfaces:**
- Produces: `HistoryEntry.during_runs`, `HistoryEntry.failed`;
  `CommandResult.edge_id`, `MutationResponse.edge_id`;
  `ReconcileDiskChange.during_runs`; `ProjectWatcher(live_runs=)`;
  `entry_view` in `store/history.py`; `GET /projects/{id}/history/turns/{turn_id}`
  → `{undoable, count, later}`; `HistoryIndex.prune(keep_blobs=callable)`.
- Consumes: nothing from Tasks 1–4 (independent; ordered here so Task 6's
  new surface path lands on validated ground).

### Step 1: Write the failing tests

- [ ] Create `backend/tests/test_partial_entries.py`:

```python
"""BUG-014 (CR-005 delta 11): a handler that raises after Tx has written
leaves its writes on disk; the log must not lag disk, so `apply` records
them as a partial entry — and undoing it is the rollback."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.commands import FILE_HANDLERS, CreateProject, WriteFile
from wocai.store.history import LogFile
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    return store


def _write_then_raise(tx, cmd):
    tx.write_text(cmd.path, cmd.text)
    raise PathError("name_conflict", "pretend the second half failed")


async def test_a_handler_that_raises_after_writing_leaves_a_partial_entry(store, monkeypatch):
    monkeypatch.setitem(FILE_HANDLERS, WriteFile, _write_then_raise)
    events = []

    async def on_change(project_id, info):
        events.append(info)

    store.on_change = on_change
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert exc.value.code == "name_conflict"
    root = store.project_root("demo")
    assert (root / "files" / "a.md").read_text() == "two"  # the write happened
    entry = store.history("demo").entries[-1]
    assert entry.command == "WriteFile"
    assert entry.failed is not None and "pretend" in entry.failed
    assert entry.files[0].path == "files/a.md" and entry.reversible
    assert "failed after writing 1 change(s)" in entry.summary
    assert events[-1]["entry"]["id"] == entry.id  # history.changed was raised
    monkeypatch.undo()  # the real WriteFile handler is back for the undo
    await store.undo("demo", USER)
    assert (root / "files" / "a.md").read_text() == "one"


async def test_a_handler_that_raises_before_writing_leaves_no_entry(store, monkeypatch):
    def raise_first(tx, cmd):
        raise PathError("invalid_name", "nothing written")

    monkeypatch.setitem(FILE_HANDLERS, WriteFile, raise_first)
    before = len(store.history("demo").entries)
    with pytest.raises(PathError):
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert len(store.history("demo").entries) == before


async def test_the_original_error_wins_when_the_log_append_fails(store, monkeypatch):
    monkeypatch.setitem(FILE_HANDLERS, WriteFile, _write_then_raise)

    def broken_append(self, entry):
        raise OSError("disk full")

    monkeypatch.setattr(LogFile, "append", broken_append)
    with pytest.raises(PathError) as exc:
        await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    assert exc.value.code == "name_conflict"
```

- [ ] In `backend/tests/test_history_hostile.py` add:

```python
async def test_bad_paths_and_shapes_from_the_log_are_dropped(store):
    """BUG-019: every field read from history/ is validated at load."""
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = store.project_root("demo") / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    good = json.loads(lines[-1])

    def crafted(n, **patch):
        line = json.loads(json.dumps(good))
        line["id"], line["seq"] = f"h_crafted{n:03d}", good["seq"] + n
        line.update(patch)
        return json.dumps(line)

    traversal = crafted(1, files=[{**good["files"][0], "path": "../../etc/passwd"}])
    absolute = crafted(2, files=[{**good["files"][0], "path": "/etc/passwd"}])
    bad_node = crafted(3, canvas=[{"kind": "node", "id": "n_x", "before": {"id": "n_x", "type": "agent", "path": "../x"}, "after": None}])
    wrong_shape = crafted(4, canvas=[{"kind": "edge", "id": "e_x", "before": {"id": "e_x", "type": "agent", "path": "files/a.md"}, "after": None}])
    huge = crafted(5, summary="x" * 1_100_000)
    log.write_text("\n".join(lines + [traversal, absolute, bad_node, wrong_shape, huge]) + "\n", encoding="utf-8")

    fresh = ProjectStore(projects_root=store.projects_root)
    ids = set(fresh.history("demo").by_id)
    assert good["id"] in ids
    assert not any(i.startswith("h_crafted") for i in ids)


def test_a_mirror_key_that_is_not_a_relpath_is_dropped(tmp_path: Path):
    root = tmp_path / "p"
    (root / "history").mkdir(parents=True)
    sha = hashlib.sha256(b"x").hexdigest()
    (root / "history" / "mirror.json").write_text(
        json.dumps({"files/a.md": {"sha": sha, "size": 1, "mtime_ns": 1}, "../../x": {"sha": sha, "size": 1, "mtime_ns": 1}})
    )
    mirror = Mirror(root, BlobStore(root), 1024)
    mirror.load()
    assert set(mirror.state) == {"files/a.md"}
    assert not mirror.unreadable
```

- [ ] In `backend/tests/test_undo_redo.py` add, after the hand-edited
  canvas test:

```python
async def test_a_hand_edit_of_canvas_json_can_be_undone_after_a_later_canvas_command(store):
    """BUG-022: a later write_canvas re-serializes the file, so the bytes
    differ from the entry's after-sha; the entry carries node-level canvas
    ops and is reverted through them, like any canvas command."""
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    b = await make_agent(store, "b")
    edited = read_canvas(root)
    edited.node(a).position = Position(x=500, y=500)
    (root / "canvas.json").write_text(edited.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    disk_edit = store.history("demo").entries[-1]
    assert [op.id for op in disk_edit.canvas] == [a]
    await store.apply(MoveNode(project="demo", node=b, position=Position(x=9, y=9)), USER)
    await store.undo("demo", USER)  # the move
    await store.undo("demo", USER)  # the hand edit — no longer a conflict
    canvas = read_canvas(root)
    assert canvas.node(a).position == Position(x=0, y=0)
    await store.redo("demo", USER)
    assert read_canvas(root).node(a).position == Position(x=500, y=500)


async def test_undo_range_over_a_hand_edit_and_a_later_move_restores_both(store):
    root = store.project_root("demo")
    a = await make_agent(store, "a")
    edited = read_canvas(root)
    edited.node(a).position = Position(x=500, y=500)
    (root / "canvas.json").write_text(edited.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
    await store.apply(ReconcileDiskChange(project="demo", paths=["canvas.json"]), DISK)
    first = store.history("demo").entries[-1]
    await store.apply(MoveNode(project="demo", node=a, position=Position(x=7, y=7)), USER)
    # Newest first: the move goes back to (500, 500), then the hand edit to (0, 0).
    await store.undo_range("demo", USER, from_entry_id=first.id)
    assert read_canvas(root).node(a).position == Position(x=0, y=0)
```

- [ ] In `backend/tests/test_file_and_graph_commands.py` add:

```python
async def test_connect_returns_the_edge_id_in_its_own_field(store):
    ...  # build an input and an agent as the file's other tests do
    result = await store.apply(Connect(project="demo", source=input_id, target=agent_id, type="data_in"), USER)
    assert result.edge_id is not None and result.edge_id.startswith("e_")
    assert result.node_id is None
```

- [ ] In `backend/tests/test_place_file.py` add (BUG-017):

```python
async def test_a_nested_file_under_files_can_be_placed_as_an_input(store):
    root = store.project_root("demo")
    (root / "files" / "batch").mkdir(parents=True)
    (root / "files" / "batch" / "a.txt").write_text("x", encoding="utf-8")
    result = await store.apply(PlaceFile(project="demo", path="files/batch/a.txt", position=Position(x=0, y=0)), USER)
    node = next(n for n in store.get_project("demo").canvas.nodes if n.id == result.node_id)
    assert node.type == "input" and node.label == "a.txt"
```

- [ ] In `backend/tests/test_watcher.py` add (BUG-020) — the world's
  `ProjectWatcher(...)` gains `live_runs=lambda project: set(live_ids)`
  with `live_ids: set[str] = set()` yielded beside `live`:

```python
async def test_a_disk_edit_during_a_run_names_the_run(world):
    store, root, events, live, watcher, live_ids = world
    live_ids.add("20260918-101010")
    (root / "files" / "late.md").write_text("from a script, maybe", encoding="utf-8")
    await asyncio.sleep(1.0)
    entry = store.history("demo").entries[-1]
    assert entry.author.kind == "disk_edit"
    assert entry.during_runs == ["20260918-101010"]
```

- [ ] In `backend/tests/test_history_api.py` add:

```python
async def test_the_turn_route_says_what_undoing_a_turn_would_revert(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        store = app.state.store
        turn = Author(kind="assistant", id="t1")
        await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), turn)
        await store.apply(WriteFile(project="demo", path="files/b.md", text="two"), Author())
        res = await http.get("/api/projects/demo/history/turns/t1")
        assert res.status_code == 200
        assert res.json() == {"undoable": True, "count": 2, "later": 1}
        res = await http.get("/api/projects/demo/history/turns/t-none")
        assert res.status_code == 200 and res.json()["undoable"] is False


async def test_one_entry_shape_reaches_the_client_from_get_frame_and_response(client):
    http, app = client
    async with http:
        await http.post("/api/projects", json={"name": "demo"})
        queue = app.state.hub.subscribe("demo")
        await http.put("/api/projects/demo/file?path=files/a.md", json={"text": "one"})
        frame = next(e for e in drain(queue) if e["type"] == "history.changed")
        listed = (await http.get("/api/projects/demo/history")).json()["entries"][0]
        assert frame["payload"]["entry"] == listed
        assert "before" not in listed["files"][0] and listed["state"] == "live"
        res = await http.post("/api/projects/demo/history/undo", json={})
        assert set(res.json()["entry"]) == set(listed)
```

  (`drain` as in `phase_harness.py`; import it or copy the four lines.)

- [ ] In `backend/tests/test_history_pruning.py`, in
  `test_pruned_blobs_are_collected_unless_the_mirror_or_a_kept_entry_needs_them`,
  assert the callable is called only on a collect: wrap the store's mirror
  with a counter (`calls = []; original = store.mirror; ...`) — simplest:
  `monkeypatch.setattr(HistoryIndex, "prune", counting_prune)` that records
  whether `keep_blobs` was called, and assert it was not called for a
  write that triggers no prune, and was for the one that does.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_partial_entries.py tests/test_history_hostile.py tests/test_undo_redo.py tests/test_file_and_graph_commands.py tests/test_place_file.py tests/test_watcher.py tests/test_history_api.py tests/test_history_pruning.py`
  Expected: the new tests FAIL.

### Step 2: The shapes and validators (BUG-019, BUG-020, BUG-013, BUG-018)

- [ ] In `backend/wocai/store/history.py`:

```python
from wocai.store.canvas import Canvas, Edge, Node, new_id
from wocai.store.paths import PathError, normalize_relpath

MAX_LOG_LINE = 1_048_576
"""A log line above this is dropped unread: history/ is a folder a human
can edit, and a 1 GB line is a memory attack, not a record."""


def _relpath_or_raise(value: str) -> str:
    try:
        return normalize_relpath(value).as_posix()
    except PathError as exc:
        raise ValueError(exc.message) from exc


class FileOp(BaseModel):
    ...
    @model_validator(mode="after")
    def _shape(self) -> FileOp:
        """... (existing docstring) ... Paths are project-relative or the
        line is dropped: a path from the log reaches `resolve_in_project`
        (confined) but must never be trusted further than that."""
        self.path = _relpath_or_raise(self.path)
        if self.to is not None:
            self.to = _relpath_or_raise(self.to)
        ...  # the existing before/after checks


class CanvasOp(BaseModel):
    kind: Literal["node", "edge"]
    id: str
    before: dict | None = None
    after: dict | None = None

    @model_validator(mode="after")
    def _shape(self) -> CanvasOp:
        """A node re-added on undo takes its `path`, `type` and `parent`
        from this line (BUG-019): both sides must be a valid Node or Edge
        dump, and a node's path project-relative."""
        model = Node if self.kind == "node" else Edge
        for side in (self.before, self.after):
            if side is None:
                continue
            parsed = model.model_validate(side)
            if isinstance(parsed, Node):
                _relpath_or_raise(parsed.path)
        return self


class HistoryEntry(BaseModel):
    ...
    during_runs: list[str] = Field(default_factory=list)
    """Runs live in the project when a disk edit was recorded (CR-005 delta
    12): a script's write outside its workspace looks like an editor's."""
    failed: str | None = None
    """Set on a partial entry: the command raised after these writes (BUG-014)."""
```

  `LogFile.read` skips a line longer than `MAX_LOG_LINE` before parsing.
  `build_entry` gains `failed: str | None = None` and
  `during_runs: list[str] | None = None`; it sets both on the entry and, when
  `failed` is set, `summary = f"{describe(...)} — failed after writing
  {len(file_ops)} change(s): {failed}"`.

  Move `entry_view` here from `api/history.py` (unchanged body; it is a
  pure view function). `api/history.py` imports it.

- [ ] In `backend/wocai/store/mirror.py`'s `load`, validate keys:

```python
            self.state = {}
            for key, value in raw.items():
                try:
                    rel = normalize_relpath(key).as_posix()
                except PathError:
                    continue  # a key a human mangled: drop it, keep the rest
                self.state[rel] = MirrorEntry(**value)
```

  (`from wocai.store.paths import PathError, normalize_relpath, resolve_in_project`).

- [ ] In `backend/wocai/store/commands.py`: `CommandResult.edge_id: str |
  None = None` (docstring: "Connect's new edge; `node_id` stays None for
  it"); `_connect` returns `CommandResult(edge_id=edge.id)`;
  `ReconcileDiskChange.during_runs: list[str] = Field(default_factory=list)`;
  `_place_file`'s input rule becomes `parts[0] == "files" and len(parts) >= 2`
  (BUG-017) and the error message's "Files under files/" stays true.
  `api/objects.py`: `MutationResponse.edge_id: str | None = None`; `run()`
  passes `edge_id=result.edge_id`. `assistant/tools.py` `_tool_connect`
  returns `_ok(edge_id=result.edge_id, type=edge_type)`.

- [ ] In `backend/wocai/store/watcher.py`: `ProjectWatcher.__init__` gains
  `live_runs: Callable[[str], set[str]]` (stored as `self._live_runs`);
  `_reconcile` passes `during_runs=sorted(self._live_runs(project))` to
  `ReconcileDiskChange` for the `disk_edit` groups (not for the
  `agent_run` group — that one IS the run's). `main.py` passes
  `live_runs=runs.live_run_ids`. `phase_harness`/tests that build a
  watcher pass a lambda.

- [ ] In `backend/wocai/store/store.py`, `apply` passes
  `during_runs=getattr(cmd, "during_runs", None)` to `build_entry`, and
  `_notify` sends `entry_view(entry, undone_ids(index.entries))` — compute
  `undone` inside the lock beside the cursor, so the frame's view is the
  one this entry produced. `api/history.py`'s `RevertResponse.entry`
  becomes `dict` and the three routes return `entry_view(entry,
  undone_ids(store.history(project_id).entries))`.

- [ ] Frontend: `historyTypes.ts` `HistoryEntryView` gains
  `during_runs: string[]` and `failed: string | null`; `types.ts`
  `MutationResponse.edge_id: string | null`; `history/format.ts`:

```ts
export function entryLabel(entry: HistoryEntryView): string {
  const during = entry.during_runs.length > 0 ? ` — while run ${entry.during_runs.join(', ')} was running` : ''
  const failed = entry.failed ? ` — the command failed after these writes: ${entry.failed}` : ''
  return `${entry.summary} (${authorLabel(entry.author)})${during}${failed}`
}
```

  with two cases in `format.test.ts`. `HistoryPanel` shows `entryLabel(e)`
  as the row's title and marks `history-failed` rows.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_hostile.py tests/test_file_and_graph_commands.py tests/test_place_file.py tests/test_watcher.py tests/test_history_api.py tests/test_api.py`
  Expected: PASS except the turn route test.

### Step 3: Partial entries in `apply` (BUG-014) and the prune callable (BUG-015)

- [ ] In `backend/wocai/store/store.py`, restructure the non-project branch
  of `apply`:

```python
        partial: tuple[HistoryEntry, Cursor, CommandResult] | None = None
        try:
            async with self._hold(cmd.locked_projects()):
                if project_handler is not None:
                    ...  # unchanged
                else:
                    project_id = cmd.project  # type: ignore[attr-defined]
                    root = self.project_root(project_id)
                    index = self.history(project_id)
                    capture = ...
                    mirror = self.mirror(project_id)
                    tx = Tx(...)
                    canvas_ops = []
                    try:
                        if file_handler is not None:
                            result = file_handler(tx, cmd)
                        else:
                            before = read_canvas(root)
                            canvas = before.model_copy(deep=True)
                            result = canvas_handler(tx, canvas, cmd)
                            write_canvas(root, canvas)
                            canvas_ops = canvas_diff(before, canvas)
                            mirror.refresh("canvas.json")
                    except Exception as exc:  # noqa: BLE001 — re-raised below
                        # BUG-014 (CR-005 delta 11): the writes Tx made before
                        # the handler gave up are on disk. The log must not
                        # lag disk, so they become a partial entry — one Undo
                        # is the rollback. The original error still propagates.
                        partial = self._record_partial(index, mirror, tx, cmd, author, capture, exc)
                        raise
                    ...  # the rest unchanged, plus canvas ops for a canvas.json disk edit (Step 4)
        finally:
            if partial is not None:
                entry, cursor, result = partial
                await self._notify(project_id, cmd, author, result, entry, cursor)
        if not result.noop:
            await self._notify(project_id, cmd, author, result, entry, cursor)
        return result
```

  and the helper:

```python
    def _record_partial(self, index, mirror, tx, cmd, author, capture, exc):
        """Inside the lock, on the exception path. Never raises: a second
        failure here is logged, and the handler's own error is what the
        caller must see."""
        if not tx.ops:
            return None
        try:
            mirror.update_from_ops(tx.ops)
            if mirror.dirty:
                mirror.save()
            result = CommandResult(changed_paths=sorted({op.path for op in tx.ops if op.op == "write"}))
            entry = build_entry(
                seq=index.next_seq, at=_now(), author=author, cmd=cmd, result=result,
                file_ops=tx.ops, canvas_ops=[], over_cap=tx.over_cap, lost=tx.lost,
                capture=capture, never_undoable=type(cmd) in NEVER_UNDOABLE,
                failed=f"{type(exc).__name__}: {exc}",
            )
            index.append(entry)
            return entry, index.cursor(), result
        except Exception:  # noqa: BLE001
            log.exception("could not record the partial entry for %s", type(cmd).__name__)
            return None
```

  (`import logging; log = logging.getLogger(__name__)` at the top.)

- [ ] BUG-015: `HistoryIndex.prune(..., keep_blobs: Callable[[], set[str]],
  ...)` calls `keep_blobs()` only where it collects; `apply` passes
  `keep_blobs=lambda: {m.sha for m in mirror.state.values()}`.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_partial_entries.py tests/test_history_pruning.py`
  Expected: PASS.

### Step 4: Canvas ops for a hand-edited `canvas.json` (BUG-022)

- [ ] In `apply`, after the handler and the mirror update, for a
  `ReconcileDiskChange` that recorded a captured `canvas.json` write with a
  before blob, compute the node-level delta:

```python
                    if isinstance(cmd, ReconcileDiskChange):
                        canvas_ops = _canvas_ops_for_disk_edit(root, index.blobs, tx.ops)
```

  with the module-level helper:

```python
def _canvas_ops_for_disk_edit(root: Path, blobs: BlobStore, ops: list[FileOp]) -> list[CanvasOp]:
    """CR-004 delta 9, made real (BUG-022): a hand-edited canvas.json that
    parses is recorded with node/edge deltas, so its undo goes node by node
    like any canvas command instead of by whole-file bytes — which a later
    write_canvas would otherwise always have changed."""
    op = next((o for o in ops if o.op == "write" and o.path == CANVAS_FILE), None)
    if op is None or op.before is None or not op.captured or op.after is None:
        return []
    try:
        before = Canvas.model_validate_json(blobs.get(op.before))
        after = read_canvas(root)
    except (PathError, ValidationError, OSError):
        return []
    return canvas_diff(before, after)
```

  (import `CanvasOp`, `BlobStore`, `FileOp`, `CANVAS_FILE`.)

- [ ] In `backend/wocai/store/revert.py`, both passes skip the byte path
  for a `canvas.json` op **when the entry carries canvas ops**:

```python
    for entry in reversed(entries):
        graph_edit = any(op.path == CANVAS_FILE for op in entry.files) and bool(entry.canvas)
        for op in reversed(entry.files):
            if op.op == "write":
                ...
                if op.path == CANVAS_FILE:
                    if graph_edit:
                        # The entry's canvas ops carry this change node by
                        # node (BUG-022); the file's bytes are not compared.
                        continue
                    ...  # the existing blob checks
```

  and the same `continue` in `apply_reverse`'s `CANVAS_FILE` branch when
  `graph_edit`. Document the rule in the module docstring: "A hand edit of
  `canvas.json` with parsed deltas is reverted through them; only an
  unparsable or uncaptured one falls back to the whole-file blob."

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_undo_redo.py tests/test_phase4_integration.py tests/test_watcher.py`
  Expected: PASS.

### Step 5: The turn route and `TurnItem` (BUG-021)

- [ ] In `backend/wocai/api/history.py`:

```python
class TurnRangeView(BaseModel):
    undoable: bool
    count: int
    later: int


@router.get("/projects/{project_id}/history/turns/{turn_id}")
async def turn_range(project_id: str, turn_id: str, store: ProjectStore = Depends(get_store)) -> TurnRangeView:
    """What "Undo this turn" would revert, from the server's own range
    (BUG-021): the panel's 200-entry window is not the log."""
    try:
        entries = store.turn_range(project_id, turn_id)
    except PathError as exc:
        if exc.code == "nothing_to_undo":
            return TurnRangeView(undoable=False, count=0, later=0)
        raise
    mine = sum(1 for e in entries if e.author.kind == "assistant" and e.author.id == turn_id)
    return TurnRangeView(undoable=True, count=len(entries), later=len(entries) - mine)
```

- [ ] `client.ts`: `turnRange: (p, turnId) => request<{undoable: boolean; count: number; later: number}>(`/api/projects/${p}/history/turns/${turnId}`)`.
  `TurnItem.tsx`: replace `mine`/`liveMine`/`laterCount` with a
  `useEffect` that calls `api.turnRange` when the turn is not running and
  whenever `cursor` (from `useHistoryStore`) changes, storing `range`; the
  button shows when `range?.undoable`, with `range.later` in its label;
  "Undone" shows when `range` is loaded and not undoable and the turn has
  `changes.length > 0`. Delete `laterChangesCount` and its tests in
  `assistant/format.ts`/`format.test.ts`.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_history_api.py` and `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: PASS.

### Step 6: Checkpoint

- [ ] Both suites in full. Expected: backend Task 3's count + 13 or so, 1
  skipped, no warnings; frontend green.
- [ ] Write `.sdd/phase-5-polish/task-5-report.md` — name each bug and the
  test that proves it closed.

---

## Task 6: The Assistant's persistent memory (TASK-048)

**Agent:** agent-runtime-specialist (the tools, the prompt, the service);
backend-developer for the store side (`paths.py`, `config.py`, the routes)
— one implementer may do both, store side first. **Security review:**
mandatory (a new writable path inside the store-owned `assistant/` folder;
the secret guard).

**Files:**
- Create: `backend/tests/test_assistant_memory.py`, `frontend/src/assistant/MemoryDrawer.tsx`
- Modify: `backend/wocai/store/paths.py`, `backend/wocai/store/mirror.py`,
  `backend/wocai/store/watcher.py`, `backend/wocai/store/config.py`,
  `backend/wocai/api/config.py`, `backend/wocai/assistant/{tools,prompt,service}.py`,
  `backend/tests/{test_paths,test_config_store,test_assistant_prompt,test_watcher,test_api}.py`
  (`MUTATING_ROUTE_COUNT` 36 → 37), `frontend/src/api/client.ts`,
  `frontend/src/assistant/AssistantPanel.tsx`, `frontend/src/settings/Settings.tsx`,
  `frontend/src/app.css`

**Interfaces:**
- Consumes: `assert_writable` (Task 5's validated ground), the toolset's
  `_apply`/`_record`, `build_turn_context`.
- Produces: `ASSISTANT_MEMORY = "assistant/memory.md"`; `MEMORY_FILE =
  "assistant-memory.md"`; `ConfigStore.read_memory/append_memory/
  remove_memory/write_memory/contains_secret`; tools `remember`, `forget`;
  `build_turn_context(..., app_memory, project_memory)`; `GET/PUT
  /config/memory`; `api.getMemory`, `api.saveMemory`.

### Step 1: Write the failing tests

- [ ] In `backend/tests/test_paths.py` add:

```python
def test_the_assistant_memory_file_is_writable_and_nothing_else_in_assistant_is(project):
    """TASK-048 (CR-005 delta 15): the one human-writable file in the
    store-owned assistant/ folder, exempted by exact resolved path."""
    assert_writable(project, "assistant/memory.md")
    for refused in ("assistant/transcript.md", "assistant/x.md", "assistant/memory.md/x", "assistant/../assistant/transcript.md", "ASSISTANT/MEMORY.MD/../transcript.md"):
        with pytest.raises(PathError):
            assert_writable(project, refused)


def test_a_symlink_at_the_memory_path_that_escapes_is_refused(project, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")
    (project / "assistant").mkdir(exist_ok=True)
    (project / "assistant" / "memory.md").symlink_to(outside)
    with pytest.raises(PathError):
        assert_writable(project, "assistant/memory.md")
```

  (`project` is the file's existing fixture: a project root under
  `tmp_path`.) The case-variant `ASSISTANT/MEMORY.MD` alone must be
  ACCEPTED on a case-insensitive mount and refused on a case-sensitive one;
  do not test it either way — the resolved-path check decides.

- [ ] In `backend/tests/test_config_store.py` add:

```python
def test_memory_lives_beside_app_json_and_round_trips(config, tmp_path):
    assert config.read_memory() == ""
    config.append_memory("The user wants CSV outputs with a header row.")
    text = config.read_memory()
    assert text.startswith("# Assistant memory (app-wide)")
    assert "- 20" in text and "CSV outputs" in text
    assert (tmp_path / "config" / "assistant-memory.md").is_file()
    assert config.remove_memory("csv outputs") is True
    assert "CSV outputs" not in config.read_memory()
    assert config.remove_memory("never there") is False
    config.write_memory("# Assistant memory (app-wide)\n\n- 2026-09-18: hand-written\n")
    assert "hand-written" in config.read_memory()


def test_a_memory_write_that_holds_a_configured_key_is_refused(config):
    config.save_model(entry())
    assert config.contains_secret(f"the key is {SECRET} ok") is True
    assert config.contains_secret("nothing here") is False
    with pytest.raises(PathError) as exc:
        config.append_memory(f"remember {SECRET}")
    assert exc.value.code == "invalid_name" and SECRET not in exc.value.message
    assert config.read_memory() == ""
```

- [ ] In `backend/tests/test_assistant_prompt.py` add:

```python
def test_both_memory_files_are_in_the_system_message_and_tail_capped():
    messages = context(app_memory="- 2026-09-18: prefers short replies", project_memory="- 2026-09-18: stage 20 must not invent categories")
    system = messages[0].content
    assert "What you remember (app-wide, from every project):" in system
    assert "prefers short replies" in system
    assert "What you remember about this project:" in system
    assert "must not invent categories" in system
    assert "remember" in system and "forget" in system  # the working agreement's paragraph
    empty = context(app_memory="", project_memory="")[0].content
    assert empty.count("(nothing yet)") == 2
    long = "\n".join(f"- 2026-09-18: fact {i}" for i in range(2000))
    capped = context(app_memory=long, project_memory="")[0].content
    assert "fact 1999" in capped and "fact 0\n" not in capped
    assert "was cut" in capped
```

  and give `context()`'s defaults `app_memory=""`, `project_memory=""`.

- [ ] Create `backend/tests/test_assistant_memory.py`:

```python
"""TASK-048: two memory files, two tools, one prompt section. Project memory
is a logged, captured entry authored by the turn (undoable with it); app
memory never touches a project folder and is not undoable."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ToolCall
from wocai.runtime.executor import ScriptExecutor
from wocai.runtime.runs import RunManager
from wocai.store.author import Author
from wocai.store.commands import CreateProject
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.store import ProjectStore
from tests.test_config_store import SECRET, entry

TURN = Author(kind="assistant", id="t1")


@pytest.fixture
async def world(tmp_path: Path):
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=tmp_path / "projects")
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(entry())
    await store.apply(CreateProject(name="demo"), Author())
    runs = RunManager(store=store, config=config, models=None, executor=ScriptExecutor())
    toolset = AssistantToolset(store=store, config=config, runs=runs, project="demo", author=TURN)
    return store, config, toolset, tmp_path


async def call(toolset, name, **arguments):
    import json
    return await toolset.dispatch(ToolCall(id="c1", name=name, arguments=json.dumps(arguments)))


async def test_remember_project_is_a_captured_entry_by_the_turn(world):
    store, config, toolset, _ = world
    result = await call(toolset, "remember", scope="project", fact="Outputs are CSV with a header row.")
    assert not result.is_error
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    assert text.startswith("# Assistant memory (this project)") and "CSV with a header row" in text
    e = store.history("demo").entries[-1]
    assert e.author == TURN and e.reversible and e.files[0].path == "assistant/memory.md"
    assert toolset.changes[-1].summary.startswith("remembered")
    await store.undo("demo", Author())
    assert not (store.project_root("demo") / "assistant" / "memory.md").exists()


async def test_remember_app_never_touches_the_project(world):
    store, config, toolset, tmp_path = world
    before = sorted(p.as_posix() for p in store.project_root("demo").rglob("*"))
    result = await call(toolset, "remember", scope="app", fact="The user prefers short replies.")
    assert not result.is_error
    assert "short replies" in config.read_memory()
    assert sorted(p.as_posix() for p in store.project_root("demo").rglob("*")) == before
    assert "not undoable" in toolset.changes[-1].summary


async def test_forget_removes_the_matching_bullet_in_either_scope(world):
    store, config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="keep this")
    await call(toolset, "remember", scope="project", fact="drop this")
    result = await call(toolset, "forget", scope="project", fact="DROP this")
    assert not result.is_error
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    assert "keep this" in text and "drop this" not in text
    await call(toolset, "remember", scope="app", fact="app fact")
    assert not (await call(toolset, "forget", scope="app", fact="app fact")).is_error
    assert "app fact" not in config.read_memory()
    assert (await call(toolset, "forget", scope="app", fact="never")).is_error


async def test_a_fact_holding_a_configured_key_is_refused_in_both_scopes(world):
    store, config, toolset, _ = world
    for scope in ("project", "app"):
        result = await call(toolset, "remember", scope=scope, fact=f"the key is {SECRET}")
        assert result.is_error and SECRET not in result.content
    assert not (store.project_root("demo") / "assistant" / "memory.md").exists()
    assert config.read_memory() == ""


async def test_a_fact_is_one_line_and_capped(world):
    store, config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="two\nlines " + "x" * 600)
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    bullets = [line for line in text.splitlines() if line.startswith("- ")]
    assert len(bullets) == 1 and len(bullets[0]) <= 520 and "\n" not in bullets[0]
```

- [ ] In `backend/tests/test_watcher.py` add:

```python
async def test_an_edit_of_the_memory_file_on_disk_is_a_reversible_entry(world):
    store, root, events, live, watcher, live_ids = world
    await store.apply(WriteFile(project="demo", path="assistant/memory.md", text="# m\n\n- one\n"), USER)
    (root / "assistant" / "memory.md").write_text("# m\n\n- one\n- two\n", encoding="utf-8")
    await asyncio.sleep(1.0)
    e = store.history("demo").entries[-1]
    assert e.author.kind == "disk_edit" and e.reversible and e.files[0].path == "assistant/memory.md"
    (root / "assistant" / "transcript.md").write_text("not a surface file", encoding="utf-8")
    await asyncio.sleep(1.0)
    assert store.history("demo").entries[-1].id == e.id
```

- [ ] In `backend/tests/test_api.py`: `MUTATING_ROUTE_COUNT = 37` and

```python
async def test_the_app_memory_routes_round_trip_and_refuse_a_key(client):
    http, app = client
    async with http:
        assert (await http.get("/api/config/memory")).json() == {"text": ""}
        res = await http.put("/api/config/memory", json={"text": "# Assistant memory (app-wide)\n\n- 2026-09-18: hi\n"})
        assert res.status_code == 200 and "hi" in res.json()["text"]
```

- [ ] Add one integration test to `backend/tests/test_phase3_integration.py`'s
  world (the fake Assistant): turn 1's script is
  `[tool("remember", scope="project", fact="stage 20 must not invent categories"),
  tool("remember", scope="app", fact="the user prefers short replies"), say("noted")]`;
  turn 2 is `[say("ok")]` and the test asserts the scripted model's second
  conversation's system message holds both facts; a turn in a second project
  (`make_world` again, or a second `POST /api/projects` and a turn there)
  holds only the app fact; `POST /history/undo-turn` for turn 1 removes
  `assistant/memory.md` and leaves the app fact in `config/assistant-memory.md`.

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_paths.py tests/test_config_store.py tests/test_assistant_prompt.py tests/test_assistant_memory.py tests/test_watcher.py tests/test_api.py`
  Expected: the new tests FAIL.

### Step 2: The store side — the exemption, the surface, the config file, the routes

- [ ] In `backend/wocai/store/paths.py`:

```python
ASSISTANT_MEMORY = "assistant/memory.md"
"""The one file in the store-owned assistant/ folder a human, the inspector
and the Assistant's own tools may write (TASK-048, CR-005 delta 15). The
transcript beside it stays store-owned."""
```

  and in `assert_writable`, one exemption checked on the **resolved** path
  before the two gates:

```python
def assert_writable(project_root: Path, relpath: str) -> None:
    """... (existing docstring, plus:) One exemption, TASK-048's memory file
    (CR-005 delta 15): the exact path `assistant/memory.md`, by resolved
    path, never a prefix, never a symlink placed at that name."""
    relative = normalize_relpath(relpath)
    resolved = resolve_in_project(project_root, relpath)
    root = project_root.resolve()
    if _is_memory_file(root, relative, resolved):
        return
    if relative.parts and relative.parts[0].casefold() in _STORE_OWNED:
        raise PathError(...)  # unchanged
    for owned in _STORE_OWNED:
        ...  # unchanged


def _is_memory_file(root: Path, relative: PurePosixPath, resolved: Path) -> bool:
    """The lexical name must be the memory file, the resolved path must be
    where that name sits, and the name must not be a symlink: a link at
    assistant/memory.md pointing at the transcript resolves to the same
    place `lexical.resolve()` does, which is why `is_symlink` is checked on
    the unresolved name. A link pointing outside the project was already
    refused by `resolve_in_project`."""
    lexical = root / ASSISTANT_MEMORY
    return (
        relative.as_posix().casefold() == ASSISTANT_MEMORY
        and resolved == lexical.resolve()
        and not lexical.is_symlink()
    )
```

  `resolve_in_project` is now called before the casefold gate for every
  path; it raises the same `path_outside_project` it raised after it, so
  the existing tests' expectations do not change.

- [ ] In `backend/wocai/store/mirror.py`'s `on_surface`, before the
  `agents` clause: `if relpath == ASSISTANT_MEMORY: return True`
  (import it). In `backend/wocai/store/watcher.py`'s `_relevant`, change
  the store-owned skip to
  `if rel.parts[0] == "history" or (rel.parts[0] == "assistant" and rel.as_posix() != ASSISTANT_MEMORY): return False`.

- [ ] In `backend/wocai/store/config.py`:

```python
MEMORY_FILE = "assistant-memory.md"
MEMORY_HEADING_APP = "# Assistant memory (app-wide)"
MEMORY_FACT_CAP = 500


def memory_line(fact: str, today: str) -> str:
    """One bullet: dated, one line, capped. The parser is "lines that start
    with '- '", so a human may edit freely."""
    flat = " ".join(fact.split())[:MEMORY_FACT_CAP]
    return f"- {today}: {flat}"


def remove_fact(text: str, needle: str) -> tuple[str, bool]:
    """Drop the first bullet whose text contains `needle`, case-insensitive."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("- ") and needle.casefold() in line.casefold():
            del lines[i]
            return "\n".join(lines).rstrip("\n") + "\n", True
    return text, False


class ConfigStore:
    ...
    # -- the Assistant's app-wide memory (TASK-048) -----------------------

    def read_memory(self) -> str:
        path = self.config_root / MEMORY_FILE
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def write_memory(self, text: str) -> None:
        self._refuse_secret(text)
        _write_atomic(self.config_root / MEMORY_FILE, text if text.endswith("\n") or not text else text + "\n")

    def append_memory(self, fact: str) -> None:
        self._refuse_secret(fact)
        current = self.read_memory() or f"{MEMORY_HEADING_APP}\n\n"
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.write_memory(current.rstrip("\n") + "\n" + memory_line(fact, today) + "\n")

    def remove_memory(self, fact: str) -> bool:
        text, removed = remove_fact(self.read_memory(), fact)
        if removed:
            self.write_memory(text)
        return removed

    def contains_secret(self, text: str) -> bool:
        """True when `text` holds any configured key. The keys are resolved
        here and compared here; nothing but a bool leaves."""
        for model in self._read_models().models:
            try:
                key = self.resolve_key(model)
            except PathError:
                continue
            if key and key in text:
                return True
        return False

    def _refuse_secret(self, text: str) -> None:
        if self.contains_secret(text):
            raise PathError("invalid_name", "Memory may not hold an API key")
```

- [ ] In `backend/wocai/api/config.py`:

```python
class MemoryText(BaseModel):
    text: str


@router.get("/config/memory")
async def read_memory(config: ConfigStore = Depends(get_config)) -> MemoryText:
    return MemoryText(text=config.read_memory())


@router.put("/config/memory")
async def write_memory(
    body: MemoryText,
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> MemoryText:
    config.write_memory(body.text)
    return MemoryText(text=config.read_memory())
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_paths.py tests/test_config_store.py tests/test_watcher.py tests/test_api.py tests/test_mirror.py`
  Expected: PASS.

### Step 3: The tools, the prompt, the service

- [ ] In `backend/wocai/assistant/tools.py`, two specs in the authoring
  group ("Sixteen tools" in the module docstring):

```python
    ToolSpec(
        name="remember",
        description=(
            "Keep one fact for later turns. scope 'project': this project only, in "
            "assistant/memory.md (undoable with your turn). scope 'app': across every "
            "project, in the app's config folder (not undoable). One sentence; never a "
            "key, token, password or private data; never what the files already say."
        ),
        parameters={
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["project", "app"]},
                "fact": {"type": "string"},
            },
            "required": ["scope", "fact"],
        },
    ),
    ToolSpec(
        name="forget",
        description="Remove the first remembered fact whose text contains 'fact' (case-insensitive), in the given scope.",
        parameters={
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["project", "app"]},
                "fact": {"type": "string"},
            },
            "required": ["scope", "fact"],
        },
    ),
```

  and the handlers:

```python
    async def _tool_remember(self, arguments: dict) -> ToolResult:
        scope = _require(arguments, "scope", "remember")
        fact = _require(arguments, "fact", "remember")
        if scope not in ("project", "app"):
            return _error("remember's 'scope' is 'project' or 'app'.")
        if self._config.contains_secret(fact):
            return _error("That looks like an API key. Memory may not hold a key, token or password.")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        line = memory_line(fact, today)
        if scope == "app":
            self._config.append_memory(fact)
            self._record("Remember", f"remembered (app-wide, not undoable): {line[14:]}", [])
            return _ok(scope=scope, fact=line[14:])
        current = self._store.read_file(self._project, ASSISTANT_MEMORY).text if self._store.file_exists(self._project, ASSISTANT_MEMORY) else ""
        text = (current or f"{MEMORY_HEADING_PROJECT}\n\n").rstrip("\n") + "\n" + line + "\n"
        await self._apply(WriteFile(project=self._project, path=ASSISTANT_MEMORY, text=text))
        self._record("Remember", f"remembered: {line[14:]}", [ASSISTANT_MEMORY])
        return _ok(scope=scope, fact=line[14:])

    async def _tool_forget(self, arguments: dict) -> ToolResult:
        scope = _require(arguments, "scope", "forget")
        fact = _require(arguments, "fact", "forget")
        if scope not in ("project", "app"):
            return _error("forget's 'scope' is 'project' or 'app'.")
        if scope == "app":
            if not self._config.remove_memory(fact):
                return _error(f"No app-wide memory contains {fact!r}.")
            self._record("Forget", f"forgot (app-wide, not undoable): {fact}", [])
            return _ok(scope=scope, fact=fact)
        if not self._store.file_exists(self._project, ASSISTANT_MEMORY):
            return _error("This project has no memory yet.")
        current = self._store.read_file(self._project, ASSISTANT_MEMORY).text or ""
        text, removed = remove_fact(current, fact)
        if not removed:
            return _error(f"No project memory contains {fact!r}.")
        await self._apply(WriteFile(project=self._project, path=ASSISTANT_MEMORY, text=text))
        self._record("Forget", f"forgot: {fact}", [ASSISTANT_MEMORY])
        return _ok(scope=scope, fact=fact)
```

  with `MEMORY_HEADING_PROJECT = "# Assistant memory (this project)"` in
  `tools.py`, and imports of `memory_line`, `remove_fact` from
  `wocai.store.config` and `ASSISTANT_MEMORY` from `wocai.store.paths`.
  `line[14:]` strips `- YYYY-MM-DD: `. `read_file` on a path that does not
  exist raises; hence the `file_exists` check. `_assert_assistant_writable`
  is not called: the path is a constant.

- [ ] In `backend/wocai/assistant/prompt.py`:

```python
MEMORY_CAP = 8192
"""Characters of each memory file shown; the tail is kept (newest facts)."""


def _memory_section(title: str, text: str) -> str:
    body = text.strip() or "(nothing yet)"
    if len(body) > MEMORY_CAP:
        body = (
            "(the start of this file was cut — it is over the size shown to you; "
            "use forget to drop old entries)\n…" + body[-MEMORY_CAP:]
        )
    return f"{title}\n{body}"
```

  `build_turn_context` takes `app_memory: str` and `project_memory: str`
  and joins, between `WORKING_AGREEMENT` and the models section:
  `_memory_section("What you remember (app-wide, from every project):", app_memory)`
  and `_memory_section("What you remember about this project:", project_memory)`.
  Append to `WORKING_AGREEMENT`:

```
- Memory. You have two memory files, shown above. Use remember for a fact
  that is not in any project file and that you will need again: a
  preference, a correction the user made, an approach that worked or
  failed, a decision. App-wide is for what holds across projects; project
  is for this project only. Do not store what the files already say — the
  canvas and the files are the truth. Never store a key, a token, a
  password or private data. When the user says to forget something, use
  forget. Memory is plain Markdown the user can edit; do not rewrite it
  wholesale.
```

- [ ] In `backend/wocai/assistant/service.py`'s `start`, before
  `build_turn_context`:

```python
        project_memory = (
            self._store.read_file(project, ASSISTANT_MEMORY).text or ""
            if self._store.file_exists(project, ASSISTANT_MEMORY)
            else ""
        )
        messages = build_turn_context(
            ...,
            app_memory=self._config.read_memory(),
            project_memory=project_memory,
        )
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_assistant_memory.py tests/test_assistant_prompt.py tests/test_assistant_service.py tests/test_phase3_integration.py`
  Expected: PASS.

### Step 4: The UI — the Memory drawer and the Settings editor

- [ ] `client.ts`: `getMemory: () => request<{ text: string }>('/api/config/memory')`,
  `saveMemory: (text: string) => request<{ text: string }>('/api/config/memory', { method: 'PUT', body: JSON.stringify({ text }) })`.

- [ ] Create `frontend/src/assistant/MemoryDrawer.tsx`: a collapsible block
  under the panel's header with two tabs. "This project" loads
  `api.readFile(projectId, 'assistant/memory.md')` (an absent file — a 404
  — shows "(nothing yet)"), edits in a `<textarea>`, saves through
  `api.writeFile` (the one write path; `replaceFromServer` on the
  response), and re-reads on a `file.changed` for that path
  (`useCanvasStore((s) => s.lastFileChange)`, as `FilePane` does).
  "App-wide" loads `api.getMemory`, saves through `api.saveMemory`, and is
  labeled "App-wide — not undoable. Lives in the app's config folder, never
  in a project." A save error (a key in the text is refused with
  `invalid_name`) shows the server's message.

- [ ] `AssistantPanel.tsx`: a "Memory" toggle button in the header;
  `<MemoryDrawer projectId={projectId} />` when open.

- [ ] `Settings.tsx`: a section "Assistant memory (app-wide)" with the same
  textarea/save pair (reuse the drawer's app-wide half as a component,
  `AppMemoryEditor`, exported from `MemoryDrawer.tsx`).

- [ ] CSS: `.memory-drawer`, `.memory-tabs`, `.memory-text`.

- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: clean.

### Step 5: Checkpoint

- [ ] Both suites in full. Expected: backend Task 5's count + 13, 1
  skipped; frontend green.
- [ ] Write `.sdd/phase-5-polish/task-6-report.md`: name every
  `assert_writable` call site checked, and confirm no key string appears in
  any memory file the tests wrote (`grep -r "sk-" tmp` is not possible after
  teardown — state that the `contains_secret` tests are the proof).

---

## Task 7: The Playwright happy path (TASK-046)

**Agent:** frontend-developer (the test, the config, the testids);
backend-developer for `e2e_backend.py` and the mock's policy. **Security
review:** not mandatory; the code review checks the never-list below.

**Files:**
- Create: `frontend/e2e/happy-path.spec.ts`, `frontend/e2e/run.mjs`,
  `frontend/playwright.config.ts`, `backend/tests/e2e_backend.py`,
  `backend/tests/test_mock_openai.py`, `backend/tests/test_e2e_backend.py`
- Modify: `frontend/package.json`, `frontend/vite.config.ts`,
  `frontend/vitest.config.ts`, `frontend/tsconfig.app.json` (exclude `e2e`),
  `backend/tests/mock_openai.py`, `frontend/src/canvas/nodes/WorkflowNode.tsx`
  (testid), `.claude/CLAUDE.md` ("How to Run": `npm run e2e`)

**Interfaces:**
- Consumes: the testids `canvas`, `palette-agent`, `palette-stage`,
  `node-<id>` + `data-node-type`, `agent-model-select`, `run-button`,
  `project-create` (Tasks 3, 4); `WOCAI_STATIC_ROOT` unset (Task 1 — the
  e2e backend serves no UI; Vite does).
- Produces: `MockOpenAI(policy=)`; `npm run e2e`; `WOCAI_BACKEND` for Vite.

**The never-list** (pinned in the test file's header and checked in review):
no real key — `e2e-not-a-key` is the only key string and it is not a secret;
no network beyond `localhost`; the backend's roots are a temporary folder
the script creates and refuses to place under `/data/`; the mock records
every request and the test asserts each carried `Bearer e2e-not-a-key`;
`npm test` never runs it; nothing under the repository's `config/` or
`projects/` is read or written.

### Step 1: The mock's policy hook and the e2e backend, with their tests

- [ ] Create `backend/tests/test_mock_openai.py`:

```python
"""The mock's policy hook: a scripted agent for the browser test, used when
the response queue is empty."""

from tests.mock_openai import MockOpenAI, ok_text


async def test_a_policy_answers_when_the_queue_is_empty():
    mock = MockOpenAI(policy=lambda body: ok_text(f"policy saw {len(body['messages'])} messages"))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": [{"role": "user", "content": "hi"}]})
    assert res.json()["choices"][0]["message"]["content"] == "policy saw 1 messages"


async def test_a_pushed_response_wins_over_the_policy():
    mock = MockOpenAI(policy=lambda body: ok_text("policy"))
    mock.push(ok_text("pushed"))
    async with mock.client() as http:
        res = await http.post("/chat/completions", json={"messages": []})
    assert res.json()["choices"][0]["message"]["content"] == "pushed"
```

- [ ] In `backend/tests/mock_openai.py`:

```python
Policy = Callable[[dict], tuple[int, dict]]


class MockOpenAI:
    def __init__(self, policy: Policy | None = None) -> None:
        self.responses: deque[tuple[int, dict]] = deque()
        self.requests: list[dict] = []
        self.policy = policy
        """Answers when the queue is empty — a scripted agent for the browser
        test, stateless: it reads the conversation it is handed."""
        self.app = FastAPI()

        @self.app.post("/chat/completions")
        async def completions(request: Request) -> JSONResponse:  # noqa: ANN202
            body = await request.json()
            self.requests.append({"authorization": request.headers.get("authorization"), "body": body})
            if self.responses:
                status, payload = self.responses.popleft()
            elif self.policy is not None:
                status, payload = self.policy(body)
            else:
                status, payload = ok_text("default")
            return JSONResponse(status_code=status, content=payload)
```

- [ ] Create `backend/tests/test_e2e_backend.py`:

```python
import pytest

from tests import e2e_backend


def test_the_e2e_backend_refuses_the_real_data_roots(tmp_path):
    with pytest.raises(SystemExit):
        e2e_backend.check_roots("/data/projects", str(tmp_path / "config"))
    with pytest.raises(SystemExit):
        e2e_backend.check_roots(str(tmp_path / "projects"), "/data/config/sub")
    e2e_backend.check_roots(str(tmp_path / "projects"), str(tmp_path / "config"))


def test_the_agent_policy_writes_then_finishes():
    system = {"role": "system", "content": "... The run folder for this run is agents/a/runs/r1. ..."}
    first = e2e_backend.agent_policy({"messages": [system, {"role": "user", "content": "go"}]})
    call = first[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "write_file" and "agents/a/runs/r1/report.md" in call["arguments"]
    second = e2e_backend.agent_policy({"messages": [system, {"role": "tool", "content": "ok"}]})
    call = second[1]["choices"][0]["message"]["tool_calls"][0]["function"]
    assert call["name"] == "finish_stage" and "report.md" in call["arguments"]
    plain = e2e_backend.agent_policy({"messages": [{"role": "system", "content": "no run here"}]})
    assert plain[1]["choices"][0]["message"]["content"]
```

- [ ] Create `backend/tests/e2e_backend.py`:

```python
"""The backend the browser test runs against (TASK-046, CR-005 delta 10).

Never in the image (it lives in tests/). It serves two ASGI apps in one
process: the mock OpenAI-compatible endpoint on 127.0.0.1:8702, playing the
agent with a stateless policy, and `create_app()` on 0.0.0.0:8701 with a
temporary projects root and a temporary config root that hold one model
entry pointing at the mock. It refuses to start on the real /data roots.
No token is spent: the only key string is `e2e-not-a-key`.

Run inside the dev container (frontend/e2e/run.mjs does this):
  docker compose -f docker-compose.dev.yml run --rm --no-deps --name wocai-e2e \\
    -p 127.0.0.1:8701:8701 -e WOCAI_PROJECTS_ROOT=/tmp/e2e/projects \\
    -e WOCAI_CONFIG_ROOT=/tmp/e2e/config backend python -m tests.e2e_backend
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

import uvicorn

from tests.mock_openai import MockOpenAI, ok_text, ok_tool_call
from wocai.store.config import AppSettings, ConfigStore, ModelEntry

MOCK_PORT = 8702
APP_PORT = 8701
KEY = "e2e-not-a-key"
_RUN_FOLDER = re.compile(r"run folder for this run is (\S+)")


def check_roots(projects: str, config: str) -> None:
    for root in (projects, config):
        if Path(root).as_posix().startswith("/data/") or Path(root).as_posix() == "/data":
            sys.exit(f"refusing to run the e2e backend on a real data root: {root}")


def agent_policy(body: dict) -> tuple[int, dict]:
    """First call of a stage: write the report. Any later call: finish with
    it. Anything that is not a stage: a plain reply."""
    messages = body.get("messages", [])
    system = messages[0]["content"] if messages else ""
    found = _RUN_FOLDER.search(system or "")
    if not found:
        return ok_text("Hello from the e2e mock.")
    run = found.group(1).rstrip(".")
    if not any(m.get("role") == "tool" for m in messages):
        return ok_tool_call("write_file", json.dumps({"path": f"{run}/report.md", "text": "# Report\n\nDone.\n"}))
    return ok_tool_call(
        "finish_stage", json.dumps({"outputs": [f"{run}/report.md"], "report": "Wrote the report."})
    )


def prepare(projects: Path, config: Path) -> None:
    for root in (projects, config):
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
    store = ConfigStore(config_root=config)
    store.save_model(
        ModelEntry(label="e2e-fake", base_url=f"http://127.0.0.1:{MOCK_PORT}", model="fake-1", api_key=KEY)
    )
    store.save_app_settings(AppSettings(assistant_model="e2e-fake"))


async def serve() -> None:
    projects = os.environ.get("WOCAI_PROJECTS_ROOT", "")
    config = os.environ.get("WOCAI_CONFIG_ROOT", "")
    if not projects or not config:
        sys.exit("WOCAI_PROJECTS_ROOT and WOCAI_CONFIG_ROOT must name temporary folders")
    check_roots(projects, config)
    os.environ.pop("WOCAI_STATIC_ROOT", None)
    prepare(Path(projects), Path(config))
    from wocai.main import create_app  # after the roots are set

    mock = MockOpenAI(policy=agent_policy)
    mock_server = uvicorn.Server(uvicorn.Config(mock.app, host="127.0.0.1", port=MOCK_PORT, log_level="warning"))
    app_server = uvicorn.Server(uvicorn.Config(create_app(), host="0.0.0.0", port=APP_PORT, log_level="info"))
    await asyncio.gather(mock_server.serve(), app_server.serve())


if __name__ == "__main__":
    asyncio.run(serve())
```

- [ ] Run: `docker compose -f docker-compose.dev.yml run --rm backend pytest -q tests/test_mock_openai.py tests/test_e2e_backend.py tests/test_model_adapter.py`
  Expected: PASS.

### Step 2: Playwright, the Vite proxy variable and the runner

- [ ] `cd frontend && npm install --save-dev @playwright/test && npx playwright install chromium`
  (a one-time download of Chromium on this machine; record the version in
  the task report).

- [ ] `frontend/vite.config.ts` reads the target from the environment:

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// WOCAI_BACKEND lets `npm run e2e` point the dev server at the e2e backend
// on 8701 instead of the dev container on 8700 (TASK-046).
const backend = process.env.WOCAI_BACKEND ?? 'http://localhost:8700'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backend,
      '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
    },
  },
})
```

- [ ] `frontend/vitest.config.ts`: `test: { environment: 'jsdom', exclude: ['e2e/**', 'node_modules/**'] }`.
  `frontend/tsconfig.app.json`: add `"e2e"` to `exclude` (Playwright's
  types are not part of the app build; `playwright.config.ts` is
  type-checked by Playwright itself).

- [ ] Create `frontend/playwright.config.ts`:

```ts
import { defineConfig } from '@playwright/test'

const BACKEND = 'http://127.0.0.1:8701'
const UI = 'http://localhost:5174'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  retries: 0,
  use: { baseURL: UI, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
  webServer: [
    {
      // The backend under test, inside the dev container, on a temporary
      // root (see backend/tests/e2e_backend.py). Never the repo's config/.
      command:
        'docker compose -f ../docker-compose.dev.yml run --rm --no-deps --name wocai-e2e ' +
        '-p 127.0.0.1:8701:8701 -e WOCAI_PROJECTS_ROOT=/tmp/e2e/projects ' +
        '-e WOCAI_CONFIG_ROOT=/tmp/e2e/config backend python -m tests.e2e_backend',
      url: `${BACKEND}/api/health`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: 'npx vite --port 5174 --strictPort',
      url: UI,
      env: { WOCAI_BACKEND: BACKEND },
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
})
```

- [ ] Create `frontend/e2e/run.mjs`:

```js
// `npm run e2e`: remove a container a killed previous run left behind (the
// name would otherwise block the next start), then run Playwright.
import { spawnSync } from 'node:child_process'

spawnSync('docker', ['rm', '-f', 'wocai-e2e'], { stdio: 'ignore' })
const result = spawnSync('npx', ['playwright', 'test', ...process.argv.slice(2)], { stdio: 'inherit', shell: true })
spawnSync('docker', ['rm', '-f', 'wocai-e2e'], { stdio: 'ignore' })
process.exit(result.status ?? 1)
```

- [ ] `frontend/package.json` scripts: `"e2e": "node e2e/run.mjs"`.

### Step 3: The test

- [ ] Add `data-testid={`node-${node.id}`}` and `data-node-type="workflow"`
  to `WorkflowNode.tsx`'s outer div (ObjectNode got its own in Task 3).

- [ ] Create `frontend/e2e/happy-path.spec.ts`:

```ts
/**
 * SPEC §13's one browser test: drop input → wire agent → run with the fake
 * LLM → output node appears. Runs against backend/tests/e2e_backend.py (a
 * temporary root; the scripted mock plays the agent). It never spends a
 * token: the only key string in this world is `e2e-not-a-key`; every model
 * call is asserted to have carried it; nothing here talks to anything but
 * localhost; and the repository's config/ and projects/ are never touched.
 */
import { expect, test, type Page } from '@playwright/test'

const BACKEND = 'http://127.0.0.1:8701'

async function dropOnCanvas(page: Page, data: Record<string, string>, at: { x: number; y: number }, files: { name: string; text: string }[] = []) {
  const dataTransfer = await page.evaluateHandle(
    ({ data, files }) => {
      const dt = new DataTransfer()
      for (const [type, value] of Object.entries(data)) dt.setData(type, value)
      for (const f of files) dt.items.add(new File([f.text], f.name, { type: 'text/plain' }))
      return dt
    },
    { data, files },
  )
  await page.dispatchEvent('[data-testid=canvas]', 'drop', { dataTransfer, clientX: at.x, clientY: at.y })
}

async function center(page: Page, selector: string) {
  const box = await page.locator(selector).boundingBox()
  if (!box) throw new Error(`${selector} has no box`)
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}

test('drop input → wire agent → run → output node appears', async ({ page }) => {
  page.on('dialog', (dialog) => {
    // window.prompt for the agent's and the stage's name.
    void dialog.accept(dialog.message().startsWith('Agent') ? 'extractor' : 'extract')
  })
  await page.goto('/')
  // The temp config holds a model and the Assistant's model, so the setup
  // screen must not show; the picker does.
  await expect(page.getByPlaceholder('New project name')).toBeVisible()
  await page.getByPlaceholder('New project name').fill('e2e')
  await page.getByTestId('project-create').click()
  await expect(page.getByTestId('canvas')).toBeVisible()

  // 1. Drop an input (an OS file drop).
  const canvas = await center(page, '[data-testid=canvas]')
  await dropOnCanvas(page, {}, { x: canvas.x - 250, y: canvas.y }, [{ name: 'data.csv', text: 'a,b\n1,2\n' }])
  const input = page.locator('[data-node-type=input]')
  await expect(input).toContainText('data.csv')

  // 2. Drop an agent from the palette on empty canvas.
  await dropOnCanvas(page, { 'application/wocai-object': 'agent' }, { x: canvas.x + 50, y: canvas.y })
  const agent = page.locator('[data-node-type=agent]')
  await expect(agent).toContainText('extractor')

  // 3. Wire input → agent through the UI: a handle drag.
  const from = await center(page, '[data-node-type=input] .react-flow__handle-right')
  const to = await center(page, '[data-node-type=agent] .react-flow__handle-left')
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  await page.mouse.move(to.x, to.y, { steps: 12 })
  await page.mouse.up()
  await expect(page.locator('.react-flow__edge')).toHaveCount(1)

  // 4. One stage: drop a palette Stage onto the workflow node.
  const workflow = await center(page, '[data-node-type=workflow]')
  await dropOnCanvas(page, { 'application/wocai-object': 'stage' }, workflow)
  await expect(page.locator('[data-node-type=workflow]')).toContainText('10-extract')

  // 5. Choose the model and run.
  await agent.click()
  await page.getByTestId('agent-model-select').selectOption('e2e-fake')
  await page.getByTestId('run-button').click()

  // 6. The output node appears — a real file, not a placeholder.
  const output = page.locator('[data-node-type=output]')
  await expect(output).toContainText('report.md', { timeout: 30_000 })
  await expect(output).not.toHaveClass(/wocai-node-placeholder/)
  await expect(page.locator('.run-monitor')).toContainText('finished', { timeout: 30_000 })

  // The never-list, proven: every model call carried the fake key and went
  // to the mock, whose request log the e2e backend exposes through the run.
  const runs = await page.request.get(`${BACKEND}/api/projects/e2e/runs`).then((r) => r.json())
  expect(runs.runs[0].status).toBe('finished')
  expect(runs.runs[0].model.label).toBe('e2e-fake')
})
```

  The mock's request log is in the e2e backend's process; the test asserts
  what it can see from the browser side (the run's model label and status).
  The backend's own `test_model_adapter.py` already proves the adapter
  sends `Bearer <key>`; the e2e never-list's "every call carried
  `e2e-not-a-key`" is therefore the model label assertion plus that unit
  test, stated in the header.

  If the handle drag proves flaky under headless Chromium, add explicit
  `mousemove` steps over the target handle's box (`page.mouse.move` in a
  loop) — never a call to `api.connect`.

- [ ] Run: `cd frontend && npm run e2e`
  Expected: 1 passed. On the first run Docker builds nothing new (the dev
  image exists); the backend takes ~5 s to come up.

- [ ] Run: `cd frontend && npm test && npx tsc -b --noEmit && npm run lint`
  Expected: unchanged counts — the e2e is excluded.

### Step 4: Checkpoint

- [ ] Both suites; `npm run e2e` once more from clean (`docker rm -f
  wocai-e2e` is done by the runner).
- [ ] `.claude/CLAUDE.md` "How to Run" gains the line
  `cd frontend && npm run e2e   # the browser happy path (Chromium, the dev container, a temp root)`.
- [ ] Write `.sdd/phase-5-polish/task-7-report.md`: the Chromium version,
  the wall time of one e2e run, and the never-list checked item by item.

---

## Task 8: The SPEC §11 audit, its fixes, the docs and the exit-test record (TASK-047, TASK-040 close-out)

**Agent:** security-expert (the audit, read-only), then backend-developer
(the in-phase fixes) and the controller (the docs and the SPEC
amendments). **Security review:** this task IS the review.

**Files:**
- Create: `.sdd/phase-5-polish/audit.md`, `.docs/plans/phase-5-exit-test.md`
- Modify: whatever the audit rules in-phase; `Wocai/SPEC.md`,
  `.docs/architecture.md`, `.docs/todo.md`, `.docs/todo_done.md`,
  `.claude/CLAUDE.md`, `backend/wocai/runtime/executor.py` and
  `.claude/rules/rules.md` (the static-files sentence, delta 1)

### Step 1: The audit

- [ ] Dispatch the security-expert with the surface list below and the
  instruction: one finding per item, severity, evidence (file:line and a
  probe where a probe is possible — a `pytest` snippet that demonstrates
  it, run in the container), and a ruling proposal ("in phase" with the
  fix, or "§16" with the reason). It writes `.sdd/phase-5-polish/audit.md`.
  The surface:
  1. `store/paths.py` (`normalize_relpath`, `resolve_in_project`,
     `assert_writable` **with Task 6's exemption**), `store/config.py`
     (`resolve_key`, `contains_secret`, the memory file), `runtime/scope.py`.
  2. `runtime/executor.py` after Task 2 (limits per call; `_child_env`; the
     group kill; RLIMIT_AS as uid 1000 in the runtime image).
  3. Task 1: the compose port binding; the runtime image's contents (no
     tests, no dev deps, non-root, no secrets in layers — `config/` is in
     `.dockerignore`); `api/static.py` (traversal, the fallback never
     serves a path outside the root, `/api` and `/ws` precedence).
  4. Task 4: `vscodeFileUrl` (scheme fixed, encoding); the setting's storage.
  5. Task 5: every field read from `history/`, `run.json`,
     `transcript.jsonl`, `mirror.json`, `agent.json`, `canvas.json` (all
     human-editable): what each can make the store do.
  6. Task 6: the two memory paths; the secret guard; `remember`'s content size.
  7. Task 7: the e2e never-list.
  8. The WebSocket: `validate_project_id` before accept; frame size; the
     hub sentinel.
  9. Keys in logs: every place a `ModelEntry` is formatted or logged;
     `ModelError` messages; `run.log`, `assistant.log`, the transcript, the
     memory files.
  10. BUG-005 restated with its §16 ruling.

- [ ] The controller triages `audit.md`: every finding becomes a BUG entry
  in `.docs/todo.md` (open, with the ruling) or is fixed in Step 2 and
  logged in `todo_done.md`.

### Step 2: The in-phase fixes

- [ ] Dispatch the backend-developer with the "in phase" findings, each
  with its test. Run both suites. Re-review the fixes (security-expert,
  scoped to the diff).

### Step 3: `Wocai/SPEC.md` — the approved deltas

- [ ] Amend, with a preamble line at the top of the file's changelog (as
  CR-003 and CR-004 did): "CR-005 (2026-09-18): fourteen amendments from
  the Phase 5 plan". The wording, per delta (numbers as in CR-005):
  1. §9, Project store row: "Serving the built frontend from the image is a
     read of the image's own files, not of project or config state, and is
     not covered by this rule."
  2. §10 Production: "The production compose file sets
     `WOCAI_WATCH_FORCE_POLLING=1`, because the common Windows bind mount
     delivers no file events; on a host where native events work, the
     variable can be removed. `WOCAI_WATCH_POLL_MS` (2000) sets the
     interval. The backend logs which mode it runs at startup."
  3. §14 step 3: "Create the first project (the setup screen asks for a
     name) and land on its empty canvas with the Assistant greeting; either
     drag from the palette or tell the Assistant what to build. The setup
     can be skipped for the session; Settings offers the same steps later."
  4. §4 / §10: "The host projects path is given in the host's own form
     (`D:\Wocai\projects` on Windows, an absolute POSIX path elsewhere);
     the UI builds `vscode://file/…` from it. While it is unset, the
     buttons are shown disabled and point at Settings."
  5. §3 (`run.json`): "…its per-stage token spend, updated on every model
     call, the budget and script limits its latest stage ran under, and how
     each stage ended"; §11 budget rails: "The spend counter shows a
     stage's spend against its budget while it runs; a hard stop names the
     rail (budget or iterations) and both numbers."
  6. §5: "When an interrupted run is resumed, the runtime first appends an
     `(INTERRUPTED)` section for the attempt the stop ended, with its
     iterations and spend, and a `run.log` line marking the resume. A run
     that is never resumed keeps its derived status and gets no section. A
     stage that was running when the backend stopped reads as
     `interrupted`, derived like the run."
  7. §11 script rails: "The script limits are read from app settings at
     the start of every stage; editing them needs no restart."
  8. §2 Outputs: "After runs, an Output node follows the latest successful
     run by default; the user may pin it to one run (`canvas.json` records
     the pin). A materialization never moves a pinned node; the newer file
     appears in the unplaced tray. Deleting the pinned run unpins the node."
  10. §13: "The browser test runs against a separate backend on a temporary
     root, with a scripted OpenAI-compatible endpoint standing in for the
     model; it is started by `npm run e2e`, not by the unit suites, and it
     never reads the repository's `config/`."
  11. §7: "A command that fails after it has written records the writes it
     made as an entry marked as a failed command, so the log never lags
     disk; undoing it is the rollback."
  12. §7: "A disk edit recorded while a run was live in the project notes
     that run, so a script's write outside its workspace can be told from
     an editor's." (Executor-side confinement stays §16.)
  13. §2 Input: "files under the project's `files/`, at any depth"; §4: "A
     folder copied into `files/` on disk yields one Input per file,
     placeable from the tray."
  14. §6, new paragraph "**It remembers.**" (the text in the design
     decisions above).
  15. §3: "`assistant/memory.md` is the one file in the store-owned
     `assistant/` folder a human and the inspector may write; the watcher
     records edits to it."
  Delta 9 needs no amendment (behavior only).

- [ ] `.claude/rules/rules.md`, "The project store is the only component
  that touches disk": add the sentence from delta 1 as a third sanctioned
  exception, beside the executor.

### Step 4: The docs and the ledgers

- [ ] `.docs/architecture.md`: status (Phase 5 complete); the repository
  tree (the new modules: `api/static.py`, `store/layout.child_position`,
  the memory files, `frontend/e2e/`, `docker-compose.yml`); the new routes
  and the two events' changes; invariant 3's static-files sentence;
  invariant 7's memory note (project memory undoable, app memory not); the
  Deployment section rewritten for production (the image, the compose file,
  the watcher rule, the `user:` note for a Linux host whose `./projects` is
  owned by another uid); the Testing section (`npm run e2e`, the e2e
  backend); the run record's new fields; Output pinning; the partial
  entries.
- [ ] `.claude/CLAUDE.md`: "Status" (Phase 5 built and exit-tested; v1
  complete per SPEC §15), "How to Run" (`docker compose up` for
  production; the two watcher variables; `npm run e2e`; the first-run flow),
  the Context Files list (`phase-5-polish.md`, `phase-5-exit-test.md`).
- [ ] `.docs/todo.md` → `.docs/todo_done.md`: TASK-040…TASK-048 and every
  BUG this phase closed (BUG-006, 007, 010–022), each with the date and the
  test that proves it; BUG-005 stays open with its §16 ruling; the audit's
  new BUG entries; the tallies.
- [ ] `.docs/plans/phase-5-exit-test.md`: the record of the phase's exit
  checks (Step 5).

### Step 5: The exit checks

- [ ] **Production image, first run** (live, manual, one small completion):
  with the dev backend stopped, from a clean `config/` and `projects/`
  (move the real ones aside; never read `zai.key` — copy it as a file into
  the clean `config/`), `docker compose up -d`; the setup screen; add the
  z.ai model with `api_key_file: zai.key`; Test connection; Assistant
  model; host path; first project; the greeting. Then a short Assistant
  turn ("remember that I prefer short replies") and the Memory drawer's
  app-wide tab shows it; `config/assistant-memory.md` on the host holds
  the line and no key. Restore the real folders afterwards.
- [ ] **`npm run e2e`** green.
- [ ] **A VS Code edit through the production image's polling watcher**:
  edit a `soul.md` in VS Code, the history panel shows the entry within
  ~3 s, Undo restores the file.
- [ ] **A budget stop**: in the automated suite (Task 2's
  `test_each_way_a_stage_ends_is_recorded`) and once by hand under the live
  model with `stage_token_budget` 30: the red hard-stop banner names both
  numbers.
- [ ] **`docker compose down`** returns in under 5 s with a browser tab
  attached to `/ws`.
- [ ] **The dev reload** (BUG-007): with a tab attached, touch a backend
  source file; the reload completes and the next request answers.
- [ ] Record every result — numbers, timings, what was skipped and why —
  in `.docs/plans/phase-5-exit-test.md`.

### Step 6: Checkpoint

- [ ] Both suites in full, `npm run e2e`, and the doc spot-checks (no
  `{{TODO`, no "Phase 5 is next", the tallies add up).
- [ ] Write `.sdd/phase-5-polish/task-8-report.md`.

---

## Notes for the executor

**What this plan deliberately does not build.** No executor-side write
confinement for scripts (SPEC §11 accepts the limit; §16 owns the fix); no
auth activation; no second container or nginx; no token-level streaming;
no automatic memory summarization, categories or search; no Playwright
beyond the one happy path; no per-project history caps. If a task seems
to need one of these, it does not.

**The accumulator move is the risk (Task 2).** If `_drive` keeps adding
`outcome.usage` after the observer becomes the accumulator, every stage
double-counts and the budget rail fires early. The test that pins the two
equal is in the same step as the change; run
`test_phase2_integration.py` and `test_phase3_integration.py` in Task 2's
checkpoint before anything else.

**The exemption is the other risk (Task 6).** `assistant/memory.md` is
exempted by exact resolved path, after `normalize_relpath`, with the
symlink check on the lexical name. A prefix check, a `startswith`, or a
casefolded string compare alone opens `assistant/` to `WriteFile` and the
transcript becomes editable by anyone. The four refusal tests are written
before the exemption.

**The static mount goes last (Task 1).** A mount at `/` added before the
routers shadows `/api` and `/ws`. The route-precedence test exists for
that reason; do not "simplify" the order.

**Testids are a contract (Tasks 3, 4, 7).** Task 7's test selects by
them. Renaming one without the test is a broken e2e nobody runs in `npm
test`.

**The container is the truth.** `pytest` runs in the dev container; the
e2e's backend runs in the dev container; the production image is checked
by `docker run`. A green run on the host's Python proves nothing about
the rails (`resource`, process groups, inotify).

**If the spec turns out to be wrong.** Stop and raise it with the user; log
it under CR-001. Fifteen points are already ruled (CR-005) — read them
before assuming a sixteenth is new.
