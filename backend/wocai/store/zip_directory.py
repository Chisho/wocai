"""The zip directory, read before a zip is opened (Pass 5, security M1).

`zipfile.ZipFile()` parses the whole central directory into memory before any
check can run, so an upload of 264 MiB of tiny entries could hold millions of
entries. `read_zip_directory` reads the end-of-central-directory record (and
the zip64 locator and record) by hand, refuses a directory that is too big,
and counts the directory entries itself. The caller opens the zip only after
this function returns. It reads from the handle only; no disk access of its
own."""

from __future__ import annotations

import struct
from typing import BinaryIO, NamedTuple

from wocai.store import transfer_format
from wocai.store.paths import PathError

_EOCD_SIGNATURE = b"PK\x05\x06"
_EOCD = struct.Struct("<4s4H2LH")
_LOCATOR_SIGNATURE = b"PK\x06\x07"
_LOCATOR = struct.Struct("<4sLQL")
_ZIP64_SIGNATURE = b"PK\x06\x06"
_ZIP64 = struct.Struct("<4sQ2H2L4Q")
_ENTRY_SIGNATURE = b"PK\x01\x02"
_ENTRY = struct.Struct("<4s6H3L5H2L")
_MAX_COMMENT = 0xFFFF
_PREFIX = "This file is not a Wocai export: "


class ZipDirectory(NamedTuple):
    entries: int
    size: int
    offset: int


def _refused(reason: str) -> PathError:
    return PathError("import_refused", f"{_PREFIX}{reason}")


def _find_eocd(handle: BinaryIO, file_size: int) -> tuple[int, bytes]:
    """The place and the bytes of the end record. The signature can also stand
    in the comment or in file data, so a candidate counts only when its
    comment length reaches the end of the file exactly."""
    tail_size = min(file_size, _EOCD.size + _MAX_COMMENT)
    handle.seek(file_size - tail_size)
    tail = handle.read(tail_size)
    end = len(tail)
    while True:
        at = tail.rfind(_EOCD_SIGNATURE, 0, end)
        if at < 0:
            raise _refused("it is not a zip file.")
        if at + _EOCD.size <= len(tail):
            comment_length = _EOCD.unpack_from(tail, at)[7]
            if at + _EOCD.size + comment_length == len(tail):
                return file_size - tail_size + at, tail[at : at + _EOCD.size]
        end = at + len(_EOCD_SIGNATURE) - 1


def _read_at(handle: BinaryIO, position: int, size: int) -> bytes:
    handle.seek(position)
    return handle.read(size)


def _count_entries(handle: BinaryIO, offset: int, size: int) -> int:
    """Walk the central directory (at most 8 MiB, already checked) and count
    its records. The count in the end record is not trusted: `zipfile` reads
    records until the directory size is used, whatever the count says."""
    data = _read_at(handle, offset, size)
    position = 0
    count = 0
    while position < size:
        if size - position < _ENTRY.size or data[position : position + 4] != _ENTRY_SIGNATURE:
            raise _refused("the zip directory is damaged.")
        name_length, extra_length, comment_length = _ENTRY.unpack_from(data, position)[10:13]
        position += _ENTRY.size + name_length + extra_length + comment_length
        count += 1
    if position != size:
        raise _refused("the zip directory is damaged.")
    return count


def read_zip_directory(handle: BinaryIO) -> ZipDirectory:
    """Read the directory facts of the zip in `handle` and refuse what the
    import will not read: no end record, a spanned archive, more than
    `ZIP_MAX_ENTRIES` entries, a directory over `ZIP_MAX_DIRECTORY_BYTES`, a
    directory outside the file, or a count that the directory does not match.
    Raises PathError("import_refused"). The handle is at position 0 on return."""
    try:
        file_size = handle.seek(0, 2)
        if file_size < _EOCD.size:
            raise _refused("it is not a zip file.")
        eocd_at, eocd = _find_eocd(handle, file_size)
        _, disk, directory_disk, entries_here, entries, size, offset, _ = _EOCD.unpack(eocd)
        boundary = eocd_at
        # Same as zipfile: the locator stands right before the end record and
        # the zip64 record right before the locator; without the record the
        # locator is ignored.
        locator_at = eocd_at - _LOCATOR.size
        record_at = locator_at - _ZIP64.size
        if record_at >= 0:
            locator = _LOCATOR.unpack(_read_at(handle, locator_at, _LOCATOR.size))
            if locator[0] == _LOCATOR_SIGNATURE:
                if locator[1] != 0 or locator[3] > 1:
                    raise _refused("it is a spanned archive.")
                record = _ZIP64.unpack(_read_at(handle, record_at, _ZIP64.size))
                if record[0] == _ZIP64_SIGNATURE:
                    disk, directory_disk, entries_here, entries, size, offset = record[4:10]
                    boundary = record_at
        if disk != 0 or directory_disk != 0 or entries_here != entries:
            raise _refused("it is a spanned archive.")
        if entries > transfer_format.ZIP_MAX_ENTRIES:
            raise _refused(
                f"the zip lists {entries:,} entries; the limit is "
                f"{transfer_format.ZIP_MAX_ENTRIES:,}."
            )
        if size > transfer_format.ZIP_MAX_DIRECTORY_BYTES:
            raise _refused(
                f"the zip directory is {size:,} bytes; the limit is "
                f"{transfer_format.ZIP_MAX_DIRECTORY_BYTES:,} bytes."
            )
        if offset + size > boundary:
            raise _refused("the zip directory points outside the file.")
        # zipfile reads the directory where it must end, at the record:
        # boundary - size, whatever the offset says (data in front of the zip
        # moves the offset). Count the records at the same place.
        counted = _count_entries(handle, boundary - size, size)
        if counted != entries:
            raise _refused(f"the zip says {entries:,} entries, but its directory holds {counted:,}.")
        return ZipDirectory(entries=entries, size=size, offset=offset)
    finally:
        handle.seek(0)
