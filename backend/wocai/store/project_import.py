"""Import of a project (Pass 5): the plan and the writer. An attacker can
write the zip.

`plan_import` reads the zip directory that `ZipFile()` parsed (after
`read_zip_directory` checked its size, M1) and the few files it must parse:
the manifest, `canvas.json`, each `agent.json` and the requirements files,
each read with a byte cap. It writes nothing. It refuses every entry that an
export cannot hold, with the same rules the export uses
(`transfer_format`), so that every export imports (SPEC §4):

- the names (M4): `orig_filename`, no NUL, UTF-8 only with the zip's flag,
  no absolute path, backslash or drive letter, one root folder that the
  manifest names, each segment and the whole path as the export checks
  them, no two names equal after NFC and case folding, no path that is a
  file and a folder, no folder entry with data, the exact allow-list for
  each entry and each folder above it;
- the types (L3): a regular file or a folder only, a mode that agrees
  with the name, not encrypted, stored or deflate only;
- the manifest (L4): read with a cap, the format, the version, no unknown
  field, the one root folder;
- the limits of the directory: files, one file, all files (ruling R3: only
  the files under the root folder count);
- the content (L6): `canvas.json` and `agent.json` with no field that the
  model does not know, valid, every pin null; requirements files with a
  cap and UTF-8.

Every name in a message goes through `printable_cut`. One error names the
first problem.

`stage_import` writes the plan into a staging folder (H2) that only the
import knows: through `confined` only, each file new (O_EXCL, O_NOFOLLOW),
files 0644 and folders 0755 from `fchmod` (L3), each entry streamed in
blocks, counted and read to its end (CRC). It writes `canvas.json` and each
`agent.json` again from the parsed model, and never trusts the pins header
of `requirements.txt` (H1). It fills the mirror, so the watcher records no
entry for the import (I1)."""

from __future__ import annotations

import json
import re
import stat
import threading
import types
import unicodedata
import zipfile
import zlib
from pathlib import Path
from typing import Literal, NamedTuple, TypeVar, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError

from wocai.store import confined, transfer_format
from wocai.store.canvas import Canvas, canvas_text
from wocai.store.commands import files as file_commands
from wocai.store.commands.agents import AgentSettings, settings_text
from wocai.store.commands.base import shapes_the_canvas
from wocai.store.history import HISTORY_DIR, BlobStore
from wocai.store.layout import ENV_DIR, ENV_IN, ENV_TXT
from wocai.store.mirror import Mirror, on_surface
from wocai.store.paths import (
    CANVAS_FILE,
    PathError,
    printable_cut,
    slugify,
    validate_project_id,
    validate_segment,
)
from wocai.store.transfer_format import ExportManifest
from wocai.worker.schema import PINS_HEADER

Kind = Literal["file", "dir"]
Model = TypeVar("Model", bound=BaseModel)

_NOT_AN_EXPORT = "This file is not a Wocai export."
_UTF8_NAME = 0x800
_ENCRYPTED = 0x1 | 0x40 | 0x2000
"""Encrypted, strong encryption, and a masked local header (an encrypted
central directory)."""
_PATCHED = 0x20
_METHODS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_DRIVE = re.compile(r"^[A-Za-z]:")
ZIP_READ_ERRORS: tuple[type[Exception], ...] = (
    zipfile.BadZipFile,
    zlib.error,
    EOFError,
    NotImplementedError,
    RuntimeError,
    UnicodeDecodeError,
)
"""What `ZipFile.open` and a read of an entry raise for a damaged or hostile
zip: a bad local header or CRC, a bad deflate stream, a cut file, a feature
or a password the reader does not have, and a LOCAL name marked UTF-8 that
is not UTF-8 (the central directory can say otherwise). The plan and the
writer of the import catch these and refuse the import (`import_refused`)."""

_BAD_SEGMENT = (
    'a name in the path is empty, "." or "..", longer than 255 characters or bytes, '
    "or a name or a character that Windows does not allow"
)


class ImportEntry(NamedTuple):
    info: zipfile.ZipInfo
    relpath: str
    """Project-relative, with no "/" at the end."""
    kind: Kind


class ImportPlan(NamedTuple):
    manifest: ExportManifest
    entries: list[ImportEntry]
    """In the order of the zip, without the manifest and the root folder
    entry. A folder that only the names imply has no entry."""
    agents: dict[str, str | None]
    """Each agent with an `agent.json`: its slug and its model label."""
    checked: dict[str, bytes]
    """The bytes of `canvas.json`, each `agent.json` and the requirements
    files, already read and checked, by relpath."""


# -- forbid_unknown ------------------------------------------------------------


def forbid_unknown(model: type[BaseModel], data: object, where: str = "") -> str | None:
    """The dotted place of the first key in `data` that `model`, or a model
    in one of its fields, does not declare; None when there is none. It
    stands in for `extra="forbid"` on the import only: the app itself reads
    `canvas.json` and `agent.json` with the default (an unknown key is
    ignored). It walks a nested model, `X | None`, `list[X]` and
    `dict[str, X]`. A value of the wrong shape is not its question
    (validation refuses it). A field shape that holds a model in another
    form raises TypeError, so a change of the models cannot slip past it."""
    if not isinstance(data, dict):
        return None
    known = {}
    for name, field in model.model_fields.items():
        known[name] = field
        if isinstance(field.alias, str):
            known[field.alias] = field
    for key, value in data.items():
        place = f"{where}.{key}" if where else str(key)
        field = known.get(key)
        if field is None:
            return place
        found = _walk(field.annotation, value, place)
        if found is not None:
            return found
    return None


def _is_model(annotation: object) -> bool:
    return (
        get_origin(annotation) is None
        and isinstance(annotation, type)
        and issubclass(annotation, BaseModel)
    )


def _holds_model(annotation: object) -> bool:
    return _is_model(annotation) or any(_holds_model(arg) for arg in get_args(annotation))


def _walk(annotation: object, value: object, place: str) -> str | None:
    if _is_model(annotation):
        return forbid_unknown(annotation, value, place)  # type: ignore[arg-type]
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in (Union, types.UnionType):
        members = [arg for arg in args if arg is not type(None)]
        if len(members) == 1:
            return _walk(members[0], value, place)
    elif origin is list and len(args) == 1:
        if isinstance(value, list):
            for index, item in enumerate(value):
                found = _walk(args[0], item, f"{place}.{index}")
                if found is not None:
                    return found
        return None
    elif origin is dict and len(args) == 2:
        if isinstance(value, dict):
            for key, item in value.items():
                found = _walk(args[1], item, f"{place}.{key}")
                if found is not None:
                    return found
        return None
    if _holds_model(annotation):
        raise TypeError(f"forbid_unknown cannot walk the field shape {annotation!r}")
    return None


# -- messages ------------------------------------------------------------------


def _refused(message: str, detail: str | None = None) -> PathError:
    return PathError("import_refused", message, detail)


def _entry_refused(name: str, reason: str) -> PathError:
    return _refused(f"The export holds {printable_cut(name)}: {reason}. Nothing was imported.")


def _detail(exc: ValidationError) -> str:
    """The first error's place and message. A message of the app's own
    validators can show a part of the value, so it is cut and printable."""
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    return printable_cut(f"{location}: {first['msg']}" if location else first["msg"])


# -- reading -------------------------------------------------------------------


def _read_capped(zf: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int, relpath: str) -> bytes | None:
    """The bytes of one entry, or None when it holds more than `cap` bytes.
    The count is of the bytes read, never of `file_size`. An entry that is
    not over the cap is read to its end, so its CRC is checked."""
    try:
        with zf.open(info) as handle:
            data = handle.read(cap + 1)
    except ZIP_READ_ERRORS as exc:
        raise _refused(
            f"{printable_cut(relpath)} cannot be read: the zip is damaged. Nothing was imported."
        ) from exc
    return None if len(data) > cap else data


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError("a key is in one object twice")
        found[key] = value
    return found


def _parse_json(data: bytes) -> object:
    """JSON in UTF-8 with no key twice in one object (two parsers could take
    different ones). Raises ValueError."""
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except RecursionError as exc:
        raise ValueError("the JSON is nested too deeply") from exc


# -- the manifest (L4) ---------------------------------------------------------


def _manifest(zf: zipfile.ZipFile, infos: list[zipfile.ZipInfo]) -> ExportManifest:
    found = [info for info in infos if info.orig_filename == transfer_format.EXPORT_MANIFEST]
    if not found:
        raise _refused(_NOT_AN_EXPORT)
    if len(found) > 1:
        raise _entry_refused(transfer_format.EXPORT_MANIFEST, "the zip holds it twice")
    info = found[0]
    _entry_kind(info, _entry_name(info))
    cap = transfer_format.MANIFEST_MAX_BYTES
    data = _read_capped(zf, info, cap, transfer_format.EXPORT_MANIFEST)
    if data is None:
        raise _refused(f"This file is not a Wocai export: its manifest is larger than {cap:,} bytes.")
    try:
        content = _parse_json(data)
    except ValueError as exc:
        raise _refused("This file is not a Wocai export: its manifest is not JSON in UTF-8.") from exc
    if not isinstance(content, dict) or content.get("format") != transfer_format.EXPORT_FORMAT:
        raise _refused(_NOT_AN_EXPORT)
    version = content.get("version")
    # True == 1 and 1.0 == 1 in Python, and pydantic takes them as 1.
    if type(version) is not int or version != transfer_format.EXPORT_VERSION:
        raise _refused(
            f"This export has format version {printable_cut(json.dumps(version))}. "
            f"This Wocai reads version {transfer_format.EXPORT_VERSION} only."
        )
    try:
        return ExportManifest.model_validate(content)
    except ValidationError as exc:
        raise _refused(
            "The manifest of this export is not valid. Nothing was imported.", detail=_detail(exc)
        ) from exc


def _root(folder: str, manifest: ExportManifest) -> str:
    if folder != manifest.project:
        raise _refused(
            f"The manifest names the project {printable_cut(manifest.project)}, but the zip "
            f"holds the folder {printable_cut(folder)}. They must be the same. Nothing was imported."
        )
    try:
        validate_project_id(folder)
    except PathError:
        reason: str | None = "a project folder name that the app cannot use"
    else:
        reason = _segment_reason(folder)
    if reason is not None:
        raise _entry_refused(folder + "/", reason)
    return folder


# -- each entry (M4, L3) -------------------------------------------------------


def _entry_name(info: zipfile.ZipInfo) -> str:
    name = info.orig_filename
    if "\x00" in name:
        raise _entry_refused(name, "the name holds a NUL character")
    if name != info.filename:
        raise _entry_refused(name, "the name changes when the zip is read")
    if not info.flag_bits & _UTF8_NAME and not name.isascii():
        raise _entry_refused(name, "the name is not ASCII, and the zip does not mark it as UTF-8")
    if name.startswith("/"):
        raise _entry_refused(name, "the name is an absolute path")
    if "\\" in name:
        raise _entry_refused(name, "the name holds a backslash")
    if _DRIVE.match(name):
        raise _entry_refused(name, "the name starts with a drive letter")
    return name


def _entry_kind(info: zipfile.ZipInfo, name: str) -> Kind:
    kind: Kind = "dir" if name.endswith("/") else "file"
    mode = info.external_attr >> 16
    if mode != 0:
        if stat.S_ISDIR(mode):
            typed: Kind = "dir"
        elif stat.S_ISREG(mode):
            typed = "file"
        else:
            raise _entry_refused(
                name,
                "the entry is not a regular file or a folder (a link, a device or another special entry)",
            )
        if typed != kind:
            raise _entry_refused(
                name,
                "the entry has the mode of a folder, but its name does not end with \"/\""
                if typed == "dir"
                else "the entry has the mode of a file, but its name ends with \"/\"",
            )
    if info.flag_bits & _ENCRYPTED:
        raise _entry_refused(name, "the entry is encrypted")
    if info.flag_bits & _PATCHED:
        raise _entry_refused(name, "the entry is patched data, a zip feature that the app does not read")
    if info.compress_type not in _METHODS:
        raise _entry_refused(name, "the entry uses a compression method other than stored or deflate")
    if kind == "dir" and (info.file_size or info.compress_size):
        raise _entry_refused(name, "the folder entry holds data")
    return kind


def _segment_reason(segment: str) -> str | None:
    """`segment_refusal`, with a fixed text in place of `validate_segment`'s
    message (that one shows the name whole, not printable and not cut)."""
    reason = transfer_format.segment_refusal(segment)
    if reason is None:
        return None
    try:
        validate_segment(segment)
    except PathError:
        return _BAD_SEGMENT
    return reason


class _Names:
    """The names seen so far, NFC and case-folded: an entry or a folder
    that the names imply."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.seen: dict[str, tuple[str, Kind, bool]] = {}

    def shown(self, relpath: str) -> str:
        return printable_cut(f"{self.root}/{relpath}")

    def add(self, relpath: str, kind: Kind, explicit: bool) -> None:
        key = unicodedata.normalize("NFC", relpath).casefold()
        earlier = self.seen.get(key)
        if earlier is None:
            self.seen[key] = (relpath, kind, explicit)
            return
        path, was, was_explicit = earlier
        if path != relpath:
            raise _refused(
                f"The export holds {self.shown(path)} and {self.shown(relpath)}, the same name on a "
                "system that ignores case or accents. Nothing was imported."
            )
        if was != kind:
            raise _refused(
                f"The export holds {self.shown(relpath)} as a file and as a folder. Nothing was imported."
            )
        if explicit and was_explicit:
            raise _refused(f"The export holds {self.shown(relpath)} twice. Nothing was imported.")
        if explicit:
            self.seen[key] = (relpath, kind, True)


class _Limits:
    """The limits of the directory, read from their modules when checked.
    Only the files under the root folder count (ruling R3)."""

    def __init__(self) -> None:
        self.files = 0
        self.total = 0

    def add(self, name: str, size: int) -> None:
        self.files += 1
        most = transfer_format.PROJECT_IMPORT_MAX_FILES
        if self.files > most:
            raise PathError(
                "import_too_many",
                f"The export holds more than {most:,} files; an import accepts at most {most:,}.",
            )
        one = file_commands.IMPORT_FILE_MAX_BYTES
        if size > one:
            raise PathError(
                "import_too_large",
                f"{printable_cut(name)} is {size:,} bytes; an import accepts at most {one:,} bytes a file.",
            )
        self.total += size
        whole = file_commands.IMPORT_TOTAL_MAX_BYTES
        if self.total > whole:
            raise PathError(
                "import_too_large",
                f"The files of the export are more than {whole:,} bytes; an import accepts at most "
                f"{whole:,} bytes in all.",
            )


def _entries(infos: list[zipfile.ZipInfo], manifest: ExportManifest) -> list[ImportEntry]:
    names: _Names | None = None
    limits = _Limits()
    entries: list[ImportEntry] = []
    for info in infos:
        if info.orig_filename == transfer_format.EXPORT_MANIFEST:
            continue
        name = _entry_name(info)
        kind = _entry_kind(info, name)
        folder, sep, rest = name.partition("/")
        if not sep:
            raise _entry_refused(
                name, f"an export holds only {transfer_format.EXPORT_MANIFEST} beside the project folder"
            )
        if names is None:
            names = _Names(_root(folder, manifest))
        elif folder != names.root:
            raise _refused(
                f"The export holds two project folders, {printable_cut(names.root)} and "
                f"{printable_cut(folder)}. An export holds one. Nothing was imported."
            )
        if rest == "":
            names.add("", "dir", explicit=True)  # the root folder entry
            continue
        relpath = rest[:-1] if kind == "dir" else rest
        parts = tuple(relpath.split("/"))
        for segment in parts:
            reason = _segment_reason(segment)
            if reason is not None:
                raise _entry_refused(name, reason)
        reason = transfer_format.path_refusal(relpath)
        if reason is not None:
            raise _entry_refused(name, reason)
        for depth in range(1, len(parts)):
            if not transfer_format.app_part(parts[:depth], "dir"):
                parent = "/".join(parts[:depth])
                raise _entry_refused(name, f"an export cannot hold the folder {names.shown(parent)}")
        if not transfer_format.app_part(parts, kind):
            raise _entry_refused(name, "an export cannot hold this entry")
        names.add(relpath, kind, explicit=True)
        for depth in range(1, len(parts)):
            names.add("/".join(parts[:depth]), "dir", explicit=False)
        if kind == "file":
            limits.add(name, info.file_size)
        entries.append(ImportEntry(info, relpath, kind))
    return entries


# -- the content (L6) ----------------------------------------------------------


def _checked_json(
    zf: zipfile.ZipFile, entry: ImportEntry, model: type[Model], what: str
) -> tuple[bytes, Model]:
    relpath = entry.relpath
    cap = transfer_format.PARSED_FILE_MAX_BYTES
    data = _read_capped(zf, entry.info, cap, relpath)
    if data is None:
        raise _refused(
            f"{printable_cut(relpath)} is larger than {cap:,} bytes, the most an import reads to "
            "check it. Nothing was imported."
        )
    try:
        content = _parse_json(data)
    except ValueError as exc:
        raise _refused(
            f"{printable_cut(relpath)} is not JSON in UTF-8, or it holds a key twice. Nothing was imported."
        ) from exc
    place = forbid_unknown(model, content)
    if place is not None:
        raise _refused(
            f"{printable_cut(relpath)} holds the field {printable_cut(place)}, which this Wocai does "
            "not know. An export holds no unknown field. Nothing was imported."
        )
    try:
        # The parser the app reads the file with later.
        parsed = model.model_validate_json(data)
    except ValidationError as exc:
        raise _refused(
            f"{printable_cut(relpath)} is not valid {what}. Nothing was imported.", detail=_detail(exc)
        ) from exc
    return data, parsed


def _requirements(zf: zipfile.ZipFile, entry: ImportEntry) -> bytes:
    cap = transfer_format.REQUIREMENTS_MAX_BYTES
    data = _read_capped(zf, entry.info, cap, entry.relpath)
    if data is None:
        raise _refused(
            f"{printable_cut(entry.relpath)} is larger than {cap:,} bytes, the limit for a "
            "requirements file. Nothing was imported."
        )
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _refused(f"{printable_cut(entry.relpath)} is not UTF-8 text. Nothing was imported.") from exc
    return data


def plan_import(zf: zipfile.ZipFile) -> ImportPlan:
    """The entries of the export in `zf` and its checked files. Raises
    PathError (`import_refused`, `import_too_large` or `import_too_many`)
    with one message for the first problem. Reads only from `zf`."""
    infos = zf.infolist()
    manifest = _manifest(zf, infos)
    entries = _entries(infos, manifest)
    files = {entry.relpath: entry for entry in entries if entry.kind == "file"}
    canvas = files.get(CANVAS_FILE)
    if canvas is None:
        raise _refused(f"The export holds no {CANVAS_FILE}; every project has one. Nothing was imported.")
    checked: dict[str, bytes] = {}
    checked[CANVAS_FILE], _ = _checked_json(zf, canvas, Canvas, "canvas data")
    agents: dict[str, str | None] = {}
    for entry in entries:
        if entry.kind != "file" or not shapes_the_canvas(entry.relpath):
            continue
        data, parsed = _checked_json(zf, entry, AgentSettings, "settings")
        for output in parsed.outputs:
            if output.pin is not None:
                raise _refused(
                    f"{printable_cut(entry.relpath)} holds a pinned Output, "
                    f"{printable_cut(output.name)}; an export writes every pin as null. "
                    "Nothing was imported."
                )
        checked[entry.relpath] = data
        agents[entry.relpath.split("/")[1]] = parsed.model
    for relpath in (ENV_IN, ENV_TXT):
        if relpath in files:
            checked[relpath] = _requirements(zf, files[relpath])
    return ImportPlan(manifest=manifest, entries=entries, agents=agents, checked=checked)


# -- the writer (H1, H2, L3, I1) -----------------------------------------------

_BLOCK = 64 * 1024
_PINS_PREFIX = PINS_HEADER.encode("utf-8")


class ImportCancelled(Exception):
    """The coroutine of the import was cancelled. The thread that writes the
    staging folder stops at its next block with this error."""


class ImportedAgent(BaseModel):
    agent: str
    model: str | None
    """The model label in the agent's `agent.json`, as the sender wrote it."""


class ImportResult(BaseModel):
    project_id: str
    agents: list[ImportedAgent]
    """Sorted by agent."""


def project_slug(manifest: ExportManifest) -> str:
    """The id that the manifest's project name gives (`slugify`), or an
    import_refused that names it through `printable_cut`."""
    try:
        return slugify(manifest.project)
    except PathError as exc:
        raise _refused(
            f"The project name {printable_cut(manifest.project)} has no letter or digit that "
            "a project id can use. Nothing was imported."
        ) from exc


def drop_pins_header(data: bytes) -> bytes:
    """requirements.txt without the lines at its start that start as the
    pins header (H1). The sender can compute the hash of the header, so an
    import never keeps one: the pins then read as not current (stale), and
    the user presses Sync after reading the files. The lines go in a loop:
    with one removal only, a second header line would become the first
    line and make the sender's pins current. Any such line goes, also one
    that the worker would not take as a header (CRLF, a bad hash)."""
    while data.startswith(_PINS_PREFIX):
        end = data.find(b"\n")
        if end < 0:
            return b""
        data = data[end + 1 :]
    return data


def _check(cancelled: threading.Event) -> None:
    if cancelled.is_set():
        raise ImportCancelled()


def _checked_bytes(relpath: str, data: bytes) -> bytes:
    """A file that the plan read and checked, as the import writes it:
    canvas.json and agent.json from the parsed model (ruling R5), the
    requirements files as they are, less the pins header (H1)."""
    if relpath == CANVAS_FILE:
        return canvas_text(Canvas.model_validate_json(data)).encode("utf-8")
    if shapes_the_canvas(relpath):
        return settings_text(AgentSettings.model_validate_json(data)).encode("utf-8")
    if relpath == ENV_TXT:
        return drop_pins_header(data)
    return data


def _stream(
    staging: Path,
    zf: zipfile.ZipFile,
    entry: ImportEntry,
    caps: file_commands.ImportCaps,
    cancelled: threading.Event,
) -> None:
    """One entry, in blocks, into a new file. The bytes are counted while
    they are written (the caps), read to the end (the CRC), and must be as
    many as the zip directory says."""
    relpath = entry.relpath
    count = 0
    try:
        with zf.open(entry.info) as source, confined.create_file(staging, relpath) as out:
            while True:
                _check(cancelled)
                block = source.read(_BLOCK)
                if not block:
                    break
                count += len(block)
                caps.add(relpath, len(block))
                out.write(block)
    except ZIP_READ_ERRORS as exc:
        raise _refused(
            f"{printable_cut(relpath)} cannot be read: the zip is damaged. Nothing was imported."
        ) from exc
    if count != entry.info.file_size:
        raise _refused(
            f"{printable_cut(relpath)} holds {count:,} bytes, but the zip directory says "
            f"{entry.info.file_size:,}: the zip is damaged. Nothing was imported."
        )


def _folders(plan: ImportPlan) -> list[str]:
    """Every folder of the plan: the folder entries and the folders that the
    names imply, parents before their children."""
    found: set[str] = set()
    for entry in plan.entries:
        parts = entry.relpath.split("/")
        depth = len(parts) if entry.kind == "dir" else len(parts) - 1
        for end in range(1, depth + 1):
            found.add("/".join(parts[:end]))
    return sorted(found, key=lambda folder: (folder.count("/"), folder))


def _make_folder(staging: Path, relpath: str) -> None:
    with file_commands.import_os_errors(relpath):
        confined.make_folder(staging, relpath)


def stage_import(
    staging: Path,
    zf: zipfile.ZipFile,
    plan: ImportPlan,
    *,
    mirror_cap: int,
    cancelled: threading.Event,
) -> None:
    """Write the plan into `staging`, an empty folder that the store made
    for this import only. Every write goes through `confined` and makes a
    new name. Raises PathError (`import_refused`, `import_too_large`,
    `import_too_many`; `import_no_space` or `import_blocked` for a disk
    error, through `import_os_errors`, with the path) or ImportCancelled;
    the caller then removes the staging folder. Writes no history entry
    and no `log.jsonl`."""
    folders = _folders(plan)
    for folder in folders:
        _check(cancelled)
        _make_folder(staging, folder)
    caps = file_commands.ImportCaps(max_files=transfer_format.PROJECT_IMPORT_MAX_FILES)
    written: list[str] = []
    for entry in plan.entries:
        if entry.kind != "file":
            continue
        _check(cancelled)
        caps.next_file(entry.relpath)
        checked = plan.checked.get(entry.relpath)
        with file_commands.import_os_errors(entry.relpath):
            if checked is None:
                _stream(staging, zf, entry, caps, cancelled)
            else:
                data = _checked_bytes(entry.relpath, checked)
                caps.add(entry.relpath, len(data))
                with confined.create_file(staging, entry.relpath) as out:
                    out.write(data)
        written.append(entry.relpath)
    made = set(folders)
    for folder in ("files", "agents", ENV_DIR):
        if folder not in made:
            _make_folder(staging, folder)
    _make_folder(staging, HISTORY_DIR)
    for agent in sorted({folder.split("/")[1] for folder in made if folder.startswith("agents/")}):
        _make_folder(staging, f"agents/{agent}/runs")
    # I1: the mirror knows every imported surface file, so the watcher's
    # events of the move and the next startup scan hash equal: no entry.
    with file_commands.import_os_errors(HISTORY_DIR):
        mirror = Mirror(staging, BlobStore(staging), mirror_cap)
        for relpath in written:
            _check(cancelled)
            if on_surface(relpath):
                mirror.refresh(relpath)
        mirror.save()
