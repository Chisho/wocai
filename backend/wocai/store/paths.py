from __future__ import annotations

import errno
import re
import unicodedata
from pathlib import Path, PurePosixPath


class PathError(Exception):
    """Raised when a path or name fails validation. `code` maps to the API envelope."""

    def __init__(self, code: str, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail

    def with_detail(self, detail: str) -> "PathError":
        """Chainable, so a raise site reads as one expression."""
        self.detail = detail
        return self


_ILLEGAL_CHARS = set('<>:"|?*\\') | {chr(i) for i in range(32)}
_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
# One filesystem path component may not exceed this on NTFS or ext4. NTFS
# counts characters (UTF-16 units) and ext4 counts bytes, so a name keeps
# both limits (SPEC §4).
MAX_SEGMENT_LENGTH = 255
MAX_SEGMENT_BYTES = 255
MAX_RELPATH_BYTES = 4096
"""A project-relative path is at most 4096 bytes in UTF-8: Linux's PATH_MAX.
A longer path cannot be opened by name, and it is refused before it is
parsed, so a path of many thousand parts costs no time (security Low-3)."""
MAX_PROJECT_ID_LENGTH = 250
"""A project id leaves room for `<id>.json`, the user's layout file of the
project (`config/users/<user>/layouts/`), within one path segment."""

# The canvas file and the same-directory temp file write_canvas renames onto
# it. Both live here rather than in canvas.py because canvas.py imports this
# module, and because _STORE_OWNED below must be derived from them: a second
# literal spelling of the temp name is a name the two can drift apart on, and
# the drift is silent until a write lands on it.
CANVAS_FILE = "canvas.json"
CANVAS_TMP_FILE = f".{CANVAS_FILE}.tmp"

# The folder of an import in progress, inside the projects root. A project id
# never starts with a dot (validate_project_id), so this name is never a project.
STAGING_DIR = ".wocai-staging"

# Top-level names the store owns; nothing else may write them. Compared
# case-folded: projects/ is a Windows bind mount, where "Canvas.json" and
# "canvas.json" are the same file, so a case-sensitive check is a bypass.
#
# The temp file is owned as strictly as canvas.json itself. Anything else that
# can occupy that name breaks write_canvas permanently — a directory there
# cannot be written to and cannot be replaced, so every later mutation on the
# project fails while reads keep succeeding, leaving a project that looks
# healthy and is silently unwritable.
#
# The Assistant's transcript folder (Phase 3, CR-003 delta 1) is owned for the
# same reason history/ is: the app writes it through two dedicated commands,
# and a WriteFile or CreateScript landing there would put arbitrary content
# into a record the app reads back as its own.
_STORE_OWNED = {CANVAS_FILE, CANVAS_TMP_FILE, "history", "assistant"}

ASSISTANT_MEMORY = "assistant/memory.md"
"""The one file in the store-owned assistant/ folder a human, the inspector
and the Assistant's own tools may write (TASK-048, CR-005 delta 15). The
transcript beside it stays store-owned."""


def validate_segment(segment: str) -> None:
    """Reject a path segment that is unsafe or not portable to Windows.

    projects/ is a Windows bind mount, so a name that cannot exist on the host
    makes the project non-portable — defeating the file-first contract (SPEC §3).

    A segment contains no separator by definition. Checking that here rather
    than at each call site closes the whole class: callers that validate a
    single user-supplied name (an uploaded filename, an agent name, an output
    filename) would otherwise let "a/b" through and fail later with an untyped
    filesystem error instead of a PathError.
    """
    if segment in ("", ".", ".."):
        raise PathError("invalid_name", f"Illegal path segment: {segment!r}")
    if "/" in segment:
        raise PathError("invalid_name", f"{segment!r} is a path, not a single name")
    if len(segment) > MAX_SEGMENT_LENGTH:
        raise PathError(
            "invalid_name",
            f"Name is {len(segment)} characters; the limit is {MAX_SEGMENT_LENGTH}",
        )
    try:
        size = len(segment.encode("utf-8"))
    except UnicodeEncodeError:
        # A Linux name that is not UTF-8 holds lone surrogates (Python's
        # surrogateescape), and so can a JSON string ("\ud800"). Such a
        # name cannot exist on Windows and cannot go into a JSON answer.
        raise PathError(
            "invalid_name", f"{segment!r} is not UTF-8 text; a name must be UTF-8"
        ) from None
    if size > MAX_SEGMENT_BYTES:
        raise PathError(
            "invalid_name",
            f"{segment!r} is {size} bytes in UTF-8; the limit is {MAX_SEGMENT_BYTES} bytes",
        )
    if any(ch in _ILLEGAL_CHARS for ch in segment):
        raise PathError("invalid_name", f"{segment!r} contains a character illegal on Windows")
    if segment != segment.rstrip(" ."):
        raise PathError("invalid_name", f"{segment!r} ends with a dot or a space")
    if segment.split(".")[0].upper() in _RESERVED_NAMES:
        raise PathError("invalid_name", f"{segment!r} is a reserved Windows device name")


def _relpath_bytes(relpath: str) -> int:
    return len(relpath.encode("utf-8", "surrogatepass"))


def is_too_long(relpath: str) -> bool:
    """True for a path over `MAX_RELPATH_BYTES`: no file can be there."""
    return _relpath_bytes(relpath) > MAX_RELPATH_BYTES


def normalize_relpath(relpath: str) -> PurePosixPath:
    if is_too_long(relpath):
        raise PathError(
            "invalid_name",
            f"{printable_cut(relpath, 80)} is {_relpath_bytes(relpath)} bytes in UTF-8; "
            f"the limit for a path is {MAX_RELPATH_BYTES} bytes",
        )
    if relpath.startswith("/"):
        raise PathError("path_outside_project", "Absolute paths are not allowed")
    candidate = PurePosixPath(relpath)
    if candidate.is_absolute():
        raise PathError("path_outside_project", "Absolute paths are not allowed")
    for segment in candidate.parts:
        validate_segment(segment)
    return candidate


def is_usable_relpath(relpath: str) -> bool:
    """True when `relpath` passes `normalize_relpath`. A scan of the disk
    leaves out a path that does not: a name the app cannot use (illegal on
    Windows, over the name limit, not UTF-8) is not listed, not indexed and
    not "Not on canvas", the same as the watcher records no history for it
    (`commands/disk.py`). The folder around it still lists."""
    try:
        normalize_relpath(relpath)
    except PathError:
        return False
    return True


def printable(relpath: str) -> str:
    """`relpath` as a message can show it: a byte that is not UTF-8 (held
    as a lone surrogate) is written as `\\xe9`, a lone surrogate from JSON
    as `\\ud800`, and a control character (0-31 and 127) as `\\x0a`."""
    try:
        text = relpath.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")
    except UnicodeEncodeError:
        text = relpath.encode("utf-8", "backslashreplace").decode("utf-8")
    return "".join(
        f"\\x{ord(char):02x}" if ord(char) < 32 or ord(char) == 127 else char for char in text
    )


def printable_cut(relpath: str, limit: int = 200) -> str:
    """`printable(relpath)` for a message about a name that may be very long:
    cut to `limit` characters, with "…" at the end of a cut name."""
    text = printable(relpath)
    return text if len(text) <= limit else text[:limit] + "…"


def refuse_unusable(relpaths: list[str]) -> None:
    """Refuse a command on a folder that holds a name the app cannot use
    (SPEC §12), before the command changes anything. The refusal names the
    first such file."""
    for relpath in relpaths:
        if not is_usable_relpath(relpath):
            raise PathError(
                "invalid_name",
                f"{printable(relpath)}: the app cannot use this name (not UTF-8, or a "
                "name that Windows does not allow). Rename or remove it in VS Code, "
                "then try again.",
            )


def relpath_for_model(value: str) -> str:
    """`normalize_relpath` for a pydantic field validator: a model that
    holds a path a human can edit (`canvas.json`, the history log) must
    reject an out-of-project one as malformed data, and pydantic reports
    that only through ValueError."""
    try:
        return normalize_relpath(value).as_posix()
    except PathError as exc:
        raise ValueError(exc.message) from exc


def resolve_in_project(project_root: Path, relpath: str) -> Path:
    """Resolve `relpath` inside `project_root`, or raise. Fails closed.

    resolve() follows symlinks, so the containment check below also rejects a
    symlink inside the project that points outside it. A link loop is a
    link refusal too: Python 3.12 raises RuntimeError for it, a later
    Python OSError ELOOP.
    """
    relative = normalize_relpath(relpath)
    root = project_root.resolve()
    try:
        resolved = (root / relative).resolve()
    except (RuntimeError, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno != errno.ELOOP:
            raise
        raise PathError(
            "path_outside_project",
            f"{relpath!r} goes through a symbolic link loop; the project store does not follow links",
        ) from None
    if resolved != root and root not in resolved.parents:
        raise PathError("path_outside_project", f"{relpath!r} resolves outside the project")
    return resolved


def assert_writable(project_root: Path, relpath: str) -> None:
    """Refuse writes to store-owned paths (canvas.json, history/, assistant/).

    Two gates, because a name is not a file.

    The casefold check catches the ordinary case and is the only gate that can
    work for a path that does not exist yet. It has to be case-insensitive:
    projects/ is a Windows bind mount, and the container really does see
    "CANVAS.JSON" and "canvas.json" as one file (verified through the mount).

    The resolved-path check then delegates aliasing to the operating system.
    Any alias the filesystem honours — a case variant, an NTFS 8.3 short name
    like CANVAS~1.JSO, anything a future filesystem invents — collapses onto
    the same real path once resolved, and is refused. Matching the supplied
    string alone is not enough: "two names, one file" is an open-ended family,
    and a security gate cannot enumerate it.

    One exemption, TASK-048's memory file (CR-005 delta 15): the exact path
    `assistant/memory.md`, by resolved path, never a prefix, never a symlink
    placed at that name.
    """
    relative = normalize_relpath(relpath)
    resolved = resolve_in_project(project_root, relpath)
    root = project_root.resolve()
    if _is_memory_file(root, relative, resolved):
        return
    if relative.parts and relative.parts[0].casefold() in _STORE_OWNED:
        raise PathError(
            "store_owned",
            f"{relative.parts[0]} is managed by the project store and cannot be written directly",
        )
    for owned in _STORE_OWNED:
        target = (root / owned).resolve()
        if resolved == target or target in resolved.parents:
            raise PathError(
                "store_owned",
                f"{relpath!r} resolves to {owned}, which the project store manages",
            )


def assert_import_target(relpath: str) -> None:
    """Refuse a folder that is not an import target (R9): files/ and its
    folders, and an agent's workspace/ and workflow/ and their folders.
    Every other folder — the project root, agents/<a>/ itself, runs/,
    environment/, the store-owned folders — refuses an import. Exact names:
    a case variant is refused, fail closed."""
    parts = normalize_relpath(relpath).parts
    allowed = (len(parts) >= 1 and parts[0] == "files") or (
        len(parts) >= 3 and parts[0] == "agents" and parts[2] in ("workspace", "workflow")
    )
    if not allowed:
        raise PathError(
            "import_target",
            f"{relpath!r} is not a folder files can be imported into. Import into files/, "
            "an agent's workspace/ or its workflow/.",
        )


def assert_import_source(relpath: str) -> None:
    """Refuse a file of another project that may not be imported (R9). A
    source is a file under files/, under an agent's workspace/, or in one
    of its run folders — never a run's run.json (the run's state, not a
    deliverable), never a store-owned path. A check by name: the read goes
    through `confined`, which follows no link."""
    parts = normalize_relpath(relpath).parts
    allowed = (
        (len(parts) >= 2 and parts[0] == "files")
        or (len(parts) >= 4 and parts[0] == "agents" and parts[2] == "workspace")
        or (
            len(parts) >= 5
            and parts[0] == "agents"
            and parts[2] == "runs"
            and parts[-1].casefold() != "run.json"
        )
    )
    if not allowed:
        raise PathError(
            "import_source",
            f"{relpath!r} cannot be imported. Import files under files/, an agent's "
            "workspace/ or a run folder (not run.json).",
        )


SCOPE_ROOTS = ("files", "agents", "environment")
"""The top folders of the Files panel's two scopes (SPEC §4, R13): Inputs
is files/; Workflow is agents/ and environment/. Nothing else is listed or
indexed, and Save a copy copies nothing else."""


def copy_source_refused(relpath: str) -> PathError:
    """The refusal of a Save a copy source (`copy_source`, 400)."""
    return PathError(
        "copy_source",
        f"{printable_cut(relpath)} cannot be copied. "
        "Save a copy of a file under files/, agents/ or environment/.",
    )


def assert_copy_source(relpath: str) -> None:
    """Refuse a file that Save a copy may not copy (Pass 8, C25): its first
    folder must be exactly `files`, `agents` or `environment`, with at
    least one name below it. That takes each file of an agent, the records
    of its runs too. A store-owned path is refused again, fail closed. A
    path that the app cannot use (`..`, a name that Windows does not allow)
    is refused with the same code. A check by name: the read goes through
    `confined`, which follows no link."""
    try:
        parts = normalize_relpath(relpath).parts
    except PathError:
        raise copy_source_refused(relpath) from None
    if len(parts) < 2 or parts[0] not in SCOPE_ROOTS or is_store_owned(relpath):
        raise copy_source_refused(relpath)


def is_store_owned(relpath: str) -> bool:
    """True for a path the store owns: canvas.json and its temp file,
    history/**, assistant/** except the memory file. A check by name,
    case-folded as `assert_writable`'s first gate is: the Files panel's
    listing, index and range read hide and refuse these (Phase 9). The read
    itself then goes through `confined`, which follows no link."""
    relative = normalize_relpath(relpath)
    if not relative.parts or relative.as_posix().casefold() == ASSISTANT_MEMORY:
        return False
    return relative.parts[0].casefold() in _STORE_OWNED


def _is_memory_file(root: Path, relative: PurePosixPath, resolved: Path) -> bool:
    """The lexical name must be the memory file, and the resolved path must
    be exactly `<resolved root>/assistant/memory.md` — a plain join, never a
    second `resolve()`: `root` is already resolved, so the two are equal only
    when no symlink lies anywhere on the path. A link at the leaf (pointing
    at the transcript) or at the folder (`assistant -> history`) resolves
    elsewhere and is refused; a link pointing outside the project was
    already refused by `resolve_in_project`."""
    return (
        relative.as_posix().casefold() == ASSISTANT_MEMORY
        and resolved == root / ASSISTANT_MEMORY
    )


def slugify(name: str) -> str:
    """Fold a display name down to a safe folder name: [a-z0-9-], at most
    MAX_PROJECT_ID_LENGTH characters — a longer name is cut, with no "-"
    at the end."""
    slug = _fold(name)[:MAX_PROJECT_ID_LENGTH].rstrip("-")
    if not slug:
        raise PathError("invalid_name", f"{name!r} contains no usable characters")
    validate_segment(slug)
    return slug


def slug_was_cut(name: str) -> bool:
    """True when `slugify(name)` cut the name: for a message that must say
    why two different names are one project id."""
    return len(_fold(name)) > MAX_PROJECT_ID_LENGTH


def _fold(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")


def validate_project_id(project_id: str) -> str:
    """A project id is exactly one safe path segment — never a path — of at
    most MAX_PROJECT_ID_LENGTH characters. It never starts with a dot: the
    app keeps those names (STAGING_DIR) for itself."""
    if "/" in project_id:
        raise PathError("invalid_name", f"{project_id!r} is not a single path segment")
    if project_id.startswith("."):
        raise PathError(
            "invalid_name",
            f"{project_id!r} starts with a dot; the app keeps such names for itself",
        )
    validate_segment(project_id)
    if len(project_id) > MAX_PROJECT_ID_LENGTH:
        raise PathError(
            "invalid_name",
            f"A project id is {len(project_id)} characters; the limit is {MAX_PROJECT_ID_LENGTH}",
        )
    return project_id
