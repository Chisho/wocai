### Task 6: Project status and the user topic

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): D1 (every commit green: the frontend edit for the new `ProjectSummary` fields, until Task 13).

Contract note: `live_runs` in `list_projects(live_runs, live_turn_projects)` holds `project/agent/run-id` keys. They come from the new `RunManager.held_run_keys()`, which gives every run from the moment its id is minted to the end of its task. `live_run_ids` cannot be used: it reads `_tasks`, and a run's first `run.changed` (written by `start` before `_spawn`) comes before the task is in `_tasks`, so that frame would read "interrupted".
Contract note: added public names — `ProjectStore.project_summary(project_id, live_runs, live_turn_projects) -> ProjectSummary` (one project; `list_projects` and `notify_project_status` both use it), `ProjectStore.project_ids() -> list[str]` (the watcher's startup scan and `agents_using_model` need only the ids, not the status), `RunManager.held_run_keys() -> set[str]`, `AssistantService.live_projects() -> set[str]` (the projects whose live turn has the status `running`; at a turn's end `_finish` sets the terminal status before the last event, so the end frame says the Assistant is not working), and `api/projects.ProjectStatusPayload` (the `project.status` payload, also in the OpenAPI schema).
Contract note: `/ws` subscribes to its topic before it accepts the socket, so no event that comes between the accept and the first `queue.get()` is lost. The handler is renamed `event_socket` (it serves a project topic and the user topic).

**Agent:** backend-developer.

**Security review (security-expert):** Step 4 (`/ws` without `project`: the topic comes from `current_author()` only, the Origin check runs before the subscription, and a client cannot name another user's topic — `user:` cannot be a project id, because `:` is refused by `validate_segment`).

**Files:**
- Modify: `backend/wocai/store/store.py:159-160` (`ProjectStatus`, `ProjectSummary`, `_current_stage`, `_project_status`), `:511-520` (`project_ids`, `list_projects`, `project_summary`), `:949-966` (`agents_using_model` uses `project_ids`)
- Modify: `backend/wocai/store/watcher.py:127-128` (`project_ids`)
- Modify: `backend/wocai/runtime/runs.py:150-164` (add `held_run_keys` after `live_run_ids`)
- Modify: `backend/wocai/assistant/service.py:73-74` (add `live_projects` after `live_turn`)
- Modify: `backend/wocai/hub.py:1-57` (`user_topic`; topics are strings)
- Modify: `backend/wocai/api/ws.py:1-53` (`/ws` with an optional `project`)
- Modify: `backend/wocai/api/projects.py:1-41` (`ProjectStatusPayload`, `GET /projects` with the live sets)
- Modify: `backend/wocai/main.py:13-28` (imports), `:151-161` (`on_run_change`), `:205-212` (`on_turn_change`), `:261-266` (comment), new module function `notify_project_status` before `_report_watcher_end` (`:299`)
- Modify: `backend/wocai/api/schema.py:21-24, 71-77` (`ProjectStatusPayload` in `_EXTRA_MODELS`)
- Modify (callers of `list_projects()`, found with `grep -rn "list_projects" backend`): `backend/tests/test_project_lifecycle.py:42, 48`
- Test: `backend/tests/test_project_status.py` (new), `backend/tests/test_ws.py` (new)
- Generated: `backend/openapi.json`, `frontend/src/api/generated.ts`

**Interfaces:**
- Consumes: `ProjectStore.list_runs(project, live=…)` (with `_as_read`), `ProjectStore.history(project).entries`, `RunState`, `StageState`, `EventHub.broadcast`, `current_author()`, `origin_allowed`.
- Produces: `ProjectStatus` and `ProjectSummary` exactly as the contract gives them; `ProjectStore.list_projects(live_runs: set[str], live_turn_projects: set[str]) -> list[ProjectSummary]`; `hub.user_topic(user_id: str) -> str` (`f"user:{user_id}"`); `/ws` takes `project: str | None = None` (without it: `user_topic(author.id)`); `main.notify_project_status(app, project_id)`, which broadcasts `project.status` with `{"project", "status", "changed_at"}` on `user_topic(current_author().id)` after each `run.changed` and when an Assistant turn starts or ends; `GET /projects` gives `status` and `changed_at` for each project.

- [ ] **Step 1: Write the failing tests**

`backend/tests/test_project_status.py` (new):

```python
"""Phase 9 Task 6 (R14): a project's status line, derived from its runs, the
live runs and the live Assistant turns. A read: nothing is written to disk."""

from __future__ import annotations

from pathlib import Path

import pytest

from wocai.store.canvas import Position
from wocai.store.commands import Author, CreateAgent, CreateProject, CreateRunFolder, WriteRunState
from wocai.store.runstate import RunState, StageState
from wocai.store.store import ProjectStatus, ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    made = ProjectStore(projects_root=root)
    await made.apply(CreateProject(name="demo"), USER)
    await made.apply(CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER)
    return made


def stages(*statuses: str) -> list[StageState]:
    return [
        StageState(folder=f"{(index + 1) * 10}-step{index + 1}", status=status)
        for index, status in enumerate(statuses)
    ]


async def record(
    store: ProjectStore,
    run_id: str,
    status: str,
    stage_statuses: tuple[str, ...],
    *,
    created_at: str,
    finished_at: str | None = None,
    kind: str = "agent",
) -> None:
    """A run as the runtime records it: its folder and its run.json, written
    by the run itself."""
    runner = Author(kind="agent_run", id=run_id)
    await store.apply(CreateRunFolder(project="demo", agent="extractor", run_id=run_id), runner)
    state = RunState(
        run_id=run_id,
        project="demo",
        agent="extractor",
        kind=kind,
        status=status,
        created_at=created_at,
        finished_at=finished_at,
        stages=stages(*stage_statuses),
    )
    await store.apply(
        WriteRunState(project="demo", agent="extractor", run_id=run_id, state=state), runner
    )


def status_of(store: ProjectStore, live_runs=(), turns=()) -> ProjectStatus:
    (summary,) = store.list_projects(set(live_runs), set(turns))
    return summary.status


async def test_a_project_with_no_runs_is_idle_and_changed_at_its_last_entry(store):
    (summary,) = store.list_projects(set(), set())
    assert summary.id == "demo"
    assert summary.status == ProjectStatus(kind="idle")
    assert summary.changed_at == store.history("demo").entries[-1].at


async def test_a_live_run_shows_its_stage_and_its_position(store):
    await record(
        store, "20261001-100000", "running", ("finished", "running", "pending"),
        created_at="2026-10-01T10:00:00Z",
    )
    status = status_of(store, live_runs={"demo/extractor/20261001-100000"})
    assert status == ProjectStatus(
        kind="running",
        run_kind="agent",
        agent="extractor",
        stage="20-step2",
        stage_index=2,
        stage_count=3,
        started_at="2026-10-01T10:00:00Z",
        ended_at=None,
    )


async def test_a_running_record_with_no_live_task_reads_as_interrupted(store):
    await record(
        store, "20261001-100000", "running", ("finished", "running", "pending"),
        created_at="2026-10-01T10:00:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index) == ("interrupted", "20-step2", 2)
    # A live run of ANOTHER project, or of another agent, is not this one.
    assert status_of(store, live_runs={"other/extractor/20261001-100000"}).kind == "interrupted"


async def test_a_failed_run_names_the_stage_it_failed_at(store):
    await record(
        store, "20261001-100000", "failed", ("finished", "finished", "failed"),
        created_at="2026-10-01T10:00:00Z", finished_at="2026-10-01T10:05:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index, status.stage_count) == ("failed", "30-step3", 3, 3)
    assert status.ended_at == "2026-10-01T10:05:00Z"


async def test_a_finished_run_names_no_stage(store):
    await record(
        store, "20261001-100000", "finished", ("finished", "finished"),
        created_at="2026-10-01T10:00:00Z", finished_at="2026-10-01T10:05:00Z",
    )
    status = status_of(store)
    assert (status.kind, status.stage, status.stage_index, status.stage_count) == ("finished", None, None, 2)


async def test_the_newest_run_wins_and_a_live_run_wins_over_a_newer_one(store):
    await record(
        store, "20261001-090000", "running", ("running",), created_at="2026-10-01T09:00:00Z"
    )
    await record(
        store, "20261001-110000", "failed", ("failed",),
        created_at="2026-10-01T11:00:00Z", finished_at="2026-10-01T11:01:00Z",
    )
    assert status_of(store).kind == "failed"
    live = status_of(store, live_runs={"demo/extractor/20261001-090000"})
    assert (live.kind, live.started_at) == ("running", "2026-10-01T09:00:00Z")


async def test_a_script_run_has_no_stage(store):
    await record(
        store, "20261001-100000", "finished", (), created_at="2026-10-01T10:00:00Z",
        finished_at="2026-10-01T10:00:02Z", kind="script",
    )
    status = status_of(store)
    assert (status.kind, status.run_kind, status.stage, status.stage_count) == ("finished", "script", None, None)


async def test_a_live_assistant_turn_sets_assistant_working(store):
    status = status_of(store, turns={"demo"})
    assert status.assistant_working is True and status.kind == "idle"
    assert status_of(store, turns={"other"}).assistant_working is False


async def test_changed_at_is_the_newest_of_the_last_entry_and_the_runs(store):
    await record(
        store, "20261001-100000", "finished", ("finished",),
        created_at="2026-10-01T10:00:00Z", finished_at="2999-01-01T00:00:00Z",
    )
    (summary,) = store.list_projects(set(), set())
    assert summary.changed_at == "2999-01-01T00:00:00Z"


async def test_project_ids_lists_the_projects_without_their_status(store):
    await store.apply(CreateProject(name="alpha"), USER)
    assert store.project_ids() == ["alpha", "demo"]
```

`backend/tests/test_ws.py` (new):

```python
"""Phase 9 Task 6 (R14): the app-level topic of /ws — one per user — and
its `project.status` frames."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.test_run_api import running_app, settle  # noqa: F401 — `running_app` is a fixture
from wocai.hub import user_topic
from wocai.main import create_app, notify_project_status


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("WOCAI_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("WOCAI_CONFIG_ROOT", str(tmp_path / "config"))
    monkeypatch.delenv("WOCAI_STATIC_ROOT", raising=False)
    (tmp_path / "projects").mkdir()
    return create_app()


def test_the_user_topic_names_the_user_and_is_no_project_id():
    assert user_topic("local") == "user:local"


async def test_a_run_sends_project_status_on_the_user_topic_from_running_to_finished(running_app):
    http, app = running_app
    queue = app.state.hub.subscribe(user_topic("local"))
    started = await http.post("/api/projects/demo/agents/extractor/runs")
    assert started.status_code == 200, started.text
    await settle(app)
    frames = [queue.get_nowait() for _ in range(queue.qsize())]
    assert frames, "no frame reached the user topic"
    assert {frame["type"] for frame in frames} == {"project.status"}  # no project event here
    first, last = frames[0]["payload"], frames[-1]["payload"]
    assert first["project"] == "demo"
    assert first["status"]["kind"] == "running"
    assert (first["status"]["agent"], first["status"]["stage_count"]) == ("extractor", 2)
    assert last["status"]["kind"] == "finished" and last["changed_at"] is not None
    listed = (await http.get("/api/projects")).json()["projects"]
    assert listed[0]["id"] == "demo"
    assert listed[0]["status"]["kind"] == "finished"
    assert listed[0]["changed_at"] == last["changed_at"]


def test_a_socket_without_a_project_gets_the_user_topic(app):
    with TestClient(app) as client:
        client.post("/api/projects", json={"name": "demo"})
        client.portal.call(app.state.environments.wait_idle, "demo")
        with client.websocket_connect("/ws") as socket:
            client.portal.call(notify_project_status, app, "demo")
            event = socket.receive_json()
    assert event["type"] == "project.status"
    assert event["payload"]["project"] == "demo"
    assert event["payload"]["status"]["kind"] == "idle"
    assert event["payload"]["status"]["assistant_working"] is False


def test_a_socket_without_a_project_refuses_a_foreign_origin(app):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws", headers={"Origin": "https://evil.example"}):
                pass
    assert refused.value.code == 1008
    assert user_topic("local") not in app.state.hub._subscribers


def test_a_user_topic_cannot_be_asked_for_as_a_project(app):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect("/ws?project=user:local"):
                pass
    assert refused.value.code == 1008
```

`backend/tests/test_project_lifecycle.py:42, 48`: `store.list_projects()` becomes `store.project_ids()` and the assertion `assert store.project_ids() == ["alpha", "beta"]` (and `== ["alpha"]`).

- [ ] **Step 2: Run to see them fail**

Run: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_project_status.py tests/test_ws.py tests/test_project_lifecycle.py -q`
Expected: FAIL — `ImportError: cannot import name 'ProjectStatus' from 'wocai.store.store'` and `cannot import name 'user_topic' from 'wocai.hub'` while the two new files are collected; `AttributeError: 'ProjectStore' object has no attribute 'project_ids'` in `test_project_lifecycle.py`.

- [ ] **Step 3: Implement the status in the store and the live sets**

`backend/wocai/store/store.py`, lines 159-160 are replaced:

```python
class ProjectStatus(BaseModel):
    """What a project is doing (R14), for the picker and the switcher:
    the newest run of the project, a live run first; `idle` with no run."""

    kind: Literal["running", "failed", "finished", "cancelled", "interrupted", "idle"]
    run_kind: Literal["agent", "script"] | None = None
    agent: str | None = None
    stage: str | None = None
    """The stage folder the line names, e.g. "20-extract": the running
    stage, or the one the run failed, was cancelled or was interrupted at."""
    stage_index: int | None = None
    """1-based position of `stage` among the run's stages."""
    stage_count: int | None = None
    started_at: str | None = None
    ended_at: str | None = None
    assistant_working: bool = False
    """An Assistant turn is live in the project."""


class ProjectSummary(BaseModel):
    id: str
    changed_at: str | None
    """The newest of: the last history entry's time, a run's start, resume
    or end. None for a project with no entry and no run."""
    status: ProjectStatus


def _current_stage(state: RunState) -> tuple[int, StageState] | None:
    """The stage a status line names: the first one that did not finish —
    running, failed, cancelled or interrupted — else the first pending one."""
    for index, stage in enumerate(state.stages):
        if stage.status in ("running", "failed", "cancelled", "interrupted"):
            return index, stage
    for index, stage in enumerate(state.stages):
        if stage.status == "pending":
            return index, stage
    return None


def _project_status(runs: list[RunState], assistant_working: bool) -> ProjectStatus:
    """`runs` are as read (`_as_read`): a run is `running` or `pending` only
    when it is live, so a live run wins over a newer one that ended."""
    if not runs:
        return ProjectStatus(kind="idle", assistant_working=assistant_working)
    live = [run for run in runs if run.status in ("running", "pending")]
    run = max(live or runs, key=lambda item: (item.created_at, item.run_id))
    kind = "running" if run.status == "pending" else run.status
    current = None if kind == "finished" else _current_stage(run)
    return ProjectStatus(
        kind=kind,
        run_kind=run.kind,
        agent=run.agent,
        stage=current[1].folder if current else None,
        stage_index=current[0] + 1 if current else None,
        stage_count=len(run.stages) or None,
        started_at=run.created_at,
        ended_at=run.finished_at,
        assistant_working=assistant_working,
    )
```

Lines 511-520 (`list_projects`) are replaced:

```python
    def project_ids(self) -> list[str]:
        """The real folders of the projects root that hold a canvas.json,
        sorted. A link in the projects root is not a project."""
        if not self.projects_root.is_dir():
            return []
        return [
            entry.name
            for entry in sorted(self.projects_root.iterdir(), key=lambda p: p.name)
            if confined.folder_exists(entry) and confined.is_file(entry, CANVAS_FILE)
        ]

    def list_projects(
        self, live_runs: set[str], live_turn_projects: set[str]
    ) -> list[ProjectSummary]:
        """Every project with its status (R14). The caller gives the live
        sets — the store does not import the run manager or the Assistant:
        `live_runs` as `project/agent/run-id` (`RunManager.held_run_keys`),
        `live_turn_projects` the projects with a live Assistant turn. A
        project that goes away during the listing is left out."""
        found: list[ProjectSummary] = []
        for project_id in self.project_ids():
            try:
                found.append(self.project_summary(project_id, live_runs, live_turn_projects))
            except PathError:
                continue
        return found

    def project_summary(
        self, project_id: str, live_runs: set[str], live_turn_projects: set[str]
    ) -> ProjectSummary:
        """One project's status and the time it last changed (R14). Reads
        the run index and the history index; writes nothing."""
        self.project_root(project_id)
        prefix = f"{project_id}/"
        live = {key[len(prefix):] for key in live_runs if key.startswith(prefix)}
        runs = self.list_runs(project_id, live=live)
        entries = self.history(project_id).entries
        stamps = [entries[-1].at] if entries else []
        for run in runs:
            stamps += [at for at in (run.created_at, run.resumed_at, run.finished_at) if at]
        return ProjectSummary(
            id=project_id,
            changed_at=max(stamps) if stamps else None,
            status=_project_status(runs, project_id in live_turn_projects),
        )
```

`agents_using_model` (lines 957-965): `for project_id in self.project_ids():`, `root = self.projects_root / project_id`, and `self.agent_settings(project_id, slug)` / `using.append(f"{project_id}/{slug}")`.

`backend/wocai/store/watcher.py:127-128`: `for project in self._store.project_ids():` (the line `project = summary.id` goes).

`backend/wocai/runtime/runs.py`, after `live_run_ids`:

```python
    def held_run_keys(self) -> set[str]:
        """Every run this manager holds, in every project, as
        `project/agent/run-id`: from the moment its id is minted to the end
        of its task (Phase 9, R14). The project status reads a run in this
        set as live, so a run is `running` from its first `run.changed` on —
        `start` writes that frame before the task is in `_tasks`."""
        return set(self._kinds)
```

`backend/wocai/assistant/service.py`, after `live_turn`:

```python
    def live_projects(self) -> set[str]:
        """The projects whose live turn is `running` (R14). At a turn's end
        `_finish` sets the terminal status before its last event, so the
        status sent for that event says the Assistant is not working."""
        return {project for project, view in self._live.items() if view.status == "running"}
```

- [ ] **Step 4: Implement the topic, the socket and the frames** *(security-expert reviews this step)*

`backend/wocai/hub.py`:

```python
from __future__ import annotations

import asyncio
from collections import defaultdict

CLOSE_SENTINEL = None
"""Put into every subscriber queue at shutdown. A socket loop that reads it
ends; without it the loop blocks on `queue.get()` forever, which is what
wedged uvicorn's reloader and would make `docker stop` wait out its grace
period (BUG-007)."""


def user_topic(user_id: str) -> str:
    """The topic of one user's app-level events (Phase 9, R14):
    `project.status` for that user's projects. It can never be a project
    id: `validate_segment` refuses `:` in a name."""
    return f"user:{user_id}"


class EventHub:
    """Fan-out of events to every client that watches a topic: a project id
    (canvas, file, run, Assistant, history and environment events) or a
    user topic (`user_topic`)."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._seq: dict[str, int] = defaultdict(int)
        self.closed = False

    def subscribe(self, topic: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        if self.closed:
            # A socket that arrives during shutdown is told to go away at
            # once, through the same path an open one takes.
            queue.put_nowait(CLOSE_SENTINEL)
            return queue
        self._subscribers[topic].add(queue)
        return queue

    def unsubscribe(self, topic: str, queue: asyncio.Queue) -> None:
        self._subscribers[topic].discard(queue)

    async def broadcast(self, topic: str, event_type: str, payload: dict, author: dict) -> None:
        if self.closed:
            return
        self._seq[topic] += 1
        event = {
            "type": event_type,
            "seq": self._seq[topic],
            "payload": payload,
            "author": author,
        }
        for queue in list(self._subscribers[topic]):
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

`backend/wocai/api/ws.py`:

```python
from __future__ import annotations

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from wocai.api.deps import current_author, get_hub
from wocai.api.guard import origin_allowed
from wocai.hub import CLOSE_SENTINEL, EventHub, user_topic
from wocai.store.author import Author
from wocai.store.paths import PathError, validate_project_id

router = APIRouter()

# RFC 6455 policy violation: the connection was well-formed but asked for
# something it may not have.
_POLICY_VIOLATION = 1008
# RFC 6455 "going away": the server is shutting down (BUG-007).
_GOING_AWAY = 1001


@router.websocket("/ws")
async def event_socket(
    websocket: WebSocket,
    project: str | None = None,
    hub: EventHub = Depends(get_hub),
    author: Author = Depends(current_author),
) -> None:
    """Subscribe to one project's events, or — with no `project` — to the
    user's own topic (R14: `project.status` for the picker and the
    switcher).

    `project` is validated before anything is accepted or subscribed. The hub
    keys `_subscribers` on this string in a defaultdict, so an unvalidated one
    ("../../etc", "", "a/b") silently mints a subscription bucket for a project
    that cannot exist — the same fail-closed-at-the-boundary rule every HTTP
    route already follows. The user topic comes from `current_author()` only;
    a client cannot name it, because `user:` is no project id.
    """
    if project is not None:
        try:
            validate_project_id(project)
        except PathError:
            await websocket.close(code=_POLICY_VIOLATION)
            return
        topic = project
    else:
        topic = user_topic(author.id)
    # Security I-1: a browser applies no same-origin rule to a WebSocket, so
    # any page could otherwise read the live canvas, chat and history frames.
    if not origin_allowed(websocket.headers.get("origin"), websocket.app.state.settings.allowed_hosts):
        await websocket.close(code=_POLICY_VIOLATION)
        return
    # Subscribed before the accept: an event sent while the accept completes
    # is in the queue, not lost.
    queue = hub.subscribe(topic)
    try:
        await websocket.accept()
        while True:
            event = await queue.get()
            if event is CLOSE_SENTINEL:
                await websocket.close(code=_GOING_AWAY)
                return
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(topic, queue)
```

`backend/wocai/api/projects.py`:
- Imports: `from wocai.api.deps import current_author, get_assistant, get_environments, get_runs, get_store` (plus `get_user_config` from Task 2); `from wocai.assistant.service import AssistantService`; `from wocai.store.store import ProjectStatus, ProjectStore, ProjectSummary, ProjectView`.
- After `ProjectIdView`:

```python
class ProjectStatusPayload(BaseModel):
    """The `project.status` event's payload (R14), sent on the user topic
    after each `run.changed` and when an Assistant turn starts or ends."""

    project: str
    status: ProjectStatus
    changed_at: str | None
```

- Lines 39-41:

```python
@router.get("/projects")
async def list_projects(
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    assistant: AssistantService = Depends(get_assistant),
) -> ProjectListView:
    """Every project with its status and the time it last changed (R14)."""
    return ProjectListView(
        projects=store.list_projects(runs.held_run_keys(), assistant.live_projects())
    )
```

`backend/wocai/main.py`:
- Imports: `from wocai.api.deps import current_author`; `from wocai.api.projects import ProjectStatusPayload`; `from wocai.hub import EventHub, user_topic`.
- Before `create_app`:

```python
STATUS_AUTHOR = {"kind": "agent_run", "id": "project-status"}
"""The author of a `project.status` frame: the system's report of what a
project does, as a run's progress is — no person wrote it."""
```

- `on_run_change` (lines 151-161), at its end: `await notify_project_status(app, project_id)`.
- `on_turn_change` (lines 205-212):

```python
    turn_status: dict[str, str] = {}

    async def on_turn_change(project_id: str, view) -> None:
        # Whole TurnView, replace-not-reconcile — the run.changed discipline.
        await hub.broadcast(
            project_id,
            "assistant.changed",
            view.model_dump(),
            {"kind": "assistant", "id": view.turn_id},
        )
        # A turn's start and its end change the project's status line (R14);
        # the events between them do not.
        if turn_status.get(project_id) != view.status:
            turn_status[project_id] = view.status
            await notify_project_status(app, project_id)
```

- The comment at lines 261-266: "…The socket side of the Origin rule is in `ws.event_socket`, beside `validate_project_id`, so it can close with 1008 instead of a 403 the browser cannot show."
- Before `_report_watcher_end` (line 299):

```python
async def notify_project_status(app: FastAPI, project_id: str) -> None:
    """Send one project's status (R14) to the user topic: after each
    `run.changed`, and when an Assistant turn starts or ends. Phase 9 has
    one user; `current_author()` names them, and Phase 10 changes only what
    it returns. A project renamed or deleted since the event sends
    nothing."""
    state = app.state
    try:
        summary = state.store.project_summary(
            project_id, state.runs.held_run_keys(), state.assistant.live_projects()
        )
    except PathError:
        return
    payload = ProjectStatusPayload(
        project=project_id, status=summary.status, changed_at=summary.changed_at
    )
    await state.hub.broadcast(
        user_topic(current_author().id), "project.status", payload.model_dump(), STATUS_AUTHOR
    )
```

(`on_run_change` and `on_turn_change` name `app`, which `create_app` assigns further down: the two functions run only after the app exists, so the name is bound when they read it.)

`backend/wocai/api/schema.py`: import `from wocai.api.projects import ProjectStatusPayload`; add `ProjectStatusPayload` to `_EXTRA_MODELS` (alphabetical, after `ProjectDeletedPayload`); the module docstring's list of WebSocket shapes adds "`project.status` (`ProjectStatusPayload`, on the user topic)".

Check that no old name is left: `grep -rn "canvas_socket\|list_projects()" backend` finds nothing; `grep -rn "summary.id" backend/wocai` finds nothing.

- [ ] **Step 5: Regenerate the API types**

```
docker compose -f docker-compose.dev.yml run --rm --no-deps -T backend python -m wocai.api.schema > backend/openapi.json
cd frontend && npm run gen:api
```
Expected: `ProjectSummary` has `changed_at` and `status`; `ProjectStatus` and `ProjectStatusPayload` are in the components. `cd frontend && npx vitest run src/api/generated.test.ts` → PASS. The frontend's `api/ws.ts` keeps working: it always sends `?project=`.

- [ ] **Step 6: Run the tests**

`docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest tests/test_project_status.py tests/test_ws.py tests/test_project_lifecycle.py tests/test_api.py tests/test_origin_guard.py tests/test_ws_shutdown.py tests/test_watcher.py -q` → PASS. Then the whole backend suite: `docker compose -f docker-compose.dev.yml run --rm --no-deps backend pytest -q` → PASS.

- [ ] **Step 7: Commit**

```
git add backend/wocai backend/tests backend/openapi.json frontend/src/api/generated.ts
git commit -m "9: project status in GET /projects and project.status on the user topic

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
