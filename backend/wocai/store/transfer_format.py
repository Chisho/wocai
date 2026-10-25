"""The rules that export and import of a project share (Pass 5): the manifest,
the limits and the allow-list of the parts that go out. Pure functions and
constants; no disk access."""

from __future__ import annotations

import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from wocai.store.layout import ENV_DIR, WORKFLOW_DIR
from wocai.store.mirror import is_temp_path
from wocai.store.paths import (
    CANVAS_FILE,
    PathError,
    slugify,
    validate_project_id,
    validate_segment,
)
from wocai.worker.schema import REQUIREMENTS_CAP_BYTES

EXPORT_MANIFEST = "wocai-export.json"
EXPORT_FORMAT = "wocai-project"
EXPORT_VERSION = 2

PROJECT_IMPORT_MAX_FILES = 5_000
PROJECT_IMPORT_FILE_MAX_BYTES = 268_435_456
"""One file of a project import or export: 256 MiB. The Files panel's import
has its own, smaller limits (`commands.files`)."""
PROJECT_IMPORT_TOTAL_MAX_BYTES = 1_073_741_824
"""The files of a project import or export together: 1 GiB, uncompressed."""
ZIP_MAX_ENTRIES = 10_000
ZIP_MAX_DIRECTORY_BYTES = 8_388_608
ZIP_MARGIN_BYTES = 8_388_608
PATH_MAX_DEPTH = 32
PATH_MAX_BYTES = 1_024
MANIFEST_MAX_BYTES = 65_536
REQUIREMENTS_MAX_BYTES = REQUIREMENTS_CAP_BYTES
PARSED_FILE_MAX_BYTES = 8_388_608
"""canvas.json and agent.json are read whole to parse them."""
EXPORT_MAX_ENTRIES = 50_000
"""The files and folders an export examines in the parts that go out (S4)."""

_ROOT_FILES = (CANVAS_FILE,)
_ROOT_DIRS = ("files", "agents", ENV_DIR)
_AGENT_FILES = ("soul.md", "agent.json")
_AGENT_DIRS = (WORKFLOW_DIR, "workspace")
_ENV_FILES = ("requirements.in", "requirements.txt")


class ExportManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["wocai-project"]
    version: int
    project: str = Field(max_length=250)
    exported_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
    app: str = Field(pattern=r"^[0-9A-Za-z.+-]{1,64}$")


def segment_refusal(segment: str) -> str | None:
    """Why the export leaves out (and the import refuses) one name, or None
    when the name may go."""
    try:
        validate_segment(segment)
    except PathError as exc:
        return exc.message
    if segment.startswith("."):
        return "the name starts with a dot"
    if segment == "__pycache__":
        return "the name is a Python cache folder"
    if is_temp_path(segment):
        return "the name is a temporary or backup name"
    if chr(127) in segment:
        return "the name holds a control character"
    return None


def root_refusal(project_id: str) -> str | None:
    """Why a project id cannot be the root folder of an export, or None
    when it can. The root is not a path inside the project (ruling R9): the
    rules of `segment_refusal` for a temp name or `__pycache__` do not apply
    to it. The name must be a project id, and `slugify` must give the import
    an id from it. The reason is a fixed text: it never shows the name."""
    try:
        validate_project_id(project_id)
    except PathError:
        return "a project folder name that the app cannot use"
    try:
        slugify(project_id)
    except PathError:
        return "the name has no letter or digit that a project id can use"
    return None


def fold_key(relpath: str) -> str:
    """The key under which two paths are the same name on a system that
    ignores case or accents: NFC, then case folding."""
    return unicodedata.normalize("NFC", relpath).casefold()


def path_refusal(relpath: str) -> str | None:
    """Why a project-relative path is too deep or too long, or None."""
    depth = relpath.count("/") + 1
    if depth > PATH_MAX_DEPTH:
        return f"the path has {depth} levels; the limit is {PATH_MAX_DEPTH}"
    size = len(relpath.encode("utf-8", "surrogatepass"))
    if size > PATH_MAX_BYTES:
        return f"the path is {size:,} bytes in UTF-8; the limit is {PATH_MAX_BYTES:,} bytes"
    return None


def app_part(parts: tuple[str, ...], kind: Literal["file", "dir"]) -> bool:
    """True when a name belongs to the parts of a project that go out. Exact,
    case-sensitive. A folder that is a part is listed as a dir; below
    files/, workflow/ and workspace/ every name is a part."""
    if not parts:
        return False
    head = parts[0]
    if len(parts) == 1:
        if kind == "file":
            return head in _ROOT_FILES
        return head in _ROOT_DIRS
    if head == "files":
        return True
    if head == "agents":
        if len(parts) == 2:
            return kind == "dir"
        if len(parts) == 3:
            return parts[2] in (_AGENT_FILES if kind == "file" else _AGENT_DIRS)
        return parts[2] in _AGENT_DIRS
    if head == ENV_DIR:
        return len(parts) == 2 and kind == "file" and parts[1] in _ENV_FILES
    return False
