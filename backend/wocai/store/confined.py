"""Confined disk access: every store read and write of a project path.

A check by name followed by an open by name is a race (security C1, Phase
8B final review). Scripts in the worker change the project folders while
the store reads and writes them, so a script can put a symlink on a path
after the store checked the path and before the store opens it. Then the
open follows the link out of the project — to `/data/config`, for example.

The functions here never open a project path by name. They open the
project folder as a folder descriptor and open each component relative to
the descriptor of the folder before it, with O_NOFOLLOW. A symlink at any
component fails closed with `PathError("path_outside_project")`. A write
creates its temp file in the verified parent folder and renames it onto
the name relative to the same descriptor. Deletes, renames and new folders
also work relative to a verified parent descriptor.

Linux only (O_NOFOLLOW and `dir_fd`): the store runs in the container.
"""

from __future__ import annotations

import errno
import hashlib
import os
import shutil
import stat as st
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import BinaryIO, Callable, Iterable, Iterator, Literal

from wocai.store.paths import PathError, normalize_relpath, validate_segment
from wocai.store.sizes import size_text

Kind = Literal["file", "dir", "link", "other"]

_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# O_NONBLOCK: a FIFO that a script puts at a name must not block the open
# (and the event loop). The fstat check below then refuses it.
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_APPEND = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
_CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
_PATH_MAX = os.pathconf("/", "PC_PATH_MAX")
_FILE_MODE = 0o644
_NO_HARD_LINK = frozenset({errno.EPERM, errno.EXDEV, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EMLINK})
"""The errors of `link` from a file system that cannot make a hard link
here (a FUSE or network mount, a different device, too many links)."""
_DIR_MODE = 0o755


def _link_refused(relpath: str) -> PathError:
    return PathError(
        "path_outside_project",
        f"{relpath!r} goes through a symbolic link; the project store does not follow links",
    )


def _is_link(dir_fd: int | None, name: str) -> bool:
    try:
        return st.S_ISLNK(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode)
    except OSError:
        return False


def _open_at(dir_fd: int | None, name: str, flags: int, relpath: str) -> int:
    """`os.open` of one component. A link there is refused by name: Linux
    gives ELOOP for O_NOFOLLOW, but ENOTDIR first when O_DIRECTORY is set."""
    try:
        return os.open(name, flags, _FILE_MODE, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR) and _is_link(dir_fd, name):
            raise _link_refused(relpath) from None
        raise


def _open_folder(root: Path, parts: tuple[str, ...], relpath: str) -> int:
    """A descriptor of the folder `root/parts…`. The caller closes it."""
    fd = _open_at(None, os.fspath(root), _DIR, relpath)
    try:
        for part in parts:
            child = _open_at(fd, part, _DIR, relpath)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def _parts(root: Path, relpath: str) -> tuple[str, ...]:
    """The checked components of `relpath`. A path whose full length is
    over the system limit is refused like an open by name refuses it:
    descriptors would accept it, but the watcher, the worker and an editor
    open files by name and could not reach it."""
    parts = normalize_relpath(relpath).parts
    if len(os.fspath(root)) + 1 + len(relpath) >= _PATH_MAX:
        raise OSError(errno.ENAMETOOLONG, "The path is longer than the system allows", relpath)
    return parts


@contextmanager
def _parent(root: Path, relpath: str) -> Iterator[tuple[int, str]]:
    """The verified descriptor of the folder that holds `relpath`, and the
    last component's name."""
    parts = _parts(root, relpath)
    if not parts:
        raise PathError("invalid_name", "The project folder itself is not a file")
    fd = _open_folder(root, parts[:-1], relpath)
    try:
        yield fd, parts[-1]
    finally:
        os.close(fd)


def _kind(mode: int) -> Kind:
    if st.S_ISLNK(mode):
        return "link"
    if st.S_ISDIR(mode):
        return "dir"
    if st.S_ISREG(mode):
        return "file"
    return "other"


# -- questions ---------------------------------------------------------


def lstat(root: Path, relpath: str) -> os.stat_result | None:
    """What is at `relpath`, never through a link; None when nothing is.
    A link at the last component is reported (as a link), not followed. A
    link before it raises."""
    try:
        if not _parts(root, relpath):
            return os.stat(root, follow_symlinks=False)
        with _parent(root, relpath) as (fd, name):
            return os.stat(name, dir_fd=fd, follow_symlinks=False)
    except (FileNotFoundError, NotADirectoryError):
        return None


def kind(root: Path, relpath: str) -> Kind | None:
    found = lstat(root, relpath)
    return None if found is None else _kind(found.st_mode)


def is_file(root: Path, relpath: str) -> bool:
    """A regular file. A link is not a file here, whatever it points at."""
    return kind(root, relpath) == "file"


def is_dir(root: Path, relpath: str) -> bool:
    """A real folder. A link is not a folder here, whatever it points at."""
    return kind(root, relpath) == "dir"


def exists(root: Path, relpath: str) -> bool:
    """Anything at the name, a link included."""
    return kind(root, relpath) is not None


def folder_exists(path: Path) -> bool:
    """A real folder at an absolute path the app owns (a project folder in
    the projects root). A link there is not a project."""
    try:
        return st.S_ISDIR(os.stat(path, follow_symlinks=False).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def listdir(root: Path, relpath: str) -> list[tuple[str, Kind]]:
    """A folder's direct children, sorted by name, each with its kind. A
    link is listed as a link and never entered."""
    fd = _open_folder(root, _parts(root, relpath), relpath)
    try:
        return _scan(fd)
    finally:
        os.close(fd)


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
    fd = _open_folder(root, _parts(root, relpath), relpath)
    found: list[tuple[str, Kind, os.stat_result]] = []
    try:
        with os.scandir(fd) as entries:
            looked = 0
            for entry in entries:
                looked += 1
                if looked > examine:
                    return sorted(found, key=lambda item: item[0]), True
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # gone between the listing and the stat
                what = _kind(info.st_mode)
                if not keep(entry.name, what):
                    continue
                if len(found) == limit:
                    return sorted(found, key=lambda item: item[0]), True
                found.append((entry.name, what, info))
    finally:
        os.close(fd)
    return sorted(found, key=lambda item: item[0]), False


def count_capped(
    root: Path, relpath: str, *, limit: int, examine: int, keep: Callable[[str, Kind], bool]
) -> int:
    """How many direct children of a folder pass `keep(name, kind)`, counted
    up to `limit` and no further, and from the first `examine` children
    only: a folder of a million files, or of a million hidden names, costs a
    fixed number of steps."""
    fd = _open_folder(root, _parts(root, relpath), relpath)
    count = 0
    looked = 0
    try:
        with os.scandir(fd) as entries:
            for entry in entries:
                looked += 1
                if looked > examine:
                    break
                try:
                    what = _kind(entry.stat(follow_symlinks=False).st_mode)
                except FileNotFoundError:
                    continue  # gone between the listing and the stat
                if keep(entry.name, what):
                    count += 1
                    if count == limit:
                        break
    finally:
        os.close(fd)
    return count


def _scan_stat(fd: int) -> list[tuple[str, Kind, os.stat_result]]:
    found: list[tuple[str, Kind, os.stat_result]] = []
    with os.scandir(fd) as entries:
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue  # gone between the listing and the stat
            found.append((entry.name, _kind(info.st_mode), info))
    return sorted(found, key=lambda item: item[0])


def _scan(fd: int) -> list[tuple[str, Kind]]:
    return [(name, what) for name, what, _ in _scan_stat(fd)]


def files_capped(
    root: Path, relpath: str, *, skip: Callable[[str], bool], limit: int
) -> tuple[list[str], bool]:
    """The names of the regular files directly in a folder, less the names
    for which `skip` is true,
    at most `limit` of them, sorted; the flag says there are more. The
    scan stops at the first file past the limit, so a folder of a million
    files costs `limit` entries, not a million: which ones are named then
    depends on the folder's own order."""
    fd = _open_folder(root, _parts(root, relpath), relpath)
    found: list[str] = []
    try:
        with os.scandir(fd) as entries:
            for entry in entries:
                try:
                    if _kind(entry.stat(follow_symlinks=False).st_mode) != "file":
                        continue
                except FileNotFoundError:
                    continue  # gone between the listing and the stat
                if skip(entry.name):
                    continue
                if len(found) == limit:
                    return sorted(found), True
                found.append(entry.name)
    finally:
        os.close(fd)
    return sorted(found), False


def walk(root: Path, relpath: str) -> list[tuple[str, Kind]]:
    """Every entry below `relpath`, project-relative, parents before their
    children. A link is listed and never entered. A folder that turns into
    a link or goes away during the walk is listed and not entered."""
    top = normalize_relpath(relpath).as_posix()
    fd = _open_folder(root, _parts(root, relpath), relpath)
    found: list[tuple[str, Kind]] = []
    try:
        _walk_fd(fd, top, found)
    finally:
        os.close(fd)
    return found


def _walk_fd(fd: int, prefix: str, found: list[tuple[str, Kind]]) -> None:
    for name, what in _scan(fd):
        rel = name if prefix == "." else f"{prefix}/{name}"
        found.append((rel, what))
        if what != "dir":
            continue
        try:
            child = _open_at(fd, name, _DIR, rel)
        except (PathError, FileNotFoundError, NotADirectoryError):
            continue
        try:
            _walk_fd(child, rel, found)
        finally:
            os.close(child)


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
    entries. A link is never entered; a folder that turns into a link or
    goes away during the walk is not entered."""
    top = normalize_relpath(relpath).as_posix()
    fd = _open_folder(root, _parts(root, relpath), relpath)
    found: list[str] = []
    try:
        more = _walk_capped(fd, top, found, limit, skip)
    finally:
        os.close(fd)
    return sorted(found), more


def _walk_capped(
    fd: int, prefix: str, found: list[str], limit: int, skip: Callable[[str], bool]
) -> bool:
    for name, what in _scan(fd):
        rel = name if prefix == "." else f"{prefix}/{name}"
        if skip(rel):
            continue
        if what == "file":
            if len(found) == limit:
                return True
            found.append(rel)
        elif what == "dir":
            try:
                child = _open_at(fd, name, _DIR, rel)
            except (PathError, FileNotFoundError, NotADirectoryError):
                continue
            try:
                if _walk_capped(child, rel, found, limit, skip):
                    return True
            finally:
                os.close(child)
    return False


# -- reads -------------------------------------------------------------


@contextmanager
def open_file(root: Path, relpath: str) -> Iterator[BinaryIO]:
    """A regular file opened for reading. A link at any component raises
    PathError("path_outside_project"); anything but a regular file at the
    name (a folder, a FIFO, a device) raises PathError("not_found")."""
    with _parent(root, relpath) as (dir_fd, name):
        fd = _open_at(dir_fd, name, _READ, relpath)
    try:
        if not st.S_ISREG(os.fstat(fd).st_mode):
            raise PathError("not_found", f"{relpath!r} is not a file in this project")
        os.set_blocking(fd, True)
        handle = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        yield handle


def read_bytes(root: Path, relpath: str) -> bytes:
    with open_file(root, relpath) as handle:
        return handle.read()


def read_text(root: Path, relpath: str) -> str:
    return read_bytes(root, relpath).decode("utf-8")


# -- writes ------------------------------------------------------------


def _refuse_link(dir_fd: int, name: str, relpath: str) -> None:
    if _is_link(dir_fd, name):
        raise _link_refused(relpath)


def _create_exclusive(dir_fd: int, name: str, relpath: str) -> int:
    """O_EXCL | O_NOFOLLOW: never writes through something already there.
    A leftover temp file (a crash, or a name a script put there) is
    removed once — `unlink` removes a link itself, never its target."""
    try:
        return _open_at(dir_fd, name, _CREATE, relpath)
    except FileExistsError:
        os.unlink(name, dir_fd=dir_fd)
        return _open_at(dir_fd, name, _CREATE, relpath)


def temp_name_for(name: str) -> str:
    """The temp file of a write at `name`, in the same folder: a name of one
    fixed length, from a hash of `name`, so a final name can use the whole
    path segment (255 characters) and a leftover temp file of a crash is the
    one the next write at the same name replaces."""
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
    return f".wocai-{digest}.tmp"


def write_bytes(root: Path, relpath: str, data: bytes, *, tmp_name: str | None = None) -> None:
    """A whole-file write: a temp file in the verified parent folder, fsync,
    then a rename onto the name, both relative to the parent descriptor. A
    link at the name is refused, not replaced. `tmp_name` defaults to
    `temp_name_for(name)`, a name the watcher skips."""
    with _parent(root, relpath) as (dir_fd, name):
        _refuse_link(dir_fd, name, relpath)
        tmp = tmp_name or temp_name_for(name)
        fd = _create_exclusive(dir_fd, tmp, relpath)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            with suppress(OSError):
                os.unlink(tmp, dir_fd=dir_fd)
            raise


def _stream_to_temp(
    dir_fd: int,
    tmp: str,
    relpath: str,
    source: BinaryIO,
    *,
    max_bytes: int,
    too_large: Callable[[int], PathError],
    block: int,
) -> tuple[int, str, tuple[int, int]]:
    """`source` into the new temp file `tmp`, in blocks of `block` bytes,
    with fsync. The read stops at `max_bytes` plus one byte (SPEC §11):
    more than `max_bytes` raises `too_large(bytes read)`. The caller
    removes the temp file when this raises. Gives the bytes written, their
    sha256 and the (device, inode) of the temp file, from its descriptor."""
    fd = _create_exclusive(dir_fd, tmp, relpath)
    digest = hashlib.sha256()
    size = 0
    with os.fdopen(fd, "wb") as handle:
        while chunk := source.read(min(block, max_bytes + 1 - size)):
            size += len(chunk)
            if size > max_bytes:
                raise too_large(size)
            digest.update(chunk)
            handle.write(chunk)
        handle.flush()
        os.fsync(handle.fileno())
        made = os.fstat(handle.fileno())
    return size, digest.hexdigest(), (made.st_dev, made.st_ino)


def write_stream(
    root: Path, relpath: str, source: BinaryIO, *, max_bytes: int, block: int = 1_048_576
) -> tuple[int, str]:
    """A whole-file write from `source`, as `write_bytes` does it (a temp
    file in the verified parent folder, fsync, a rename; a link at the name
    is refused), but in blocks of `block` bytes: a large file is never held
    in memory. More than `max_bytes` raises PathError("copy_too_large") and
    removes the temp file. Gives the bytes written and their sha256."""

    def too_large(_size: int) -> PathError:
        return PathError(
            "copy_too_large",
            f"{relpath} is more than {size_text(max_bytes)}, the limit for "
            "this copy. Nothing was written at this name.",
        )

    with _parent(root, relpath) as (dir_fd, name):
        _refuse_link(dir_fd, name, relpath)
        tmp = temp_name_for(name)
        try:
            size, digest, _made = _stream_to_temp(
                dir_fd, tmp, relpath, source, max_bytes=max_bytes, too_large=too_large, block=block
            )
            os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            with suppress(OSError):
                os.unlink(tmp, dir_fd=dir_fd)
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
    a hard link from the temp file to the first of `names` that nothing
    holds: `link` never replaces a file or a link, and a name that is taken
    when the link is made (EEXIST) goes on to the next name. `link` takes
    what is at the temp NAME at that time, so the new name must then be the
    same regular file (device and inode) that this function wrote; else the
    new name is removed and `write_conflict` is raised. A file system that
    cannot make a hard link raises `copy_not_supported`. The temp file is
    always removed. Each name is checked as a path segment when its turn
    comes; the first one before the temp file is made. Gives the name, the
    bytes written and their sha256."""
    on_disk = os.fstat(source.fileno()).st_size
    if on_disk > max_bytes:
        raise too_large(on_disk)
    choices = iter(names)

    def next_name() -> str:
        name = next(choices, None)
        if name is None:
            raise PathError("name_conflict", f"No name is free in {folder}/")
        validate_segment(name)  # one name: a link is made in `folder` only
        _parts(root, f"{folder}/{name}")
        return name

    name = next_name()
    fd = _open_folder(root, _parts(root, folder), folder)
    try:
        tmp = temp_name_for(name)
        try:
            size, digest, made = _stream_to_temp(
                fd, tmp, f"{folder}/{name}", source,
                max_bytes=max_bytes, too_large=too_large, block=block,
            )
            while True:
                try:
                    os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                except FileExistsError:
                    name = next_name()
                    continue
                except OSError as exc:
                    if exc.errno not in _NO_HARD_LINK:
                        raise
                    raise PathError(
                        "copy_not_supported",
                        f"The file system of {folder}/ cannot make the copy ({exc.strerror}). "
                        "Copy the file in VS Code.",
                    ) from None
                _check_linked(fd, name, made, f"{folder}/{name}")
                return name, size, digest
        finally:
            with suppress(OSError):
                os.unlink(tmp, dir_fd=fd)
    finally:
        os.close(fd)


def _check_linked(dir_fd: int, name: str, made: tuple[int, int], relpath: str) -> None:
    """After `link`: the new name must be the regular file that was written
    (`made` is its device and inode). Something put at the temp name after
    the write (a link, another file) is removed from the new name again,
    and the copy is refused."""
    found = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    if st.S_ISREG(found.st_mode) and (found.st_dev, found.st_ino) == made:
        return
    os.unlink(name, dir_fd=dir_fd)
    raise PathError(
        "write_conflict",
        f"{relpath}: the temp file of the copy changed on disk during the copy, "
        "so the copy was removed. Try again.",
    )


def write_text(root: Path, relpath: str, text: str, *, tmp_name: str | None = None) -> None:
    """utf-8; the caller's own line endings are written as they are."""
    write_bytes(root, relpath, text.encode("utf-8"), tmp_name=tmp_name)


def append_bytes(root: Path, relpath: str, data: bytes) -> None:
    """Append to a regular file, creating it when it is not there."""
    with _parent(root, relpath) as (dir_fd, name):
        fd = _open_at(dir_fd, name, _APPEND, relpath)
    try:
        if not st.S_ISREG(os.fstat(fd).st_mode):
            raise PathError("not_found", f"{relpath!r} is not a file in this project")
        os.set_blocking(fd, True)
        handle = os.fdopen(fd, "ab")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        handle.write(data)


def mkdir(root: Path, relpath: str) -> None:
    """One new folder; its parent must exist. Raises FileExistsError when
    anything (a link included) is at the name."""
    with _parent(root, relpath) as (dir_fd, name):
        os.mkdir(name, _DIR_MODE, dir_fd=dir_fd)


def ensure_folder(root: Path, relpath: str) -> None:
    """Every folder on `relpath` that is missing, made one level at a time
    relative to the verified folder before it. A link on the way raises."""
    fd = _open_at(None, os.fspath(root), _DIR, relpath)
    try:
        for part in _parts(root, relpath):
            with suppress(FileExistsError):
                os.mkdir(part, _DIR_MODE, dir_fd=fd)
            child = _open_at(fd, part, _DIR, relpath)
            os.close(fd)
            fd = child
    finally:
        os.close(fd)


@contextmanager
def create_file(root: Path, relpath: str) -> Iterator[BinaryIO]:
    """A new regular file, opened for writing in the verified parent folder
    (Pass 5 import). O_EXCL | O_NOFOLLOW: it never replaces anything and
    never writes through a link. The mode is 0644 from `fchmod`, not from
    the umask or the caller."""
    with _parent(root, relpath) as (dir_fd, name):
        fd = _open_at(dir_fd, name, _CREATE, relpath)
    try:
        os.fchmod(fd, _FILE_MODE)
        handle = os.fdopen(fd, "wb")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        yield handle


def make_folder(root: Path, relpath: str) -> os.stat_result:
    """One new folder in the verified parent folder, with the mode 0755 from
    `fchmod` (Pass 5 import), and its stat from the same descriptor (the
    caller can keep `st_dev` and `st_ino` to see later whether the folder
    was replaced). Raises FileExistsError when anything (a link included)
    is at the name."""
    with _parent(root, relpath) as (dir_fd, name):
        os.mkdir(name, _DIR_MODE, dir_fd=dir_fd)
        fd = _open_at(dir_fd, name, _DIR, relpath)
    try:
        os.fchmod(fd, _DIR_MODE)
        return os.fstat(fd)
    finally:
        os.close(fd)


def unlink(root: Path, relpath: str) -> None:
    """Remove the name. A link at the name is removed itself; its target
    is never touched."""
    with _parent(root, relpath) as (dir_fd, name):
        os.unlink(name, dir_fd=dir_fd)


def rmdir(root: Path, relpath: str) -> None:
    with _parent(root, relpath) as (dir_fd, name):
        os.rmdir(name, dir_fd=dir_fd)


def rmtree(root: Path, relpath: str) -> None:
    """A folder and everything in it. shutil's descriptor-based walk never
    follows a link and refuses a link at the top."""
    with _parent(root, relpath) as (dir_fd, name):
        shutil.rmtree(name, dir_fd=dir_fd)


def rename(root: Path, old: str, new: str) -> None:
    """Move `old` onto `new`, both relative to verified parent descriptors.
    A link at `old` moves as a link; nothing is followed."""
    with _parent(root, old) as (old_fd, old_name), _parent(root, new) as (new_fd, new_name):
        os.replace(old_name, new_name, src_dir_fd=old_fd, dst_dir_fd=new_fd)
