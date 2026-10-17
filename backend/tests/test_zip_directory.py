"""The zip directory is read, and its limits are checked, before `ZipFile()`
opens the zip (Pass 5, security M1)."""

from __future__ import annotations

import io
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


@pytest.mark.parametrize("data", [b"hello", b"", b"PK\x05\x06", ORDINARY[:-10]])
def test_a_file_that_is_not_a_zip_is_refused(data):
    with pytest.raises(PathError) as exc:
        read_zip_directory(io.BytesIO(data))
    assert exc.value.code == "import_refused" and "not a zip file" in exc.value.message


def test_a_record_signature_in_the_comment_does_not_hide_the_real_record():
    fake = FAKE_RECORD
    data = with_eocd(ORDINARY, comment=b"x" + fake)
    assert read_zip_directory(io.BytesIO(data)).entries == 2


def test_a_record_signature_in_the_comment_does_not_count_as_a_record():
    fake = FAKE_RECORD
    data = with_eocd(ORDINARY, entries=10_001, comment=b"x" + fake)
    assert "10,001 entries" in refusal(data).message


def test_a_record_whose_comment_does_not_reach_the_end_is_not_a_record():
    assert "not a zip file" in refusal(ORDINARY + b"trailing bytes").message


def test_a_directory_that_points_outside_the_file_is_refused():
    assert "outside the file" in refusal(with_eocd(ORDINARY, offset=len(ORDINARY))).message
    assert "outside the file" in refusal(with_eocd(ORDINARY, size=len(ORDINARY))).message


def test_a_count_that_the_directory_does_not_match_is_refused():
    three = make_zip([ZipSpec("demo/a", b"a"), ZipSpec("demo/b", b"b")])
    error = refusal(with_eocd(three, entries=1))
    assert "says 1 entries, but its directory holds 3" in error.message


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
