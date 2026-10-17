"""The Origin check (security I-1).

A browser sends an `Origin` header on every cross-site request that can
change state — a form POST, a `fetch` with a body, a WebSocket upgrade —
and never lets a page remove it. So the header is the one reliable sign
that a request came from a page that is not this app. A request with no
`Origin` (curl, the healthcheck, a same-page GET) passes: it is not a
browser cross-site request.

The Host check is Starlette's `TrustedHostMiddleware`, added beside this
one in `create_app`; the two share `Settings.allowed_hosts`.

The size check (`RequestSizeGuard`) stands in front of the router for a
different reason: Starlette stores an upload in a temporary file while it
parses the form, before any route code runs, so a route cannot stop a body
that is too large (security M1).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

FORBIDDEN_ORIGIN = "forbidden_origin"
"""The error code of a refused request; `main._STATUS_FOR_CODE` maps it."""

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
"""Origins on this machine pass whatever the port: the Vite dev server
(5173), the e2e UI (5174) and the app itself (8700)."""

STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def origin_allowed(origin: str | None, allowed_hosts: Sequence[str]) -> bool:
    """True when the request may change state or open a socket.

    `Origin: null` (a sandboxed page, a redirect chain) has no host and is
    refused like any other foreign origin — fail closed.
    """
    if origin is None:
        return True
    host = urlsplit(origin).hostname
    if host is None:
        return False
    return host in LOOPBACK_HOSTS or host in {name.strip("[]") for name in allowed_hosts}


def forbidden_message(origin: str) -> str:
    return f"Requests from {origin} may not change this Wocai — it answers its own pages only."


class OriginGuard:
    """Refuse a state-changing HTTP request from a foreign origin.

    A pure ASGI middleware, not `BaseHTTPMiddleware`: it decides from the
    headers alone and must not buffer a body or a streamed response.
    `refuse` builds the response so the standard error envelope stays
    defined in one place (`main._envelope`).
    """

    def __init__(
        self, app: ASGIApp, *, allowed_hosts: Sequence[str], refuse: Callable[[str], Response]
    ) -> None:
        self.app = app
        self.allowed_hosts = tuple(allowed_hosts)
        self.refuse = refuse

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in STATE_CHANGING_METHODS:
            origin = Headers(scope=scope).get("origin")
            if not origin_allowed(origin, self.allowed_hosts):
                await self.refuse(forbidden_message(origin))(scope, receive, send)
                return
        await self.app(scope, receive, send)


REQUEST_MAX_BYTES = 32 * 1024 * 1024
"""The largest request body of every route but the upload and the project
import: 32 MiB (SPEC §11). The editor cannot save a larger file."""

FORM_OVERHEAD_BYTES = 1024 * 1024
"""What the upload route accepts above the import cap, for the boundaries and
headers of the multipart form."""

# Matched with `fullmatch`: a `$` also matches before a final newline, so a
# request for `/files%0A` would get the upload limit.
_UPLOAD_ROUTE = re.compile(r"/api/projects/[^/]+/files")
# The project import (Pass 5, security L5): one exact path, POST only. It
# holds no project id, so no name in the path can choose this limit.
_PROJECT_IMPORT_ROUTE = re.compile(r"/api/project-imports")

_MIB = 1024 * 1024


def too_large_message(limit: int) -> str:
    size = f"{limit // _MIB} MiB" if limit % _MIB == 0 else f"{limit} bytes"
    return f"The request body is too large. This route accepts {size} at most."


class _BodyTooLarge(Exception):
    """Raised inside `receive` when a body with no length passes the limit."""


class RequestSizeGuard:
    """Refuse a request body over the limit of its route before the app stores
    any of it (security M1, SPEC §11). Three limits: the file upload, the
    project import (security L5) and every other route.

    A `Content-Length` over the limit gets 413 at once and the app is not
    called. A body with no length (chunked) is counted as it arrives: at the
    limit the app's `receive` raises, whatever the app answers after that is
    dropped, and 413 is sent. WebSocket and lifespan scopes pass untouched.
    Pure ASGI, like `OriginGuard`: it buffers nothing.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        upload_limit: int,
        project_import_limit: int,
        other_limit: int,
        refuse: Callable[[str], Response],
    ) -> None:
        self.app = app
        self.upload_limit = upload_limit
        self.project_import_limit = project_import_limit
        self.other_limit = other_limit
        self.refuse = refuse

    def limit_for(self, scope: Scope) -> int:
        if scope["method"] != "POST":
            return self.other_limit
        path = scope["path"]
        if _PROJECT_IMPORT_ROUTE.fullmatch(path) is not None:
            return self.project_import_limit
        if _UPLOAD_ROUTE.fullmatch(path) is not None:
            return self.upload_limit
        return self.other_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope)
        refusal = self.refuse(too_large_message(limit))
        # ASCII digits only: "²".isdigit() is true, and int("²") fails.
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isascii() and declared.isdigit() and int(declared) > limit:
            await refusal(scope, receive, send)
            return
        seen = 0
        exceeded = False

        async def counted() -> Message:
            nonlocal seen, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def answered(message: Message) -> None:
            # FastAPI turns any error while it reads a body into its own
            # 400; that answer is not the one to send.
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, counted, answered)
        except _BodyTooLarge:
            pass
        if exceeded:
            await refusal(scope, receive, send)
