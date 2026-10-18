"""Export of a project (Pass 5): the plan, which names go into the archive.

The plan walks the project with `confined` only, so it enters no link, and it
lists only the parts of a project the app owns (`transfer_format.app_part`).
A name in those parts that cannot go out (a dot name, a temp name, a name the
app cannot use, a link, a FIFO) is left out and counted; a name in no part is
not counted. The plan refuses the export when the archive could not be
imported again (`export_refused`), also when the project id cannot be the
zip's root folder (`transfer_format.root_refusal`, ruling R9).

The writer makes the zip from the bytes it reads through `confined`, never
from a path (H3). The same read feeds the key scan (M3). It writes
`canvas.json` and each `agent.json` again from the parsed model, with every
pin null, so a field the model does not know never goes out. The export
area holds the zip files in the app container only (L2)."""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Literal, NamedTuple

from pydantic import BaseModel, ValidationError

from wocai.store import confined, transfer_format
from wocai.store.canvas import Canvas, canvas_text
from wocai.store.commands.agents import AgentSettings, settings_text
from wocai.store.commands.base import shapes_the_canvas
from wocai.store.keyscan import FileScan, KeyScanner
from wocai.store.layout import ENV_IN, ENV_TXT
from wocai.store.paths import CANVAS_FILE, PathError, printable_cut


class ExportEntry(NamedTuple):
    relpath: str
    kind: Literal["file", "dir"]
    size: int


class ExportPlan(NamedTuple):
    entries: list[ExportEntry]
    """Parents before their children."""
    left_out: int
    content_bytes: int
    files: int


MIB = 1024 * 1024
GIB = 1024 * MIB


def _refused(message: str) -> PathError:
    return PathError("export_refused", message)


def _size(limit: int) -> str:
    if limit % GIB == 0:
        return f"{limit // GIB} GiB"
    return f"{limit // MIB:,} MiB" if limit % MIB == 0 else f"{limit:,} bytes"


def _check_file_size(relpath: str, size: int) -> None:
    """Refuse the export when one file is over the file limit of an import
    (the user's decision of 2026-10-18). The limit is read at call time."""
    limit = transfer_format.PROJECT_IMPORT_FILE_MAX_BYTES
    if size > limit:
        raise _refused(
            f"{printable_cut(relpath)} is larger than {_size(limit)}, the limit for one file in an "
            "export. Make the file smaller or remove it, then export."
        )


def _check_total_size(content_bytes: int) -> None:
    """Refuse the export when the files together are over the total limit of
    an import. `content_bytes` counts the files under the root folder only,
    not the manifest (ruling R3)."""
    limit = transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES
    if content_bytes > limit:
        raise _refused(
            f"This project is larger than {_size(limit)}, the limit for an export. "
            "Remove files, then export."
        )


class _Walk:
    def __init__(self, root: Path, project_id: str) -> None:
        self.root = root
        self.project_id = project_id
        self.entries: list[ExportEntry] = []
        self.left_out = 0
        self.content_bytes = 0
        self.files = 0
        self.examined = 0
        self.folded: dict[str, str] = {}

    def run(self) -> ExportPlan:
        if transfer_format.root_refusal(self.project_id) is not None:
            raise _refused("Rename the project with letters or digits, then export.")
        found = confined.kind(self.root, CANVAS_FILE)
        if found is None:
            raise _refused(f"{CANVAS_FILE} is missing; this folder is not a project")
        if found != "file":
            raise _refused(f"{CANVAS_FILE} is not a regular file")
        self.visit(())
        _check_total_size(self.content_bytes)
        return ExportPlan(self.entries, self.left_out, self.content_bytes, self.files)

    def visit(self, parent: tuple[str, ...]) -> None:
        relative = "/".join(parent) or "."
        try:
            names = confined.listdir(self.root, relative)
        except (FileNotFoundError, NotADirectoryError, PathError) as exc:
            gone = not isinstance(exc, PathError) or exc.code == "path_outside_project"
            if not parent or not gone:
                raise
            # The folder turned into a link or went away during the walk.
            self.drop("/".join(parent))
            return
        for name, kind in names:
            parts = (*parent, name)
            if kind in ("file", "dir"):
                if not transfer_format.app_part(parts, kind):
                    continue
            elif not (
                transfer_format.app_part(parts, "file") or transfer_format.app_part(parts, "dir")
            ):
                continue
            self.examined += 1
            if self.examined > transfer_format.EXPORT_MAX_ENTRIES:
                raise _refused(
                    f"The project has more than {transfer_format.EXPORT_MAX_ENTRIES:,} files and "
                    "folders to export. Remove files, then export."
                )
            if kind not in ("file", "dir") or transfer_format.segment_refusal(name) is not None:
                self.left_out += 1
                continue
            self.add(parts, kind)

    def add(self, parts: tuple[str, ...], kind: Literal["file", "dir"]) -> None:
        relpath = "/".join(parts)
        reason = transfer_format.path_refusal(relpath)
        if reason is not None:
            raise _refused(f"{printable_cut(relpath)}: {reason}. Rename or remove it, then export.")
        earlier = self.folded.setdefault(transfer_format.fold_key(relpath), relpath)
        if earlier != relpath:
            raise _refused(
                f"{printable_cut(earlier)} and {printable_cut(relpath)} are the same name on a "
                "system that ignores case or accents. Rename one, then export."
            )
        if kind == "dir":
            self.entries.append(ExportEntry(relpath, "dir", 0))
            self.visit(parts)
            return
        info = confined.lstat(self.root, relpath)
        if info is None or not stat.S_ISREG(info.st_mode):
            self.left_out += 1  # gone, or no longer a regular file
            return
        _check_file_size(relpath, info.st_size)
        self.entries.append(ExportEntry(relpath, "file", info.st_size))
        self.content_bytes += info.st_size
        self.files += 1

    def drop(self, folder: str) -> None:
        """Leave out a folder that the walk cannot list. `add` listed the
        folder last and then called `visit`, so the folder is the last entry
        and nothing in it is listed yet."""
        entry = self.entries.pop()
        assert entry.relpath == folder and entry.kind == "dir"
        del self.folded[transfer_format.fold_key(folder)]
        self.left_out += 1


def plan_export(root: Path, project_id: str) -> ExportPlan:
    """The files and folders of the project `project_id` at `root` that an
    export holds."""
    return _Walk(root, project_id).run()


# -- the writer ----------------------------------------------------------------

_BLOCK = 65_536
_ZIP64_AT = 1 << 31
_FILE_ATTR = 0o100644 << 16
_DIR_ATTR = (0o40755 << 16) | 0x10
_STAMP = "%Y-%m-%dT%H:%M:%SZ"
_REQUIREMENTS = (ENV_IN, ENV_TXT)
_URL_USERINFO = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s/@]+@")


class ExportFacts(BaseModel):
    zip_bytes: int
    content_bytes: int
    """The project's files before compression; the manifest is not in it."""
    files: int
    left_out: int
    importable: bool
    """False when another Wocai cannot import the zip: then `warnings` says why."""
    warnings: list[str]


def import_warnings(*, files: int, entries: int) -> list[str]:
    """Why another Wocai cannot import the export: the count limits of an
    import (SPEC delta S5). They warn; they never refuse. The limits are
    read at call time from their modules. `files` is the count that the
    import checks: the files under the root folder only, not the manifest
    (ruling R3). `entries` counts the project's files and folders, and the
    manifest is one more entry of the zip (the import's entry limit counts
    every entry). The size limits refuse instead (`_check_file_size`,
    `_check_total_size`)."""
    found: list[str] = []
    if files > transfer_format.PROJECT_IMPORT_MAX_FILES:
        found.append(
            f"This project holds more than {transfer_format.PROJECT_IMPORT_MAX_FILES:,} files. "
            "Another Wocai cannot import it."
        )
    if entries + 1 > transfer_format.ZIP_MAX_ENTRIES:
        found.append(
            f"This project holds more than {transfer_format.ZIP_MAX_ENTRIES:,} files and folders. "
            "Another Wocai cannot import it."
        )
    return found


def _key_found(relpath: str) -> PathError:
    # Names the file, never the key.
    return _refused(
        f"{printable_cut(relpath)} holds a configured API key. "
        "Remove the key from the file, then export."
    )


def _read_capped(root: Path, relpath: str, cap: int) -> bytes:
    with confined.open_file(root, relpath) as handle:
        data = handle.read(cap + 1)
    if len(data) > cap:
        raise _refused(
            f"{printable_cut(relpath)} is larger than {_size(cap)}. Another Wocai cannot "
            "import it. Make the file smaller, then export."
        )
    return data


def _scanned(relpath: str, data: bytes, scanner: KeyScanner) -> bytes:
    """The raw bytes go through the key scan before they are parsed, so no
    message about a file that holds a key can show a part of it."""
    if scanner.new_file().feed(data):
        raise _key_found(relpath)
    return data


def _not_valid(relpath: str, what: str, exc: ValidationError, scanner: KeyScanner) -> PathError:
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    detail = f"{location}: {first['msg']}" if location else first["msg"]
    if scanner.new_file().feed(detail.encode("utf-8", "surrogatepass")):
        detail = location  # the pydantic message shows a decoded key
    return PathError(
        "export_refused",
        f"{printable_cut(relpath)} is not valid {what}. Correct the file, then export.",
        detail=detail,
    )


def _canvas_bytes(root: Path, scanner: KeyScanner) -> bytes:
    raw = _read_capped(root, CANVAS_FILE, transfer_format.PARSED_FILE_MAX_BYTES)
    try:
        canvas = Canvas.model_validate_json(_scanned(CANVAS_FILE, raw, scanner))
    except ValidationError as exc:
        raise _not_valid(CANVAS_FILE, "canvas data", exc, scanner) from exc
    return canvas_text(canvas).encode("utf-8")


def _settings_bytes(root: Path, relpath: str, scanner: KeyScanner) -> bytes:
    raw = _read_capped(root, relpath, transfer_format.PARSED_FILE_MAX_BYTES)
    try:
        settings = AgentSettings.model_validate_json(_scanned(relpath, raw, scanner))
    except ValidationError as exc:
        raise _not_valid(relpath, "settings", exc, scanner) from exc
    # A pin names a run of this machine, and the runs never go out.
    unpinned = settings.model_copy(
        update={"outputs": [entry.model_copy(update={"pin": None}) for entry in settings.outputs]}
    )
    return settings_text(unpinned).encode("utf-8")


def _requirements_bytes(root: Path, relpath: str, scanner: KeyScanner) -> bytes:
    raw = _scanned(
        relpath, _read_capped(root, relpath, transfer_format.REQUIREMENTS_MAX_BYTES), scanner
    )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _refused(
            f"{relpath} is not UTF-8 text. Another Wocai cannot import it. "
            "Save the file as UTF-8, then export."
        ) from exc
    if _URL_USERINFO.search(text):
        # The URL can hold a password, so the message never shows it.
        raise _refused(
            f"{relpath} holds a URL with a user name or a password. "
            "Remove them from the file, then export."
        )
    return raw


def _file_blocks(root: Path, relpath: str) -> Iterator[bytes]:
    with confined.open_file(root, relpath) as handle:
        while block := handle.read(_BLOCK):
            yield block


def _put(
    zf: zipfile.ZipFile,
    name: str,
    stamp: tuple[int, int, int, int, int, int],
    size: int,
    blocks: Iterable[bytes],
    scan: FileScan,
    relpath: str,
) -> int:
    """Write one file entry from `blocks`. Each block goes to the key scan
    before it goes to the zip. Gives the count of bytes written."""
    info = zipfile.ZipInfo(name, stamp)
    info.external_attr = _FILE_ATTR
    info.compress_type = zipfile.ZIP_DEFLATED
    # A ZipInfo made here does not get the ZipFile's compresslevel (only
    # writestr with a name does), and Python 3.12 has no public field for it.
    info._compresslevel = 1
    # zipfile also turns zip64 on from file_size (file_size * 1.05 > limit).
    info.file_size = size
    written = 0
    with zf.open(info, "w", force_zip64=size >= _ZIP64_AT) as sink:
        for block in blocks:
            if scan.feed(block):
                raise _key_found(relpath)
            sink.write(block)
            written += len(block)
    return written


def write_export(
    root: Path,
    project_id: str,
    plan: ExportPlan,
    out: BinaryIO,
    scanner: KeyScanner,
    *,
    app_version: str,
    now: str,
) -> ExportFacts:
    """Write the zip of `plan` to `out`: the manifest first, then one entry
    `<project_id>/<relpath>` per entry of the plan, all stamped `now`.
    Raises PathError("export_refused") for a key in a file, a user-info URL
    in a requirements file, or a content that an import would refuse (a
    file or a total over the size limits, a zip over the body limit)."""
    stamp = datetime.strptime(now, _STAMP).timetuple()[:6]
    manifest = transfer_format.ExportManifest(
        format=transfer_format.EXPORT_FORMAT,
        version=transfer_format.EXPORT_VERSION,
        project=project_id,
        exported_at=now,
        app=app_version,
    )
    manifest_bytes = (manifest.model_dump_json(indent=2) + "\n").encode("utf-8")
    content_bytes = 0
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        _put(
            zf,
            transfer_format.EXPORT_MANIFEST,
            stamp,
            len(manifest_bytes),
            [manifest_bytes],
            scanner.new_file(),
            transfer_format.EXPORT_MANIFEST,
        )
        for entry in plan.entries:
            name = f"{project_id}/{entry.relpath}"
            if entry.kind == "dir":
                info = zipfile.ZipInfo(name + "/", stamp)
                info.external_attr = _DIR_ATTR
                # mkdir sets these only for a name, not for a ZipInfo.
                info.CRC = info.compress_size = info.file_size = 0
                zf.mkdir(info)
                continue
            if entry.relpath == CANVAS_FILE:
                data: bytes | None = _canvas_bytes(root, scanner)
            elif shapes_the_canvas(entry.relpath):
                data = _settings_bytes(root, entry.relpath, scanner)
            elif entry.relpath in _REQUIREMENTS:
                data = _requirements_bytes(root, entry.relpath, scanner)
            else:
                data = None
            if data is None:
                size, blocks = entry.size, _file_blocks(root, entry.relpath)
            else:
                size, blocks = len(data), iter([data])
            written = _put(zf, name, stamp, size, blocks, scanner.new_file(), entry.relpath)
            content_bytes += written
            # The canvas and each agent.json are written again, so the
            # bytes written can differ from the plan's sizes.
            _check_file_size(entry.relpath, written)
    _check_total_size(content_bytes)
    zip_bytes = out.seek(0, os.SEEK_END)
    body_limit = transfer_format.PROJECT_IMPORT_TOTAL_MAX_BYTES + transfer_format.ZIP_MARGIN_BYTES
    if zip_bytes > body_limit:
        # The zip's own records (long paths, many entries) pushed it over
        # the request body limit of an import.
        raise _refused(
            f"The export file is larger than {_size(body_limit)}, the limit for an import. "
            "Remove files, then export."
        )
    warnings = import_warnings(files=plan.files, entries=len(plan.entries))
    return ExportFacts(
        zip_bytes=zip_bytes,
        content_bytes=content_bytes,
        files=plan.files,
        left_out=plan.left_out,
        importable=not warnings,
        warnings=warnings,
    )


# -- the export area (L2) ------------------------------------------------------

_EXPORT_NAME = re.compile(r"^export-[a-z0-9_]+\.zip$")
_AREA_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_AREA_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


class ExportArea:
    """The folder of the export zip files: in the app container only, never
    a shared volume. Each file comes from `mkstemp` (0600) and lives until
    its download ends, its token expires, or the startup sweep. A link is
    never followed: not at the root and not at a name."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self) -> int:
        """The area's descriptor. A link at the root fails with ELOOP."""
        return os.open(self.root, _AREA_DIR)

    @staticmethod
    def _name(name: str) -> str:
        if not _EXPORT_NAME.fullmatch(name):
            raise PathError("not_found", f"{printable_cut(name)} is not an export file")
        return name

    def create(self) -> tuple[str, BinaryIO]:
        """A new empty export file, open for writing, and its name."""
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = self._folder()
        try:
            os.fchmod(folder, 0o700)
        finally:
            os.close(folder)
        fd, path = tempfile.mkstemp(dir=self.root, prefix="export-", suffix=".zip")
        return os.path.basename(path), os.fdopen(fd, "w+b")

    def open(self, name: str) -> BinaryIO:
        self._name(name)
        folder = self._folder()
        try:
            fd = os.open(name, _AREA_READ, dir_fd=folder)
        finally:
            os.close(folder)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise PathError("not_found", f"{name} is not an export file")
            os.set_blocking(fd, True)
            return os.fdopen(fd, "rb")
        except BaseException:
            os.close(fd)
            raise

    def size(self, name: str) -> int:
        with self.open(name) as handle:
            return os.fstat(handle.fileno()).st_size

    def remove(self, name: str) -> None:
        """Remove one export file. A missing file is fine. A link is removed
        itself, never its target."""
        self._name(name)
        try:
            folder = self._folder()
        except FileNotFoundError:
            return
        try:
            os.unlink(name, dir_fd=folder)
        except FileNotFoundError:
            pass
        finally:
            os.close(folder)

    def free_bytes(self) -> int:
        """The free space where the export files go. Before the first export
        the folder can be missing: then the space of the nearest folder above."""
        place = self.root
        while not place.exists() and place.parent != place:
            place = place.parent
        return shutil.disk_usage(place).free

    def sweep(self) -> int:
        """Remove every export file (at startup: the files a crash left).
        Gives the count removed."""
        try:
            folder = self._folder()
        except FileNotFoundError:
            return 0
        removed = 0
        try:
            for name in os.listdir(folder):
                if _EXPORT_NAME.fullmatch(name):
                    try:
                        os.unlink(name, dir_fd=folder)
                    except FileNotFoundError:
                        continue
                    removed += 1
        finally:
            os.close(folder)
        return removed


class ExportSnapshot(NamedTuple):
    name: str
    """The file in the export area."""
    facts: ExportFacts
