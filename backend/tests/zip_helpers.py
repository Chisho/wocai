"""Build zips for the import tests (Pass 5), also hostile ones. `make_zip` makes
an ordinary zip in memory; `patch_bytes` and `with_eocd` then change bytes of
it, so a test can lie in the end-of-central-directory record or fake a zip64
record. The helpers keep the layout of a zip that `zipfile` writes: local
entries, the central directory, the end record with no comment."""

from __future__ import annotations

import io
import json
import struct
import zipfile
from dataclasses import dataclass

from wocai.store import transfer_format

DEFAULT_MANIFEST: dict = {
    "format": transfer_format.EXPORT_FORMAT,
    "version": transfer_format.EXPORT_VERSION,
    "project": "demo",
    "exported_at": "2026-10-17T12:00:00Z",
    "app": "0.1.0",
}
"""A valid manifest (see `ExportManifest`) for the project `demo`."""

_STAMP = (2026, 10, 17, 12, 0, 0)
_EOCD_SIGNATURE = b"PK\x05\x06"
_EOCD = struct.Struct("<4s4H2LH")
_LOCATOR = struct.Struct("<4sLQL")
_ZIP64 = struct.Struct("<4sQ2H2L4Q")


@dataclass(frozen=True)
class ZipSpec:
    """One entry. `name` is the full name in the zip, for example
    `demo/canvas.json`; a name that ends in `/` makes a folder entry. `mode`
    is the Unix mode (the high 16 bits of the external attributes; the default
    is a regular file, 0644). `flag_bits` are set in the entry, in the local
    header and in the central directory (for example 0x1 for "encrypted"). `method` is the compression."""

    name: str
    data: bytes = b""
    mode: int = 0o100644
    flag_bits: int = 0
    method: int = zipfile.ZIP_DEFLATED


def make_zip(specs: list[ZipSpec], *, manifest: dict | None = DEFAULT_MANIFEST) -> bytes:
    """A zip of `specs`, in order. When `manifest` is not None its JSON is the
    first entry, `wocai-export.json`; pass None for a zip with no manifest."""
    out = io.BytesIO()
    flags: list[tuple[zipfile.ZipInfo, int]] = []
    with zipfile.ZipFile(out, "w") as zf:
        if manifest is not None:
            info = zipfile.ZipInfo(transfer_format.EXPORT_MANIFEST, _STAMP)
            info.external_attr = 0o100644 << 16
            zf.writestr(info, json.dumps(manifest), zipfile.ZIP_DEFLATED)
            flags.append((info, 0))
        for spec in specs:
            info = zipfile.ZipInfo(spec.name, _STAMP)
            info.external_attr = spec.mode << 16
            zf.writestr(info, spec.data, spec.method)
            flags.append((info, spec.flag_bits))
    return _set_flag_bits(out.getvalue(), flags)


def _set_flag_bits(data: bytes, flags: list[tuple[zipfile.ZipInfo, int]]) -> bytes:
    """`zipfile` resets the flag bits of an entry when it writes it. Put the
    wanted bits into the local header and the central directory afterwards."""
    patched = bytearray(data)
    at = patched.rfind(_EOCD_SIGNATURE)
    central = _EOCD.unpack_from(patched, at)[6]
    for info, bits in flags:
        local = info.header_offset
        patched[local + 6 : local + 8] = struct.pack("<H", struct.unpack_from("<H", patched, local + 6)[0] | bits)
        name, extra, comment = struct.unpack_from("<3H", patched, central + 28)
        patched[central + 8 : central + 10] = struct.pack("<H", struct.unpack_from("<H", patched, central + 8)[0] | bits)
        central += 46 + name + extra + comment
    return bytes(patched)


def patch_bytes(data: bytes, old: bytes, new: bytes) -> bytes:
    """Replace every place of `old` in `data` with `new`. Both have the same
    length, so no offset in the zip moves. Raises ValueError when the lengths
    differ or `old` is not in `data` (a patch that changes nothing is a test
    bug)."""
    if len(old) != len(new):
        raise ValueError(f"patch_bytes: {len(old)} bytes cannot take {len(new)} bytes")
    if old not in data:
        raise ValueError(f"patch_bytes: {old!r} is not in the data")
    return data.replace(old, new)


def with_eocd(
    data: bytes,
    *,
    entries: int | None = None,
    size: int | None = None,
    offset: int | None = None,
    disk: int | None = None,
    disk_entries: int | None = None,
    comment: bytes | None = None,
    zip64: bool = False,
) -> bytes:
    """`data` (a zip made by `make_zip`, no comment) with the end record
    changed. `entries` sets the entry count (this disk and total; `disk_entries`
    sets "on this disk" alone), `size` and `offset` the directory size and
    offset, `disk` the number of this disk, `comment` the comment. A field left
    at None keeps its value. With `zip64=True` the values go to a zip64 record
    and its locator (put in front of the end record), and the end record shows
    0xFFFF and 0xFFFFFFFF."""
    at = data.rfind(_EOCD_SIGNATURE)
    _, this_disk, directory_disk, here, total, dir_size, dir_offset, _ = _EOCD.unpack_from(data, at)
    if entries is not None:
        here = total = entries
    if disk_entries is not None:
        here = disk_entries
    if disk is not None:
        this_disk = disk
    if size is not None:
        dir_size = size
    if offset is not None:
        dir_offset = offset
    tail = comment or b""
    front = data[:at]
    if zip64:
        front += _ZIP64.pack(
            b"PK\x06\x06", _ZIP64.size - 12, 45, 45, this_disk, directory_disk, here, total, dir_size, dir_offset
        )
        front += _LOCATOR.pack(b"PK\x06\x07", 0, at, 1)
        this_disk = directory_disk = here = total = 0xFFFF
        dir_size = dir_offset = 0xFFFFFFFF
    record = _EOCD.pack(_EOCD_SIGNATURE, this_disk, directory_disk, here, total, dir_size, dir_offset, len(tail))
    return front + record + tail
