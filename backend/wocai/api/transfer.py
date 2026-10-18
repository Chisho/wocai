"""The export of a project (Pass 5, security M2 and L2), in two steps.

`POST /projects/{id}/export` checks that nothing works in the project, has
the store write one snapshot zip into the export area, and gives its facts
and a single-use token: 128 bits, valid 10 minutes, bound to the author.
`GET /exports/{token}` streams the file once and removes it — at the end of
the stream and when the client goes away. `DELETE /exports/{token}` cancels
an export that was not downloaded. A token that is not downloaded expires,
and its file is removed then; the startup sweep (`main.lifespan`) removes
the files that a crash left.

`POST /project-imports` makes a new project from an export (security L5,
I6, H1, M5). Starlette keeps the upload in a temporary file, not in
memory. The size guard has a limit for this one path: a declared length
over it is refused before the app reads a byte, and a body with no length
is cut when its count passes the limit. The import starts no Sync: the
requirements files come from the sender.

The tickets live in app memory: a token is a right to one download, not
state. The files are the store's (`ExportArea`); this module never touches
disk.
"""

from __future__ import annotations

import asyncio
import re
import secrets
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import BinaryIO, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from wocai.api.deps import (
    current_author,
    get_assistant,
    get_config,
    get_environments,
    get_exports,
    get_runs,
    get_settings,
    get_store,
)
from wocai.api.guard import FORBIDDEN_ORIGIN, forbidden_message, origin_allowed
from wocai.api.projects import _refuse_during_sync, _refuse_during_turn
from wocai.assistant.service import AssistantService
from wocai.runtime.environment import EnvironmentManager
from wocai.runtime.runs import RunManager
from wocai.settings import Settings
from wocai.store.commands import Author
from wocai.store.config import ConfigStore
from wocai.store.export import ExportArea
from wocai.store.paths import PathError, printable_cut
from wocai.store.store import ProjectStore

router = APIRouter()

EXPORT_TOKEN_TTL_S = 600
"""A token is valid 10 minutes (M2)."""
EXPORTS_PER_APP = 2
"""At most two exports wait or stream in the app at one time (M2)."""
DOWNLOAD_BLOCK_BYTES = 64 * 1024

_TOKEN = re.compile(r"[0-9a-f]{32}")
"""Used with `fullmatch` only: `$` also matches before a final newline."""

NOT_AVAILABLE = "This download is not available. Export the project again."


@dataclass
class _Ticket:
    project: str
    author: str
    state: Literal["reserved", "pending", "streaming"] = "reserved"
    token: str | None = None
    name: str | None = None
    """The file in the export area, from `issue` on."""
    expires: float = 0.0
    """On the tickets' clock, from `issue` on."""


class ExportTickets:
    """The exports that are made, wait for their download, or stream now:
    at most one for each project and `EXPORTS_PER_APP` for the app.

    A ticket is `reserved` while the store writes its snapshot, `pending`
    from `issue` until `take`, and `streaming` from `take` until `finish`.
    Everything here is synchronous, so two requests never see one ticket
    half changed."""

    def __init__(
        self,
        area: ExportArea,
        *,
        ttl_s: float = EXPORT_TOKEN_TTL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.area = area
        self.ttl_s = ttl_s
        self.clock = clock
        self._by_project: dict[str, _Ticket] = {}
        self._by_token: dict[str, _Ticket] = {}

    def reserve(self, project: str, author: str) -> None:
        """Hold a place for a new export of `project`. A pending export of
        the project is discarded: the new one replaces it. The expired
        pending exports go first, so that none holds a place."""
        self.purge()
        held = self._by_project.get(project)
        if held is not None and held.state == "pending":
            self._drop(held)
            held = None
        if held is not None:
            raise PathError(
                "export_busy",
                "An export of this project is in progress. Export it again when it has ended.",
            )
        if len(self._by_project) >= EXPORTS_PER_APP:
            raise PathError(
                "export_busy",
                f"{EXPORTS_PER_APP} exports wait for their download. Download or cancel one, "
                "then export.",
            )
        self._by_project[project] = _Ticket(project=project, author=author)

    def release(self, project: str) -> None:
        """Give back the place of a reserved export that failed."""
        held = self._by_project.get(project)
        if held is not None and held.state == "reserved":
            del self._by_project[project]

    def issue(self, project: str, author: str, name: str) -> tuple[str, str]:
        """Make the reserved export of `project` a download: the token and
        its expiry (ISO 8601, UTC). The purge runs when the token expires."""
        held = self._by_project.get(project)
        if held is None or held.state != "reserved" or held.author != author:
            # Not reachable through the route: reserve and issue are one
            # request. The file must not stay with no ticket.
            self.area.remove(name)
            raise PathError("not_found", NOT_AVAILABLE)
        token = secrets.token_hex(16)
        held.state = "pending"
        held.token = token
        held.name = name
        held.expires = self.clock() + self.ttl_s
        self._by_token[token] = held
        asyncio.get_running_loop().call_later(self.ttl_s, self.purge)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self.ttl_s)
        return token, expires_at.strftime("%Y-%m-%dT%H:%M:%SZ")

    def take(self, token: str, author: str) -> tuple[str, str]:
        """Start the one download of `token`: the file name and the project.
        An unknown, used, expired or foreign token is not found; a foreign
        token stays valid for its author."""
        held = self._pending(token, author)
        held.state = "streaming"
        assert held.name is not None
        return held.name, held.project

    def finish(self, token: str) -> None:
        """The download has ended, completely or not: remove the file and
        the ticket."""
        held = self._by_token.get(token)
        if held is not None:
            self._drop(held)

    def discard(self, token: str, author: str) -> None:
        """Cancel a pending export of this author."""
        self._drop(self._pending(token, author))

    def purge(self) -> None:
        """Remove the pending exports whose token has expired, with their
        files. A download that streams now is not cut."""
        now = self.clock()
        for held in list(self._by_token.values()):
            if held.state == "pending" and held.expires <= now:
                self._drop(held)

    def _pending(self, token: str, author: str) -> _Ticket:
        held = self._by_token.get(token)
        if held is not None and held.state == "pending" and held.expires <= self.clock():
            self._drop(held)
            held = None
        if held is None or held.state != "pending" or held.author != author:
            raise PathError("not_found", NOT_AVAILABLE)
        return held

    def _drop(self, held: _Ticket) -> None:
        if self._by_project.get(held.project) is held:
            del self._by_project[held.project]
        if held.token is not None:
            self._by_token.pop(held.token, None)
        if held.name is not None:
            self.area.remove(held.name)


class ProjectExportView(BaseModel):
    token: str
    """The single-use download token: 32 lowercase hex characters (128 bits)."""
    file_name: str
    """`<project id>.zip`, the name the download gets."""
    expires_at: str
    """When the token expires, ISO 8601 UTC."""
    zip_bytes: int
    content_bytes: int
    files: int
    left_out: int
    importable: bool
    warnings: list[str]


@router.post("/projects/{project_id}/export")
async def export_project(
    project_id: str,
    request: Request,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    environments: EnvironmentManager = Depends(get_environments),
    assistant: AssistantService = Depends(get_assistant),
    config: ConfigStore = Depends(get_config),
    tickets: ExportTickets = Depends(get_exports),
    author: Author = Depends(current_author),
) -> ProjectExportView:
    """Write one snapshot of the project and give its facts and the token
    of its download. Nothing may work in the project during it: a run, a
    sync or an Assistant turn refuses the export (409)."""
    store.project_root(project_id)
    run = runs.busy(project_id)
    if run is not None:
        raise PathError(
            "run_in_progress",
            f"Run {run} is in progress. Export the project when the run has ended.",
        )
    _refuse_during_sync(environments, project_id, action="Export it")
    _refuse_during_turn(assistant, project_id, action="Export it")
    try:
        scanner = config.key_scanner()
    except PathError as exc:
        raise PathError(
            "export_refused",
            "The model settings cannot be read, so the export cannot check the files for keys. "
            "Correct the models in Settings, then export.",
        ) from exc
    tickets.reserve(project_id, author.id)
    try:
        snapshot = await store.export_snapshot(
            project_id, scanner, app_version=request.app.version
        )
    except BaseException:
        tickets.release(project_id)
        raise
    token, expires_at = tickets.issue(project_id, author.id, snapshot.name)
    return ProjectExportView(
        token=token,
        file_name=f"{project_id}.zip",
        expires_at=expires_at,
        **snapshot.facts.model_dump(),
    )


def _blocks(handle: BinaryIO) -> Iterator[bytes]:
    with handle:
        while block := handle.read(DOWNLOAD_BLOCK_BYTES):
            yield block


class _OneShotDownload(StreamingResponse):
    """A streamed export file whose ticket ends with the response: at the
    end of the stream, and when the client goes away mid-stream (L2)."""

    def __init__(
        self,
        tickets: ExportTickets,
        token: str,
        handle: BinaryIO,
        *,
        headers: dict[str, str],
    ) -> None:
        self._tickets = tickets
        self._token = token
        self._handle = handle
        self._iterator = _blocks(handle)
        super().__init__(self._iterator, media_type="application/zip", headers=headers)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                # The generator does not run now: a cancelled block read is
                # waited for, so close() cannot meet a running generator.
                self._iterator.close()
                self._handle.close()
            finally:
                self._tickets.finish(self._token)


def _refuse_cross_site(request: Request, settings: Settings) -> None:
    """A download is a GET, which the Origin guard lets pass. A page of
    another site must not take a token it may have seen: the browser says
    `Sec-Fetch-Site: cross-site`, or sends an Origin the app does not
    answer to. The ticket is not taken then."""
    origin = request.headers.get("origin")
    if not origin_allowed(origin, settings.allowed_hosts):
        raise PathError(FORBIDDEN_ORIGIN, forbidden_message(printable_cut(origin or "")))
    if request.headers.get("sec-fetch-site", "").strip().lower() == "cross-site":
        raise PathError(
            FORBIDDEN_ORIGIN,
            "A page of another site may not download an export. Export the project in Wocai, "
            "then download it.",
        )


def _safe_filename_char(char: str) -> bool:
    """Printable ASCII that needs no escape in a quoted string; "%" is out
    too, as some browsers decode it in `filename`."""
    return " " <= char <= "~" and char not in '"\\%'


def _attachment(file_name: str) -> str:
    """The `Content-Disposition` of a download (RFC 6266). A name of
    printable ASCII goes out as it is. Another name (a project folder
    renamed by hand can hold any letter) goes out twice: an ASCII fallback,
    with "_" for each other character, and the UTF-8 form (RFC 8187).
    A header is Latin-1, so the UTF-8 name cannot go out plain."""
    if all(_safe_filename_char(char) for char in file_name):
        return f'attachment; filename="{file_name}"'
    fallback = "".join(char if _safe_filename_char(char) else "_" for char in file_name)
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(file_name, safe='')}"


@router.get(
    "/exports/{token}",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
async def download_export(
    token: str,
    request: Request,
    store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
    tickets: ExportTickets = Depends(get_exports),
    author: Author = Depends(current_author),
) -> Response:
    """Stream the export file of `token` once. Then the file and the token
    are gone: a second GET is 404."""
    if not _TOKEN.fullmatch(token):
        raise PathError("not_found", NOT_AVAILABLE)
    _refuse_cross_site(request, settings)
    name, project = tickets.take(token, author.id)
    # From `take` on, every error ends the ticket: a ticket that stays
    # `streaming` with no stream would hold its project and an app slot
    # until a restart.
    handle: BinaryIO | None = None
    try:
        size = store.exports.size(name)
        handle = store.exports.open(name)
        return _OneShotDownload(
            tickets,
            token,
            handle,
            headers={
                "Content-Disposition": _attachment(f"{project}.zip"),
                "Content-Length": str(size),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
    except BaseException:
        if handle is not None:
            handle.close()
        tickets.finish(token)
        raise


@router.delete("/exports/{token}", status_code=204)
async def cancel_export(
    token: str,
    tickets: ExportTickets = Depends(get_exports),
    author: Author = Depends(current_author),
) -> Response:
    """Cancel an export that was not downloaded: its file is removed."""
    if not _TOKEN.fullmatch(token):
        raise PathError("not_found", NOT_AVAILABLE)
    tickets.discard(token, author.id)
    return Response(status_code=204)


class ImportedAgentView(BaseModel):
    agent: str
    model: str | None
    """The model label in the agent's `agent.json`, as the sender wrote it;
    None: the agent has no model."""
    configured: bool
    """True when a model of this label is configured here (M5)."""


class ProjectImportView(BaseModel):
    id: str
    """The id of the new project."""
    agents: list[ImportedAgentView]
    """Sorted by agent."""


def _configured_labels(config: ConfigStore) -> set[str]:
    """The labels of the configured models. Model settings that cannot be
    read give none: the import never stops because of a model, and each
    agent then reads as not configured."""
    try:
        return {model.label for model in config.list_models()}
    except PathError:
        return set()


@router.post("/project-imports")
async def import_project(
    upload: UploadFile = File(...),
    store: ProjectStore = Depends(get_store),
    environments: EnvironmentManager = Depends(get_environments),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> ProjectImportView:
    """Import an export zip as a new project, and name each agent's model.
    The import writes no history entry and starts no Sync (H1): the user
    reads the requirements files, then presses Sync."""
    result = await store.import_project(upload.file, author)
    # I6: a venv can stay at this path from a project deleted by hand. The
    # new project must not use it.
    await environments.forget(store.project_root(result.project_id))
    labels = _configured_labels(config)
    return ProjectImportView(
        id=result.project_id,
        agents=[
            ImportedAgentView(
                agent=imported.agent,
                model=imported.model,
                configured=imported.model is not None and imported.model in labels,
            )
            for imported in result.agents
        ],
    )
