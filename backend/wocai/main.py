from __future__ import annotations

import asyncio
import errno
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from wocai.api import router
from wocai.api import ws
from wocai.api.deps import current_author
from wocai.api.guard import FORM_OVERHEAD_BYTES, REQUEST_MAX_BYTES, OriginGuard, RequestSizeGuard
from wocai.api.openapi_doc import install_openapi
from wocai.api.projects import ProjectStatusPayload
from wocai.api.runs import run_view
from wocai.api.transfer import ExportTickets
from wocai.api.static import mount_frontend
from wocai.assistant.service import AssistantService
from wocai.copilot.check import CopilotChecker
from wocai.copilot.login import CopilotLogin
from wocai.copilot.runner import CopilotRunner
from wocai.hub import EventHub, user_topic
from wocai.runtime.runs import RunManager
from wocai.runtime.scripts import LocalScriptExecutor
from wocai.settings import load_settings
from wocai.store import transfer_format
from wocai.store.attempts import AttemptStore
from wocai.store.commands import files as file_commands
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore
from wocai.store.watcher import ProjectWatcher

log = logging.getLogger(__name__)


def configure_logging() -> None:
    """Make INFO lines reach the console of the backend.

    uvicorn configures its own "uvicorn"/"uvicorn.error"/"uvicorn.access"
    loggers but leaves the root logger at its default WARNING level, so an
    unconfigured app never logs an INFO line — the startup "file watcher:
    ..." line included. Idempotent: `basicConfig` is a no-op once the root
    logger has a handler, so a second `create_app()` in the same process
    (every test does this) changes nothing.
    """
    logging.basicConfig(level=logging.INFO)


_STATUS_FOR_CODE = {
    "path_outside_project": 400,
    "invalid_name": 400,
    "store_owned": 400,
    "not_found": 404,
    "project_not_found": 404,
    "name_conflict": 409,
    "invalid_edge": 409,
    # Phase 2. A code missing from this table silently becomes a 400, so each
    # one is added in the task that first raises it.
    "out_of_scope": 403,
    "run_in_progress": 409,
    "upstream_not_produced": 409,
    # Phase 3.
    "turn_in_progress": 409,
    # Phase 4.
    "nothing_to_undo": 409,
    "nothing_to_redo": 409,
    "history_conflict": 409,
    "history_out_of_date": 409,
    "history_unavailable": 409,
    # Phase 5 (security I-1).
    "forbidden_origin": 403,
    # Phase 6 (TASK-056a).
    "write_conflict": 409,
    "unsupported_media_type": 415,
    "file_too_large": 413,
    # Phase 7 (BUG-027 review W3): no run starts while the backend stops.
    "backend_stopping": 503,
    # Phase 8C.
    "arguments_too_large": 400,
    # Phase 9.
    "invalid_config": 409,
    "layout_too_large": 413,
    "import_target": 400,
    "import_source": 400,
    "import_too_large": 413,
    "import_too_many": 413,
    # Pass 4 (CR-015, security M1).
    "request_too_large": 413,
    # Pass 5 (security M2, L2).
    "import_refused": 400,
    "export_refused": 409,
    "export_busy": 409,
    "export_no_space": 507,
    # Pass 5 Task 8 (L3, the import writer).
    "import_busy": 409,
    "import_blocked": 409,
    "import_no_space": 507,
    # Pass 8 (CR-019).
    "copy_too_large": 413,
    "copy_source": 400,
    # TASK-092 (the sandbox).
    "sandbox_setting": 400,
    "sandbox_mode": 409,
}

# Filesystem failures a client can actually understand and act on, mapped onto
# the existing code vocabulary. Anything not listed — EACCES, EIO, ENOSPC — is
# genuine infrastructure breakage, not a client mistake, and is deliberately
# left to surface as a 500: this boundary translates, it does not swallow.
_STATUS_FOR_ERRNO = {
    errno.ENOENT: "not_found",
    errno.ENOTDIR: "not_found",
    errno.EISDIR: "name_conflict",
    errno.EEXIST: "name_conflict",
}


def _envelope(code: str, message: str, detail: str | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=_STATUS_FOR_CODE.get(code, 400),
        content={"error": {"code": code, "message": message, "detail": detail}},
    )


def _plain_msg(error: Any) -> str:
    """A validation error's message as a person reads it: a validator's own
    `ValueError` text, with no "Value error, " in front."""
    msg = error["msg"]
    if error["type"] == "value_error":
        return msg.removeprefix("Value error, ")
    return msg


STATUS_AUTHOR = {"kind": "agent_run", "id": "project-status"}
"""The author of a `project.status` frame: the system's report of what a
project does, as a run's progress is — no person wrote it."""


def create_app() -> FastAPI:
    """Build the app from the settings of the environment (`load_settings`)."""
    configure_logging()
    settings = load_settings()
    hub = EventHub()
    config = ConfigStore(config_root=settings.config_root)
    user_config = UserConfigStore(config)
    defaults = config.app_settings().defaults
    store = ProjectStore(
        projects_root=settings.projects_root, defaults=defaults, exports_root=settings.exports_root
    )
    exports = ExportTickets(store.exports)
    executor = LocalScriptExecutor(venv_scripts=settings.venv_scripts)
    attempts = AttemptStore(settings.config_root)

    async def on_change(project_id: str, info: dict) -> None:
        # The try wraps the conditional, not the other way round: a deleted
        # project is detected by get_project raising, so that branch has to run
        # before the flag is consulted.
        try:
            view = store.get_project(project_id) if info["canvas_changed"] else None
        except PathError:
            try:
                store.project_root(project_id)
            except PathError:
                await hub.broadcast(project_id, "project.deleted", {}, info["author"])
                return
            # The folder is there but canvas.json does not read (a hand edit
            # mid-save, or a corrupt file): say what changed, not "deleted".
            view = None
        if view is not None:
            await hub.broadcast(project_id, "canvas.changed", view.model_dump(), info["author"])
        for path in info["changed_paths"]:
            await hub.broadcast(project_id, "file.changed", {"path": path}, info["author"])
        if info.get("entry") is not None:
            await hub.broadcast(
                project_id,
                "history.changed",
                {"entry": info["entry"], "cursor": info["cursor"]},
                info["author"],
            )

    store.on_change = on_change

    async def on_run_change(project_id: str, state) -> None:
        # The whole RunView, not a delta, for the same reason canvas.changed
        # carries the whole project: the server is authoritative, and a client
        # that reconnects mid-run must be able to replace rather than
        # reconcile (SPEC §12).
        await hub.broadcast(
            project_id,
            "run.changed",
            run_view(state).model_dump(),
            {"kind": "agent_run", "id": state.run_id},
        )
        await notify_project_status(app, project_id)

    # One Copilot runner and one store of attempt folders for the stages and
    # the turns.
    # The path to Copilot of Settings is read at each start (ruling R5).
    runner = CopilotRunner(
        command=settings.copilot_command,
        venv_scripts=settings.venv_scripts,
        settings_path=lambda: config.app_settings().defaults.copilot_path,
        # Read one time: a change of the mode needs a restart (SPEC §5).
        sandbox=config.sandbox_mode(),
    )
    copilot_checker = CopilotChecker()
    copilot_login = CopilotLogin()
    runs = RunManager(
        store=store,
        config=config,
        runner=runner,
        attempts=attempts,
        executor=executor,
        emit=on_run_change,
    )

    async def on_turn_change(project_id: str, view) -> None:
        # Whole TurnView, replace-not-reconcile — the run.changed discipline.
        await hub.broadcast(
            project_id,
            "assistant.changed",
            view.model_dump(),
            {"kind": "assistant", "id": view.turn_id},
        )

    async def on_turn_status(project_id: str) -> None:
        # A turn's start and its end change the project's status line (R14);
        # the events between them do not. The service says when.
        await notify_project_status(app, project_id)

    assistant = AssistantService(
        store=store,
        config=config,
        runs=runs,
        runner=runner,
        attempts=attempts,
        # The watcher is made next; a turn ends long after this is called.
        reconcile=lambda project: watcher.reconcile_project(project),
        emit=on_turn_change,
        on_status=on_turn_status,
    )
    watcher = ProjectWatcher(
        store=store,
        projects_root=settings.projects_root,
        # A disk edit during a run of either kind is that run's record.
        live_run_for=lambda project, agent: (
            runs.active_run_for(project, agent) or runs.live_script_run_for(project, agent)
        ),
        live_runs=runs.live_run_ids,
        # Any other disk edit during a live turn is the turn's (design §8.3).
        live_turn_for=assistant.live_turn_for,
        force_polling=settings.watch_force_polling,
        poll_ms=settings.watch_poll_ms,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        _require_proactor_loop()
        log.info(
            "file watcher: polling every %d ms" % settings.watch_poll_ms
            if settings.watch_force_polling
            else "file watcher: native events"
        )
        # Before the watcher: it watches only a folder that exists.
        store.make_projects_root()
        # The export files a crash left (L2): no ticket of this process
        # names them, so no download can reach them.
        store.exports.sweep()
        # The staging folders that a crashed import left (L1). Before the
        # startup scan, which never reads them as projects either.
        store.sweep_staging()
        # The attempt folders that a crash left (sandbox design §4.1). A
        # folder of another app that runs is skipped.
        attempts.sweep()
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
            # Live runs are cancelled, each with a run.log line, and read back
            # as interrupted (BUG-027); the cancel ends each Copilot process
            # tree. A live Assistant turn is stopped the same way, with an
            # assistant.log line, and reads back as interrupted (ruling R34,
            # F13). A Copilot check that runs is stopped with its tree too,
            # and so is a sign-in to Copilot that waits (SPEC §8). The five
            # waits run at the same time, each with a bound of about 5 s.
            await asyncio.gather(
                runs.stop(timeout_s=5),
                assistant.stop(timeout_s=5),
                asyncio.wait([task], timeout=5),
                copilot_checker.aclose(),
                copilot_login.aclose(),
            )

    app = FastAPI(title="Wocai", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.state.hub = hub
    app.state.config = config
    app.state.user_config = user_config
    app.state.runner = runner
    app.state.copilot_checker = copilot_checker
    app.state.copilot_login = copilot_login
    app.state.runs = runs
    app.state.watcher = watcher
    app.state.assistant = assistant
    app.state.exports = exports
    app.include_router(router, prefix="/api")
    app.include_router(ws.router)
    mount_frontend(app, settings.static_root)
    # The served `/openapi.json` is the document `wocai.api.schema` dumps.
    install_openapi(app)
    # Security M1: the size limit is added first, so it is the innermost and
    # runs after the Host and Origin checks, and still before the router
    # reads a byte of the body.
    app.add_middleware(
        RequestSizeGuard,
        upload_limit=file_commands.IMPORT_TOTAL_MAX_BYTES + FORM_OVERHEAD_BYTES,
        # Security L5: the project import's cap of the uncompressed files (1 GiB)
        # plus a margin for the zip's own records and the form (8 MiB).
        project_import_limit=transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES
        + transfer_format.ZIP_MARGIN_BYTES,
        other_limit=REQUEST_MAX_BYTES,
        refuse=lambda message: _envelope("request_too_large", message),
    )
    # Security I-1. The last middleware added is the outermost, so the Host
    # check runs first: a DNS-rebound name is refused before anything reads
    # the request, and a foreign page's POST or socket is refused next. The
    # socket side of the Origin rule is in `ws.event_socket`, beside
    # `validate_project_id`, so it can close with 1008 instead of a 403 the
    # browser cannot show.
    app.add_middleware(
        OriginGuard,
        allowed_hosts=settings.allowed_hosts,
        refuse=lambda message: _envelope("forbidden_origin", message),
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts), www_redirect=False
    )

    @app.exception_handler(PathError)
    async def handle_path_error(request: Request, exc: PathError) -> JSONResponse:
        return _envelope(exc.code, exc.message, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """FastAPI's own 422, with one change: each error keeps `loc`, `msg`
        and `type`, and never the `input` or the `ctx`. The input is what the
        client sent: a mis-shaped value would come back in the response
        (security L2), and `Infinity` or `NaN` is a number that no JSON
        response can write. The error still names the field (`loc`). A
        validator's own message loses pydantic's "Value error, " prefix: the
        UI shows `msg` as it is."""
        detail = [
            {"loc": error["loc"], "msg": _plain_msg(error), "type": error["type"]}
            for error in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.exception_handler(OSError)
    async def handle_os_error(request: Request, exc: OSError) -> JSONResponse:
        """Turn a filesystem failure into the standard envelope, naming the path.

        A project folder is a folder a human is invited to edit, so the
        file-first premise (SPEC §3) guarantees these: someone deletes
        canvas.json, or files/, or the project moves out from under a request
        mid-flight. Untranslated they reach the client as `text/plain
        Internal Server Error`, which the frontend can only report as
        `TRANSPORT_ERROR 500` — no code, no path, nothing actionable.
        """
        code = _STATUS_FOR_ERRNO.get(exc.errno)
        if code is None:
            raise exc
        return _envelope(code, f"{_name(exc.filename, settings.projects_root)}: {exc.strerror}")

    return app


async def notify_project_status(app: FastAPI, project_id: str) -> None:
    """Send one project's status (R14) to the user topic: after each
    `run.changed`, and from the Assistant service's `on_status` hook when a
    turn starts and after it has ended. Wocai has one user;
    `current_author()` names them (the auth seam is inert, SPEC §16). The status is a report, never a condition: this runs inside a
    run's notify and the turn's status hook, so any failure to read or to send it —
    a project renamed or deleted since the event, a disk error, a socket
    that fails — is logged and sends nothing, and the run or the turn goes
    on."""
    state = app.state
    try:
        summary = state.store.project_summary(
            project_id, state.runs.held_run_keys(), state.assistant.live_projects()
        )
        payload = ProjectStatusPayload(
            project=project_id, status=summary.status, changed_at=summary.changed_at
        )
        await state.hub.broadcast(
            user_topic(current_author().id), "project.status", payload.model_dump(), STATUS_AUTHOR
        )
    except Exception:  # noqa: BLE001
        log.exception("project.status for %s failed", project_id)


def _require_proactor_loop() -> None:
    """Stop the start on an event loop that cannot start subprocesses
    (copilot-local design §6): scripts and Copilot would fail later, at
    their first run, with an error that names nothing."""
    loop = asyncio.get_running_loop()
    if not isinstance(loop, asyncio.ProactorEventLoop):
        raise RuntimeError(
            f"Wocai cannot run on {type(loop).__name__}: on Windows it cannot start "
            "scripts or Copilot. Start the app with `python -m wocai`. "
            "Never use uvicorn --reload or --workers: they choose this loop."
        )


def _report_watcher_end(task: asyncio.Task) -> None:
    """A watcher that dies takes disk-edit history with it, silently, unless
    someone says so. Cancellation at shutdown is the one quiet exit."""
    if task.cancelled():
        return
    if task.exception() is not None:
        log.error("file watcher stopped: disk edits are no longer recorded", exc_info=task.exception())


def _name(filename: object, projects_root: Path) -> str:
    """Name the offending path relative to the projects root, never absolutely.

    An absolute path (`<projects root>/demo/canvas.json`) is noise to a user
    who looks at the project folder, and shows the server's layout for free.
    """
    if not isinstance(filename, (str, Path)):
        return "path"
    try:
        return Path(filename).resolve().relative_to(projects_root.resolve()).as_posix()
    except (OSError, ValueError):
        return Path(filename).name


app = create_app()
