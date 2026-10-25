from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field, field_validator

from wocai.api.deps import current_author, get_config, get_runs, get_store
from wocai.api.objects import MutationResponse, assert_no_live_run, respond, run
from wocai.runtime.runs import RunManager
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    DeleteFile,
    ImportedFile,
    ImportFiles,
    MoveFile,
    SaveCopy,
    WriteFile,
)
from wocai.store.commands.files import ImportCaps, check_stamp
from wocai.store.config import ConfigStore
from wocai.store.paths import (
    ASSISTANT_MEMORY,
    MAX_RELPATH_BYTES,
    PathError,
    assert_import_target,
    normalize_relpath,
)
from wocai.store.store import (
    RANGE_MAX_BYTES,
    RANGE_MIN_BYTES,
    FileContent,
    FileIndex,
    FileRange,
    FolderListing,
    ProjectStore,
)

router = APIRouter()

RAW_FILE_MAX_BYTES = 20 * 1024 * 1024
"""The raw-file route's size cap (D8a's "raw-file route"): a file window
renders a raster image inline, not a project-sized blob."""

# Sniffed from the bytes themselves, never the extension or a client-sent
# Content-Type — an attacker-named ".png" holding an SVG or HTML payload must
# not be served as one. Order does not matter: the signatures do not overlap.
_IMAGE_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


def _sniff_image_type(data: bytes) -> str | None:
    """The content type of `data` if it is one of the four raster formats the
    raw-file route serves, by magic bytes — `None` for anything else,
    including an SVG or an HTML file wearing an image extension."""
    for signature, content_type in _IMAGE_SIGNATURES:
        if data.startswith(signature):
            return content_type
    # WEBP: a RIFF container whose form type (bytes 8-11) is "WEBP" — the
    # four-byte size field between them is the container's, not the sniff's,
    # concern.
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class FileText(BaseModel):
    text: str
    base_sha: str | None = None


@router.get("/projects/{project_id}/file")
async def read_file(
    project_id: str, path: str, store: ProjectStore = Depends(get_store)
) -> FileContent:
    return store.read_file(project_id, path)


@router.get("/projects/{project_id}/listing")
def list_folder(
    project_id: str, path: str, store: ProjectStore = Depends(get_store)
) -> FolderListing:
    """One folder of the Files panel (SPEC §4). Only folders under files/,
    agents/ and environment/; links, store-owned and temp names are not
    listed. Plain `def`: the scan runs in the thread pool."""
    return store.list_folder(project_id, path)


@router.get("/projects/{project_id}/index")
def file_index(project_id: str, root: str, store: ProjectStore = Depends(get_store)) -> FileIndex:
    """Every file below `root` (files, agents or environment), sorted and
    capped — the `@` list and the Files panel's search."""
    return store.file_index(project_id, root)


@router.get("/projects/{project_id}/file/range")
def read_range(
    project_id: str,
    path: str,
    offset: int = 0,
    length: int = Query(RANGE_MAX_BYTES, ge=RANGE_MIN_BYTES, le=RANGE_MAX_BYTES),
    store: ProjectStore = Depends(get_store),
) -> FileRange:
    """A part of a file as text: the Console's tail of run.log (R8), the
    head of a text thumbnail (R10). A negative `offset` counts from the
    end. The next read starts at the answer's `end`."""
    return store.read_range(project_id, path, offset, length)


@router.put("/projects/{project_id}/file")
async def write_file(
    project_id: str,
    path: str,
    body: FileText,
    store: ProjectStore = Depends(get_store),
    config: ConfigStore = Depends(get_config),
    author: Author = Depends(current_author),
) -> MutationResponse:
    # The Assistant's project memory is an ordinary project file, but its
    # sink is the model provider (it is read into every turn's prompt). The
    # store cannot see the config store, so the key check lives here, the
    # same refusal ConfigStore gives its own memory file (security M2b).
    if normalize_relpath(path).as_posix().casefold() == ASSISTANT_MEMORY and config.contains_secret(body.text):
        raise PathError("invalid_name", "Memory may not hold an API key")
    cmd = WriteFile(project=project_id, path=path, text=body.text, base_sha=body.base_sha)
    return await run(store, cmd, author, project_id)


@router.delete("/projects/{project_id}/file")
async def delete_file(
    project_id: str,
    path: str,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    cmd = DeleteFile(project=project_id, path=path)
    return await run(store, cmd, author, project_id)


@router.get(
    "/projects/{project_id}/raw",
    response_class=Response,
    responses={
        200: {
            "content": {
                "image/png": {},
                "image/jpeg": {},
                "image/gif": {},
                "image/webp": {},
            },
            "description": "The raw image bytes, content-sniffed (SPEC §4).",
        },
    },
)
def read_raw_file(
    project_id: str,
    path: str,
    v: str | None = None,
    store: ProjectStore = Depends(get_store),
) -> Response:
    """A raster image for a file window (D8a's raw-file route, SPEC §4, §11).

    `v` is the file's `modified_at` from the listing (R10). With it the
    browser may keep the image for five minutes — a new write gives a new
    `v`, so a kept image is never a stale one; without it, or with an empty
    value, nothing is kept.

    Confined by `read_bytes` like every other read, and bounded by it too:
    the size cap lives in the store (`max_bytes`), which checks `stat()`
    before ever opening the file and bounds the read itself, so a hostile or
    merely huge file cannot be pulled fully into memory through one image
    window. Plain `def`, not `async def` — FastAPI runs a sync route in its
    thread pool, so a read up to the cap does not block the event loop.

    Only the four raster types below are ever served, chosen by content
    sniffing so a mislabeled file (an SVG or an HTML payload named `x.png`)
    cannot ride the extension through — SVG and HTML are never served from
    the app's origin.
    """
    data = store.read_bytes(project_id, path, max_bytes=RAW_FILE_MAX_BYTES)
    content_type = _sniff_image_type(data)
    if content_type is None:
        raise PathError("unsupported_media_type", f"{path!r} is not a supported image type")
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cross-Origin-Resource-Policy": "same-site",
            "Cache-Control": "private, max-age=300" if v else "no-store",
        },
    )


UPLOAD_CHUNK = 1_048_576
"""Bytes read from one upload at a time, so the caps stop a large file
before it is held whole."""


@router.post("/projects/{project_id}/files")
async def import_files(
    project_id: str,
    into: str = Form("files"),
    x: float | None = Form(None, allow_inf_nan=False),
    y: float | None = Form(None, allow_inf_nan=False),
    uploads: list[UploadFile] = File(...),
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Files from this computer (SPEC §4 Import, R9). A file name may be a
    relative path, `folder/sub/name`, for a dropped folder. `x` and `y`
    together are a drop on the canvas: one Input node per file. The target
    folder is checked before a byte is read; the caps are counted while
    each upload is read."""
    if (x is None) != (y is None):
        raise PathError(
            "invalid_name", "A canvas drop sends both x and y; an import into a folder sends neither"
        )
    assert_import_target(normalize_relpath(into).as_posix())
    caps = ImportCaps()
    files: list[ImportedFile] = []
    for upload in uploads:
        name = upload.filename or "unnamed"
        caps.next_file(name)
        chunks: list[bytes] = []
        while chunk := await upload.read(UPLOAD_CHUNK):
            caps.add(name, len(chunk))
            chunks.append(chunk)
        files.append(ImportedFile(path=name, content=b"".join(chunks)))
    place = Position(x=x, y=y) if x is not None and y is not None else None
    cmd = ImportFiles(project=project_id, into=into, files=files, place=place)
    return await run(store, cmd, author, project_id)


class ImportFromProjectBody(BaseModel):
    source: str
    """The id of the other project."""
    paths: list[str]
    """Paths in `source`: files under files/, an agent's workspace/ or a
    run folder (not run.json)."""
    into: str
    """The target folder in this project."""


@router.post("/projects/{project_id}/import")
async def import_from_project(
    project_id: str,
    body: ImportFromProjectBody,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Files of another project, copied flat into one folder (SPEC §4
    Import, R9). The source does not change."""
    result = await store.import_from_project(project_id, body.source, body.paths, body.into, author)
    return respond(store, result, project_id)


class MoveBody(BaseModel):
    path: str
    to: str


@router.post("/projects/{project_id}/move")
async def move_file(
    project_id: str,
    body: MoveBody,
    store: ProjectStore = Depends(get_store),
    runs: RunManager = Depends(get_runs),
    author: Author = Depends(current_author),
) -> MutationResponse:
    """Rename or move one file (R12). Refused while a run of the agent whose
    folder holds either path is live: the run may use the file."""
    for path in (body.path, body.to):
        parts = normalize_relpath(path).parts
        if len(parts) >= 2 and parts[0] == "agents":
            assert_no_live_run(runs, project_id, parts[1])
    return await run(store, MoveFile(project=project_id, path=body.path, to=body.to), author, project_id)


class CopyBody(BaseModel):
    path: str = Field(max_length=MAX_RELPATH_BYTES)
    """The file to copy: under files/, agents/ or environment/."""
    stamp: str
    """The browser's local date and time, `YYYY-MM-DD-HHMM` (C26, Q1)."""

    @field_validator("stamp")
    @classmethod
    def _stamp(cls, value: str) -> str:
        return check_stamp(value)


class SavedCopy(MutationResponse):
    path: str
    """The copy: `files/<stem>-<stamp><suffix>`, or with `-2`, `-3` …"""


@router.post("/projects/{project_id}/copy")
async def save_copy(
    project_id: str,
    body: CopyBody,
    store: ProjectStore = Depends(get_store),
    author: Author = Depends(current_author),
) -> SavedCopy:
    """Save a copy (SPEC §4, Pass 8 D8): the file as it is on disk, copied
    into files/ with the stamp of the request in its name. The route reads
    no clock. One undoable entry of the user."""
    result = await store.apply(
        SaveCopy(project=project_id, path=body.path, stamp=body.stamp), author
    )
    return SavedCopy(**dict(respond(store, result, project_id)), path=result.changed_paths[0])
