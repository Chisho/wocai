"""The zip directory is read, and its limits are checked, before `ZipFile()`
opens the zip (Pass 5, security M1)."""

from __future__ import annotations

import io
import struct
import zipfile

import pytest

from tests.transfer_fixtures import demo, exported_demo_zip  # noqa: F401  (pytest fixtures)
from tests.zip_helpers import ZipSpec, make_zip, patch_bytes, with_eocd
from wocai.store import transfer_format
from wocai.store.paths import PathError
from wocai.store.zip_directory import ZipDirectory, read_zip_directory

ORDINARY = make_zip([ZipSpec("demo/canvas.json", b"{}")])
FAKE_RECORD = b"PK\x05\x06" + bytes(16) + (5).to_bytes(2, "little")
"""A record signature with a comment length that does not reach the end."""


def refusal(data: bytes) -> PathError:
    handle = io.BytesIO(data)
    with pytest.raises(PathError) as exc:
        read_zip_directory(handle)
    assert exc.value.code == "import_refused"
    assert exc.value.message.startswith("This file is not a Wocai export: ")
    assert handle.tell() == 0
    return exc.value


def test_the_directory_of_an_ordinary_zip_is_read():
    handle = io.BytesIO(ORDINARY)
    found = read_zip_directory(handle)
    assert found.entries == 2
    assert found.size > 0 and found.offset > 0
    assert handle.tell() == 0
    assert isinstance(found, ZipDirectory)


def test_the_directory_of_a_real_export_is_read(exported_demo_zip):
    found = read_zip_directory(io.BytesIO(exported_demo_zip))
    with zipfile.ZipFile(io.BytesIO(exported_demo_zip)) as zf:
        assert found.entries == len(zf.infolist())


def test_more_than_10000_entries_are_refused_before_the_zip_is_opened():
    error = refusal(with_eocd(ORDINARY, entries=10_001))
    assert "10,001 entries" in error.message and "10,000" in error.message


def test_a_directory_over_8_mib_is_refused():
    error = refusal(with_eocd(ORDINARY, size=8_388_609))
    assert "8,388,609 bytes" in error.message and "8,388,608" in error.message


def test_the_limits_are_read_through_the_module(monkeypatch):
    monkeypatch.setattr(transfer_format, "ZIP_MAX_ENTRIES", 1)
    assert "2 entries" in refusal(ORDINARY).message
    monkeypatch.setattr(transfer_format, "ZIP_MAX_ENTRIES", 10_000)
    monkeypatch.setattr(transfer_format, "ZIP_MAX_DIRECTORY_BYTES", 10)
    assert "bytes; the limit is 10 bytes" in refusal(ORDINARY).message


def test_a_spanned_archive_is_refused():
    assert "spanned archive" in refusal(with_eocd(ORDINARY, disk=1)).message


def test_entries_on_this_disk_that_differ_from_the_total_are_refused():
    assert "spanned archive" in refusal(with_eocd(ORDINARY, disk_entries=1)).message


def test_the_zip64_record_is_read_and_its_count_checked():
    error = refusal(with_eocd(ORDINARY, zip64=True, entries=10_001))
    assert "10,001 entries" in error.message


def test_the_zip64_record_gives_the_real_values():
    zip64 = with_eocd(ORDINARY, zip64=True)
    assert read_zip_directory(io.BytesIO(zip64)) == read_zip_directory(io.BytesIO(ORDINARY))
    assert "8,388,609 bytes" in refusal(with_eocd(ORDINARY, zip64=True, size=8_388_609)).message
    assert "spanned archive" in refusal(with_eocd(ORDINARY, zip64=True, disk=1)).message


def test_a_zip64_locator_for_a_second_disk_is_refused():
    zip64 = with_eocd(ORDINARY, zip64=True)
    locator = zip64.rfind(b"PK\x06\x07")
    spanned = zip64[: locator + 16] + (2).to_bytes(4, "little") + zip64[locator + 20 :]
    assert "spanned archive" in refusal(spanned).message


@pytest.mark.parametrize("data", [b"hello", b"", b"PK\x05\x06"])
def test_a_file_that_is_not_a_zip_is_refused(data):
    with pytest.raises(PathError) as exc:
        read_zip_directory(io.BytesIO(data))
    assert exc.value.code == "import_refused" and "not a zip file" in exc.value.message


def test_a_record_signature_in_the_comment_is_refused():
    # zipfile takes the LAST signature in the window, so this fake is the record
    # it uses; the checker does not take an earlier record instead.
    error = refusal(with_eocd(ORDINARY, comment=b"x" + FAKE_RECORD))
    assert "end record of the zip is not valid" in error.message
    assert "end record of the zip is not valid" in refusal(with_eocd(ORDINARY, entries=10_001, comment=FAKE_RECORD)).message


def test_a_comment_with_no_record_signature_is_read():
    data = with_eocd(ORDINARY, comment=b"a comment of the sender")
    assert read_zip_directory(io.BytesIO(data)).entries == 2


def test_a_record_whose_comment_does_not_reach_the_end_is_refused():
    assert "end record of the zip is not valid" in refusal(ORDINARY + b"trailing bytes").message


def test_an_end_record_cut_short_is_refused():
    assert "end record of the zip is not valid" in refusal(ORDINARY[:-10] + b"PK\x05\x06").message


def directory_bytes(data: bytes) -> bytes:
    found = read_zip_directory(io.BytesIO(data))
    return data[found.offset : found.offset + found.size]


def comment_bypass() -> bytes:
    """A real small record (2 entries) whose comment holds the directory of a
    4-entry zip and a fake record for it. zipfile uses the fake one."""
    big = make_zip([ZipSpec("demo/a", b"a"), ZipSpec("demo/b", b"b"), ZipSpec("demo/c", b"c")])
    big_directory = directory_bytes(big)
    fake = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 4, 4, len(big_directory), 0, 5)
    return with_eocd(ORDINARY, comment=big_directory + fake)


def locator_bypass() -> bytes:
    """A zip64 record far in front of the locator, with the directory of a
    4-entry zip before it. The 1-entry directory that the end record describes
    stands after the record, and the comment of its entry covers the locator.
    zipfile follows the locator to the far record."""
    big = make_zip([ZipSpec("demo/a", b"a"), ZipSpec("demo/b", b"b"), ZipSpec("demo/c", b"c")])
    big_body = big[: big.rfind(b"PK\x05\x06")]
    big_found = read_zip_directory(io.BytesIO(big))
    entry = directory_bytes(make_zip([ZipSpec("demo/x")], manifest=None))
    record_at = len(big_body)
    record = struct.pack(
        "<4sQ2H2L4Q",
        b"PK\x06\x06",
        44 + len(entry),
        45,
        45,
        0,
        0,
        big_found.entries,
        big_found.entries,
        big_found.size,
        big_found.offset,
    )
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, record_at, 1)
    covered = entry[:32] + struct.pack("<H", len(locator)) + entry[34:] + locator
    covered_at = record_at + len(record)
    end = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 1, 1, len(covered), covered_at, 0)
    return big_body + record + covered + end


def test_the_comment_bypass_is_a_real_bypass_of_an_earlier_checker():
    data = comment_bypass()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert len(zf.infolist()) == 4  # what zipfile reads; the real record says 2


def test_the_locator_bypass_is_a_real_bypass_of_an_earlier_checker():
    data = locator_bypass()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert len(zf.infolist()) == 4  # what zipfile reads; the end record says 1


def test_a_fake_record_in_the_comment_is_refused():
    assert "end record of the zip is not valid" in refusal(comment_bypass()).message


def test_a_zip64_record_that_is_not_right_before_the_locator_is_refused():
    assert "zip64 record is not where it must be" in refusal(locator_bypass()).message


def test_a_zip64_locator_with_no_zip64_record_is_refused():
    zip64 = with_eocd(ORDINARY, zip64=True)
    record = zip64.rfind(b"PK\x06\x06")
    broken = zip64[:record] + b"PK\x06\x00" + zip64[record + 4 :]
    assert "zip64 record is not valid" in refusal(broken).message


def test_a_zip64_record_with_extensible_data_is_refused():
    zip64 = with_eocd(ORDINARY, zip64=True)
    record = zip64.rfind(b"PK\x06\x06")
    longer = zip64[: record + 4] + (45).to_bytes(8, "little") + zip64[record + 12 :]
    assert "zip64 record is not valid" in refusal(longer).message


def test_a_zip64_directory_that_does_not_end_at_the_record_is_refused():
    zip64 = with_eocd(ORDINARY, zip64=True, offset=0)
    assert "does not end at the zip64 record" in refusal(zip64).message


def test_a_directory_that_points_outside_the_file_is_refused():
    assert "outside the file" in refusal(with_eocd(ORDINARY, offset=len(ORDINARY))).message
    assert "outside the file" in refusal(with_eocd(ORDINARY, size=len(ORDINARY))).message


def test_a_count_that_the_directory_does_not_match_is_refused():
    three = make_zip([ZipSpec("demo/a", b"a"), ZipSpec("demo/b", b"b")])
    error = refusal(with_eocd(three, entries=1))
    assert "says 1 in its end record, but its directory holds 3" in error.message


def test_a_damaged_directory_is_refused():
    damaged = patch_bytes(ORDINARY, b"PK\x01\x02", b"PK\x01\x00")
    assert "directory is damaged" in refusal(damaged).message


def test_a_zip_with_data_in_front_is_read_where_zipfile_reads_it():
    found = read_zip_directory(io.BytesIO(b"stub" * 8 + ORDINARY))
    assert found.entries == 2


def test_the_helpers_patch_every_place_and_check_the_length():
    assert patch_bytes(b"abcabc", b"b", b"X") == b"aXcaXc"
    with pytest.raises(ValueError):
        patch_bytes(b"abc", b"b", b"XY")
    with pytest.raises(ValueError):
        patch_bytes(b"abc", b"z", b"X")


def test_make_zip_writes_the_modes_the_flags_and_no_manifest_on_request():
    data = make_zip([ZipSpec("demo/x", b"1", mode=0o120777, flag_bits=0x1)], manifest=None)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        (info,) = zf.infolist()
    assert info.filename == "demo/x"
    assert info.external_attr >> 16 == 0o120777
    assert info.flag_bits & 0x1


HOSTILE = {
    "ordinary": ORDINARY,
    "zip64": with_eocd(ORDINARY, zip64=True),
    "comment": with_eocd(ORDINARY, comment=b"a comment of the sender"),
    "data in front": b"stub" * 8 + ORDINARY,
    "count high": with_eocd(ORDINARY, entries=10_001),
    "count low": with_eocd(ORDINARY, entries=1),
    "size high": with_eocd(ORDINARY, size=8_388_609),
    "size wrong": with_eocd(ORDINARY, size=len(ORDINARY)),
    "offset wrong": with_eocd(ORDINARY, offset=len(ORDINARY)),
    "second disk": with_eocd(ORDINARY, disk=1),
    "entries on disk": with_eocd(ORDINARY, disk_entries=1),
    "zip64 count high": with_eocd(ORDINARY, zip64=True, entries=10_001),
    "zip64 second disk": with_eocd(ORDINARY, zip64=True, disk=1),
    "zip64 offset wrong": with_eocd(ORDINARY, zip64=True, offset=0),
    "fake record": with_eocd(ORDINARY, comment=b"x" + FAKE_RECORD),
    "trailing bytes": ORDINARY + b"trailing bytes",
    "damaged directory": patch_bytes(ORDINARY, b"PK\x01\x02", b"PK\x01\x00"),
    "comment bypass": comment_bypass(),
    "locator bypass": locator_bypass(),
}


@pytest.mark.parametrize("name", list(HOSTILE))
def test_the_checker_and_zipfile_read_the_same_directory(name):
    """Either the checker refuses, or zipfile reads exactly the directory the
    checker measured. A third case does not exist: the limits would not hold."""
    data = HOSTILE[name]
    try:
        found = read_zip_directory(io.BytesIO(data))
    except PathError as exc:
        assert exc.code == "import_refused"
        return
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert len(zf.infolist()) == found.entries
    assert zipfile._EndRecData(io.BytesIO(data))[zipfile._ECD_SIZE] == found.size
