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
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

INDEX = "index.html"
ASSETS_PREFIX = "assets/"
_PAGE_METHODS = ("GET", "HEAD")

_INDEX_CACHE = "no-cache"
"""The entry point must be re-validated on every load: after an image
upgrade a cached index.html would name asset hashes that no longer exist."""
_ASSET_CACHE = "public, max-age=31536000, immutable"
"""Vite names every asset by content hash, so a URL never changes meaning."""


def _is_app_path(path: str) -> bool:
    """The two path roots the API owns. A GET under them that no route
    matched (a typo, a POST-only route, `/ws` over plain HTTP) is a client
    error and must stay a 404, never `index.html`: SPEC §12 wants every API
    error in the JSON envelope, and dev (no mount) already answers 404."""
    return path.startswith("api/") or path == "ws" or path.startswith("ws/")


class SpaStaticFiles(StaticFiles):
    """`StaticFiles` with the single-page-app fallback: a GET or HEAD for a
    path that is not a file and has no extension gets `index.html`, so a
    client route survives a reload. A missing asset (`/assets/x.js`) and a
    path under `/api/` or `/ws` are still a 404."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            # This Starlette raises 404 rather than returning it, so the
            # fallback is decided from the exception, not a status code.
            if (
                exc.status_code != 404
                or scope["method"] not in _PAGE_METHODS
                or "." in path.rsplit("/", 1)[-1]
                or _is_app_path(path)
            ):
                raise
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
