"""Confined disk access: every store read and write of a project path.

Windows, path-based (copilot-local design §11). Each function first checks
the project-relative path with `store/paths.py`: no `..`, not absolute, no
drive letter, and only names that Windows can use. Then it joins the path
to the project folder and refuses it when the project folder, or a
component of the path that exists, is a link: a symbolic link, or a reparse
point whose tag is a name surrogate (a junction, a mount point). Such a
path fails closed with `PathError("path_outside_project")`. Other reparse
points (a OneDrive placeholder, a deduplicated file, an app execution
alias) do not lead to another name, so they are ordinary files and
folders here: work machines often keep folders under OneDrive. Where a function says so, a link at
the last component is reported or removed, not refused: it is never
followed.

A write goes into a temp file beside the target (`temp_name_for`), then
`replace_with_retry` moves it onto the name, so a reader never sees half a
file. Windows refuses `os.replace` and `os.rename` while another program
(an editor, a virus scanner, the search indexer) holds the file, or a file
in the folder, open, so `replace_with_retry` and `rename_with_retry` try
the move again for a short time.

The link check is made by name, and the open by name comes after it.
Another program can put a link at the path between the two. The Linux
build closed that race with folder descriptors (`O_NOFOLLOW`, `dir_fd`),
which Windows does not have. The race guard went with decision U8: the
security of this build is simplified for a demo with one local user.
"""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
import stat as st
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import BinaryIO, Callable, Iterable, Iterator, Literal

from wocai.store.paths import PathError, normalize_relpath, validate_segment
from wocai.store.sizes import size_text

Kind = Literal["file", "dir", "link", "other"]

_MOVE_TRIES = 10
_MOVE_DELAY_SECONDS = 0.05
_NAME_SURROGATE = 0x20000000
"""The bit of a reparse tag that says the reparse point leads to another
name (IO_REPARSE_TAG_SYMLINK and IO_REPARSE_TAG_MOUNT_POINT, the tag of a
junction, have it)."""


def _link_refused(relpath: str) -> PathError:
    return PathError(
        "path_outside_project",
        f"{relpath!r} goes through a symbolic link; the project store does not follow links",
    )


def _is_link(info: os.stat_result) -> bool:
    """A symbolic link, or a reparse point whose tag is a name surrogate (a
    junction, a mount point). Python gives a junction the mode of a folder,
    so the mode alone is not enough."""
    if st.S_ISLNK(info.st_mode):
        return True
    return bool(info.st_file_attributes & st.FILE_ATTRIBUTE_REPARSE_POINT) and bool(
        info.st_reparse_tag & _NAME_SURROGATE
    )


def _kind(info: os.stat_result) -> Kind:
    if _is_link(info):
        return "link"
    if st.S_ISDIR(info.st_mode):
        return "dir"
    if st.S_ISREG(info.st_mode):
        return "file"
    return "other"


def _lstat_or_none(path: Path) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None


def _parts(relpath: str) -> tuple[str, ...]:
    """The checked components of `relpath` (`normalize_relpath`)."""
    return normalize_relpath(relpath).parts


def _checked(root: Path, relpath: str, *, leaf: bool) -> Path:
    """`root / relpath` after the name checks. The project folder and each
    component of the path that exists must be no link; with `leaf=False`
    the last component (the project folder itself for ".") is not checked.
    The first component that does not exist ends the check: nothing below
    it exists."""
    parts = _parts(relpath)
    steps = [root]
    for part in parts:
        steps.append(steps[-1] / part)
    for path in steps if leaf else steps[:-1]:
        info = _lstat_or_none(path)
        if info is None:
            break
        if _is_link(info):
            raise _link_refused(relpath)
    return steps[-1]


def _target(root: Path, relpath: str) -> Path:
    """The checked path of a file to make or change, never the project
    folder itself. A link at the last component is not checked here."""
    if not _parts(relpath):
        raise PathError("invalid_name", "The project folder itself is not a file")
    return _checked(root, relpath, leaf=False)


# -- questions ---------------------------------------------------------


def lstat(root: Path, relpath: str) -> os.stat_result | None:
    """What is at `relpath`, never through a link; None when nothing is.
    A link at the last component is reported (as a link), not followed. A
    link before it raises."""
    path = _checked(root, relpath, leaf=False)
    return _lstat_or_none(path)


def kind_of(info: os.stat_result) -> Kind:
    """The kind of a stat that `lstat` gave."""
    return _kind(info)


def kind(root: Path, relpath: str) -> Kind | None:
    found = lstat(root, relpath)
    return None if found is None else _kind(found)


def is_file(root: Path, relpath: str) -> bool:
    """A regular file. A link is not a file here, whatever it points at."""
    return kind(root, relpath) == "file"


def is_dir(root: Path, relpath: str) -> bool:
    """A real folder. A link or a junction is not a folder here, whatever
    it points at."""
    return kind(root, relpath) == "dir"


def exists(root: Path, relpath: str) -> bool:
    """Anything at the name, a link included."""
    return kind(root, relpath) is not None


def folder_exists(path: Path) -> bool:
    """A real folder at an absolute path the app owns (a project folder in
    the projects root). A link or a junction there is not a project."""
    found = _lstat_or_none(path)
    return found is not None and _kind(found) == "dir"


def _folder(root: Path, relpath: str) -> Path:
    """The checked path of a folder to read: no link at any component."""
    return _checked(root, relpath, leaf=True)


def listdir(root: Path, relpath: str) -> list[tuple[str, Kind]]:
    """A folder's direct children, sorted by name, each with its kind. A
    link is listed as a link and never entered."""
    return _scan(_folder(root, relpath))


def scan_capped(
    root: Path, relpath: str, *, limit: int, examine: int, keep: Callable[[str, Kind], bool]
) -> tuple[list[tuple[str, Kind, os.stat_result]], bool]:
    """A folder's direct children for which `keep(name, kind)` is true, each
    with its kind and its own stat (never the stat of what a link points
    at), at most `limit` of them, sorted by name; the flag says there are
    more. The scan stops at the first child past the limit, and after it
    has looked at `examine` children of any kind (a name `keep` refuses
    counts too, with the flag set), so a folder of a million files, or of a
    million hidden names, costs a fixed number of steps: which ones are
    named then depends on the folder's own order."""
    found: list[tuple[str, Kind, os.stat_result]] = []
    with os.scandir(_folder(root, relpath)) as entries:
        looked = 0
        for entry in entries:
            looked += 1
            if looked > examine:
                return sorted(found, key=lambda item: item[0]), True
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            what = _kind(info)
            if not keep(entry.name, what):
                continue
            if len(found) == limit:
                return sorted(found, key=lambda item: item[0]), True
            found.append((entry.name, what, info))
    return sorted(found, key=lambda item: item[0]), False


def count_capped(
    root: Path, relpath: str, *, limit: int, examine: int, keep: Callable[[str, Kind], bool]
) -> int:
    """How many direct children of a folder pass `keep(name, kind)`, counted
    up to `limit` and no further, and from the first `examine` children
    only: a folder of a million files, or of a million hidden names, costs a
    fixed number of steps."""
    count = 0
    looked = 0
    with os.scandir(_folder(root, relpath)) as entries:
        for entry in entries:
            looked += 1
            if looked > examine:
                break
            try:
                what = _kind(entry.stat(follow_symlinks=False))
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            if keep(entry.name, what):
                count += 1
                if count == limit:
                    break
    return count


def _scan(folder: Path) -> list[tuple[str, Kind]]:
    found: list[tuple[str, Kind]] = []
    with os.scandir(folder) as entries:
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            found.append((entry.name, _kind(info)))
    return sorted(found)


def files_capped(
    root: Path, relpath: str, *, skip: Callable[[str], bool], limit: int
) -> tuple[list[str], bool]:
    """The names of the regular files directly in a folder, less the names
    for which `skip` is true,
    at most `limit` of them, sorted; the flag says there are more. The
    scan stops at the first file past the limit, so a folder of a million
    files costs `limit` entries, not a million: which ones are named then
    depends on the folder's own order."""
    found: list[str] = []
    with os.scandir(_folder(root, relpath)) as entries:
        for entry in entries:
            try:
                if _kind(entry.stat(follow_symlinks=False)) != "file":
                    continue
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            if skip(entry.name):
                continue
            if len(found) == limit:
                return sorted(found), True
            found.append(entry.name)
    return sorted(found), False


def walk(root: Path, relpath: str) -> list[tuple[str, Kind]]:
    """Every entry below `relpath`, project-relative, parents before their
    children. A link is listed and never entered. A folder that goes away
    during the walk is listed and not entered."""
    top = normalize_relpath(relpath).as_posix()
    found: list[tuple[str, Kind]] = []
    _walk(_folder(root, relpath), top, found)
    return found


def _walk(folder: Path, prefix: str, found: list[tuple[str, Kind]]) -> None:
    for name, what in _scan(folder):
        rel = name if prefix == "." else f"{prefix}/{name}"
        found.append((rel, what))
        if what != "dir":
            continue
        with suppress(FileNotFoundError, NotADirectoryError):
            _walk(folder / name, rel, found)


def walk_files(root: Path, relpath: str) -> list[str]:
    """The regular files below `relpath`, project-relative."""
    return [rel for rel, what in walk(root, relpath) if what == "file"]


def walk_files_capped(
    root: Path, relpath: str, *, limit: int, skip: Callable[[str], bool]
) -> tuple[list[str], bool]:
    """The regular files below `relpath`, project-relative, sorted, at most
    `limit`; the flag says there are more. A path for which `skip` is true
    is left out and, for a folder, not entered. The walk stops at the first
    file past the limit, so a run folder of a million files costs `limit`
    entries. A link is never entered; a folder that goes away during the
    walk is not entered."""
    top = normalize_relpath(relpath).as_posix()
    found: list[str] = []
    more = _walk_capped(_folder(root, relpath), top, found, limit, skip)
    return sorted(found), more


def _walk_capped(
    folder: Path, prefix: str, found: list[str], limit: int, skip: Callable[[str], bool]
) -> bool:
    for name, what in _scan(folder):
        rel = name if prefix == "." else f"{prefix}/{name}"
        if skip(rel):
            continue
        if what == "file":
            if len(found) == limit:
                return True
            found.append(rel)
        elif what == "dir":
            try:
                if _walk_capped(folder / name, rel, found, limit, skip):
                    return True
            except (FileNotFoundError, NotADirectoryError):
                continue
    return False


# -- reads -------------------------------------------------------------


def _file_at(root: Path, relpath: str) -> Path:
    """The checked path of a regular file, or of nothing yet. A link at
    any component raises; anything else that is not a regular file (a
    folder) raises PathError("not_found")."""
    path = _target(root, relpath)
    found = _lstat_or_none(path)
    if found is not None and _is_link(found):
        raise _link_refused(relpath)
    if found is not None and not st.S_ISREG(found.st_mode):
        raise PathError("not_found", f"{relpath!r} is not a file in this project")
    return path


@contextmanager
def open_file(root: Path, relpath: str) -> Iterator[BinaryIO]:
    """A regular file opened for reading. A link at any component raises
    PathError("path_outside_project"); anything but a regular file at the
    name (a folder) raises PathError("not_found"); nothing at the name
    raises FileNotFoundError."""
    path = _file_at(root, relpath)
    with open(path, "rb") as handle:
        yield handle


def read_bytes(root: Path, relpath: str) -> bytes:
    with open_file(root, relpath) as handle:
        return handle.read()


def file_sha256(root: Path, relpath: str, *, block: int = 1_048_576) -> str:
    """The sha256 of a file, read in blocks of `block` bytes: a large file is
    never held in memory. The same refusals as `open_file`."""
    digest = hashlib.sha256()
    with open_file(root, relpath) as source:
        while chunk := source.read(block):
            digest.update(chunk)
    return digest.hexdigest()


def read_text(root: Path, relpath: str) -> str:
    return read_bytes(root, relpath).decode("utf-8")


# -- writes ------------------------------------------------------------


def _move_while_held(move: Callable[[Path, Path], None], src: Path, dst: Path) -> None:
    """`move(src, dst)`. Windows refuses a move with PermissionError while
    another program holds `src`, `dst` or a file in a moved folder open, so
    it is tried up to 10 times, 50 ms apart. The last PermissionError
    raises. Any other error raises at once."""
    for attempt in range(1, _MOVE_TRIES + 1):
        try:
            move(src, dst)
            return
        except PermissionError:
            if attempt == _MOVE_TRIES:
                raise
            time.sleep(_MOVE_DELAY_SECONDS)


def replace_with_retry(src: Path, dst: Path) -> None:
    """`os.replace(src, dst)`, tried again while the file is held open
    (`_move_while_held`). It replaces a file at `dst`."""
    _move_while_held(os.replace, src, dst)


def rename_with_retry(src: Path, dst: Path) -> None:
    """`os.rename(src, dst)`, tried again while the file is held open
    (`_move_while_held`). On Windows it never replaces anything: a name at
    `dst` raises FileExistsError at once."""
    _move_while_held(os.rename, src, dst)


def _writable_target(root: Path, relpath: str) -> Path:
    """The checked path of a whole-file write. A link at the name is
    refused, not replaced; a folder at the name raises IsADirectoryError
    (`os.replace` would give PermissionError on Windows, after every try)."""
    path = _target(root, relpath)
    found = _lstat_or_none(path)
    if found is not None and _is_link(found):
        raise _link_refused(relpath)
    if found is not None and st.S_ISDIR(found.st_mode):
        raise IsADirectoryError(errno.EISDIR, "Is a folder", relpath)
    return path


def _open_new(tmp: Path) -> BinaryIO:
    """The temp file, made new ("x"). A leftover temp file of a crash is
    removed once, then made again."""
    try:
        return open(tmp, "xb")
    except FileExistsError:
        os.unlink(tmp)
        return open(tmp, "xb")


def temp_name_for(name: str) -> str:
    """The temp file of a write at `name`, in the same folder: a name of one
    fixed length, from a hash of `name`, so a final name can use the whole
    path segment (255 characters) and a leftover temp file of a crash is the
    one the next write at the same name replaces."""
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    return f".wocai-{digest}.tmp"


def write_bytes(root: Path, relpath: str, data: bytes, *, tmp_name: str | None = None) -> None:
    """A whole-file write: a temp file beside the target, fsync, then
    `replace_with_retry` onto the name. A link at the name is refused, not
    replaced. `tmp_name` defaults to `temp_name_for(name)`, a name the
    watcher skips."""
    path = _writable_target(root, relpath)
    tmp = path.parent / (tmp_name or temp_name_for(path.name))
    try:
        with _open_new(tmp) as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        replace_with_retry(tmp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def _stream_to_temp(
    tmp: Path,
    source: BinaryIO,
    *,
    max_bytes: int,
    too_large: Callable[[int], PathError],
    block: int,
) -> tuple[int, str]:
    """`source` into the new temp file `tmp`, in blocks of `block` bytes,
    with fsync. The read stops at `max_bytes` plus one byte (SPEC §11):
    more than `max_bytes` raises `too_large(bytes read)`. The caller
    removes the temp file when this raises. Gives the bytes written and
    their sha256."""
    digest = hashlib.sha256()
    size = 0
    with _open_new(tmp) as handle:
        while chunk := source.read(min(block, max_bytes + 1 - size)):
            size += len(chunk)
            if size > max_bytes:
                raise too_large(size)
            digest.update(chunk)
            handle.write(chunk)
        handle.flush()
        os.fsync(handle.fileno())
    return size, digest.hexdigest()


def write_stream(
    root: Path, relpath: str, source: BinaryIO, *, max_bytes: int, block: int = 1_048_576
) -> tuple[int, str]:
    """A whole-file write from `source`, as `write_bytes` does it (a temp
    file beside the target, fsync, `replace_with_retry`; a link at the name
    is refused), but in blocks of `block` bytes: a large file is never held
    in memory. More than `max_bytes` raises PathError("copy_too_large") and
    removes the temp file. Gives the bytes written and their sha256."""

    def too_large(_size: int) -> PathError:
        return PathError(
            "copy_too_large",
            f"{relpath} is more than {size_text(max_bytes)}, the limit for "
            "this copy. Nothing was written at this name.",
        )

    path = _writable_target(root, relpath)
    tmp = path.parent / temp_name_for(path.name)
    try:
        size, digest = _stream_to_temp(tmp, source, max_bytes=max_bytes, too_large=too_large, block=block)
        replace_with_retry(tmp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise
    return size, digest


def write_stream_new(
    root: Path,
    folder: str,
    names: Iterable[str],
    source: BinaryIO,
    *,
    max_bytes: int,
    too_large: Callable[[int], PathError],
    block: int = 1_048_576,
) -> tuple[str, int, str]:
    """A new file in `folder` from `source`, which never replaces anything
    (Save a copy, security Low-1). The size from `fstat` of the source is
    checked first: more than `max_bytes` raises `too_large(size)` before a
    temp file is made. Then the bytes go into a temp file in blocks, as for
    `write_stream`, also with `too_large` for a file that grows. The end is
    `rename_with_retry` of the temp file onto the first of `names` that
    nothing holds: on Windows `os.rename` never replaces a file, a folder
    or a link, and a name that is taken (FileExistsError) goes on to the
    next name. The temp file is always removed. Each name is checked as a path
    segment when its turn comes; the first one before the temp file is
    made. Gives the name, the bytes written and their sha256."""
    on_disk = os.fstat(source.fileno()).st_size
    if on_disk > max_bytes:
        raise too_large(on_disk)
    choices = iter(names)

    def next_name() -> str:
        name = next(choices, None)
        if name is None:
            raise PathError("name_conflict", f"No name is free in {folder}/")
        validate_segment(name)  # one name: the file is made in `folder` only
        _parts(f"{folder}/{name}")
        return name

    name = next_name()
    place = _folder(root, folder)
    tmp = place / temp_name_for(name)
    try:
        size, digest = _stream_to_temp(tmp, source, max_bytes=max_bytes, too_large=too_large, block=block)
        while True:
            try:
                rename_with_retry(tmp, place / name)
            except FileExistsError:
                name = next_name()
                continue
            return name, size, digest
    finally:
        with suppress(OSError):
            os.unlink(tmp)


def write_text(root: Path, relpath: str, text: str, *, tmp_name: str | None = None) -> None:
    """utf-8; the caller's own line endings are written as they are."""
    write_bytes(root, relpath, text.encode("utf-8"), tmp_name=tmp_name)


def append_bytes(root: Path, relpath: str, data: bytes) -> None:
    """Append to a regular file, creating it when it is not there."""
    path = _file_at(root, relpath)
    with open(path, "ab") as handle:
        handle.write(data)


def mkdir(root: Path, relpath: str) -> None:
    """One new folder; its parent must exist. Raises FileExistsError when
    anything (a link included) is at the name."""
    os.mkdir(_target(root, relpath))


def ensure_folder(root: Path, relpath: str) -> None:
    """Every folder on `relpath` that is missing, made one level at a time.
    A link on the way raises; so does a missing project folder."""
    parts = _parts(relpath)
    path = root
    if _is_link(os.lstat(path)):
        raise _link_refused(relpath)
    for part in parts:
        path = path / part
        with suppress(FileExistsError):
            os.mkdir(path)
        found = os.lstat(path)
        if _is_link(found):
            raise _link_refused(relpath)
        if not st.S_ISDIR(found.st_mode):
            raise NotADirectoryError(errno.ENOTDIR, "Not a folder", relpath)


@contextmanager
def create_file(root: Path, relpath: str) -> Iterator[BinaryIO]:
    """A new regular file, opened for writing (Pass 5 import). Made new
    ("x"): it never replaces anything, a link included."""
    with open(_target(root, relpath), "xb") as handle:
        yield handle


def make_folder(root: Path, relpath: str) -> os.stat_result:
    """One new folder (Pass 5 import), and its stat (the caller can keep
    `st_dev` and `st_ino` to see later whether the folder was replaced).
    Raises FileExistsError when anything (a link included) is at the
    name."""
    path = _target(root, relpath)
    os.mkdir(path)
    return os.lstat(path)


def unlink(root: Path, relpath: str) -> None:
    """Remove the name. A link or a junction at the name is removed itself;
    its target is never touched."""
    os.unlink(_target(root, relpath))


def rmdir(root: Path, relpath: str) -> None:
    os.rmdir(_target(root, relpath))


def rmtree(root: Path, relpath: str) -> None:
    """A folder and everything in it. shutil refuses a link or a junction
    at the top, and removes one below it as a link, never entering it."""
    shutil.rmtree(_target(root, relpath))


def rename(root: Path, old: str, new: str) -> None:
    """Move `old` onto `new` with `replace_with_retry`. A link at `old`
    moves as a link; nothing is followed."""
    replace_with_retry(_target(root, old), _target(root, new))
