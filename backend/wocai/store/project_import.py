"""Import of a project (Pass 5): the plan. An attacker can write the zip.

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
first problem."""

from __future__ import annotations

import json
import re
import stat
import types
import unicodedata
import zipfile
import zlib
from typing import Literal, NamedTuple, TypeVar, Union, get_args, get_origin

from pydantic import BaseModel, ValidationError

from wocai.store import transfer_format
from wocai.store.canvas import Canvas
from wocai.store.commands import files as file_commands
from wocai.store.commands.agents import AgentSettings
from wocai.store.commands.base import shapes_the_canvas
from wocai.store.layout import ENV_IN, ENV_TXT
from wocai.store.paths import (
    CANVAS_FILE,
    PathError,
    printable_cut,
    validate_project_id,
    validate_segment,
)
from wocai.store.transfer_format import ExportManifest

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
