"""The store's file layer on Windows (copilot-local design §11): path-based
access, the refusal of a link or a junction, and the retry of `os.replace`
while another program holds the target open."""

from __future__ import annotations

import os
import stat
import threading
import time
from pathlib import Path

import pytest

from wocai.store import confined
from tests.junctions import make_junction
from wocai.store.paths import PathError


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / "files").mkdir(parents=True)
    return project


def test_write_and_read_round_trip(root: Path) -> None:
    confined.ensure_folder(root, "files/a b")
    confined.write_text(root, "files/a b/ţ.md", "x")
    assert confined.read_text(root, "files/a b/ţ.md") == "x"
    assert sorted(os.listdir(root / "files" / "a b")) == ["ţ.md"]


@pytest.mark.parametrize("relpath", ["..\\x", "../x"])
def test_dotdot_refused(root: Path, relpath: str) -> None:
    with pytest.raises(PathError) as exc:
        confined.write_text(root, relpath, "x")
    assert exc.value.code == "invalid_name"
    assert not (root.parent / "x").exists()


def test_absolute_refused(root: Path) -> None:
    with pytest.raises(PathError) as exc:
        confined.write_text(root, "/x", "x")
    assert exc.value.code == "path_outside_project"


def test_drive_letter_refused(root: Path) -> None:
    with pytest.raises(PathError) as exc:
        confined.write_text(root, "C:/x", "x")
    assert exc.value.code == "invalid_name"


def test_junction_refused(tmp_path: Path, root: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    make_junction(root / "files" / "j", outside)
    with pytest.raises(PathError) as exc:
        confined.write_text(root, "files/j/x.md", "x")
    assert exc.value.code == "path_outside_project"
    assert "files/j/x.md" in exc.value.message
    assert list(outside.iterdir()) == []


def test_a_junction_is_a_link_and_never_entered(tmp_path: Path, root: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("secret", encoding="utf-8")
    make_junction(root / "files" / "j", outside)
    assert confined.kind(root, "files/j") == "link"
    assert not confined.is_dir(root, "files/j")
    assert confined.listdir(root, "files") == [("j", "link")]
    assert confined.walk(root, "files") == [("files/j", "link")]
    with pytest.raises(PathError):
        confined.read_text(root, "files/j/secret.md")
    with pytest.raises(PathError):
        confined.write_text(root, "files/j", "x")
    confined.unlink(root, "files/j")
    assert not os.path.lexists(root / "files" / "j")
    assert (outside / "secret.md").read_text(encoding="utf-8") == "secret"


def test_a_junction_at_the_root_is_refused(tmp_path: Path, root: Path) -> None:
    linked = tmp_path / "linked"
    make_junction(linked, root)
    assert not confined.folder_exists(linked)
    with pytest.raises(PathError):
        confined.write_text(linked, "files/x.md", "x")
    assert list((root / "files").iterdir()) == []


def _with_reparse_tag(monkeypatch: pytest.MonkeyPatch, marked: set[Path], tag: int) -> None:
    """`os.lstat` of each path in `marked` reports a reparse point with
    `tag`, as Windows does for a OneDrive placeholder, a deduplicated file
    or an app execution alias. Such a file cannot be made in a test."""
    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        found = real_lstat(path, *args, **kwargs)
        if Path(path) not in marked:
            return found
        # Only the fields that the sequence does not hold: Python 3.14 refuses
        # a value in both.
        positional = os.stat_result.__match_args__
        extra = {name: getattr(found, name) for name in dir(found) if name.startswith("st_") and name not in positional}
        extra["st_file_attributes"] = found.st_file_attributes | stat.FILE_ATTRIBUTE_REPARSE_POINT
        extra["st_reparse_tag"] = tag
        return os.stat_result(tuple(found)[:10], extra)

    monkeypatch.setattr(os, "lstat", lstat)


@pytest.mark.parametrize(
    "tag",
    [0x9000001A, 0x80000013, 0x8000001B],
    ids=["onedrive placeholder", "deduplicated file", "app execution alias"],
)
def test_a_reparse_point_that_is_no_name_surrogate_is_not_refused(
    root: Path, monkeypatch: pytest.MonkeyPatch, tag: int
) -> None:
    (root / "files" / "cloud").mkdir()
    (root / "files" / "cloud" / "a.md").write_text("in the cloud", encoding="utf-8")
    _with_reparse_tag(monkeypatch, {root / "files" / "cloud", root / "files" / "cloud" / "a.md"}, tag)
    assert confined.kind(root, "files/cloud") == "dir"
    assert confined.kind(root, "files/cloud/a.md") == "file"
    assert confined.read_text(root, "files/cloud/a.md") == "in the cloud"
    confined.write_text(root, "files/cloud/b.md", "new")
    assert (root / "files" / "cloud" / "b.md").read_text(encoding="utf-8") == "new"


def test_a_name_surrogate_tag_is_refused(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """IO_REPARSE_TAG_SYMLINK (0xA000000C) on a folder: refused like a
    junction (0xA0000003, the junction tests above)."""
    (root / "files" / "linked").mkdir()
    _with_reparse_tag(monkeypatch, {root / "files" / "linked"}, 0xA000000C)
    assert confined.kind(root, "files/linked") == "link"
    with pytest.raises(PathError) as exc:
        confined.write_text(root, "files/linked/x.md", "x")
    assert exc.value.code == "path_outside_project"


def test_replace_retries_while_held(tmp_path: Path) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"new")
    dst.write_bytes(b"old")
    opened = threading.Event()

    def hold() -> None:
        with open(dst, "rb"):
            opened.set()
            time.sleep(0.2)

    holder = threading.Thread(target=hold)
    holder.start()
    opened.wait()
    try:
        confined.replace_with_retry(src, dst)
    finally:
        holder.join()
    assert dst.read_bytes() == b"new"
    assert not src.exists()


def test_rename_retries_while_a_file_in_the_folder_is_held(tmp_path: Path) -> None:
    src = tmp_path / "staging"
    dst = tmp_path / "project"
    src.mkdir()
    (src / "a.txt").write_bytes(b"held")
    opened = threading.Event()

    def hold() -> None:
        with open(src / "a.txt", "rb"):
            opened.set()
            time.sleep(0.2)

    holder = threading.Thread(target=hold)
    holder.start()
    opened.wait()
    try:
        with pytest.raises(PermissionError):
            os.rename(src, dst)  # Windows refuses the move while the file is open
        confined.rename_with_retry(src, dst)
    finally:
        holder.join()
    assert (dst / "a.txt").read_bytes() == b"held"
    assert not src.exists()


def test_rename_never_replaces_and_does_not_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "a.txt"
    dst = tmp_path / "b.txt"
    src.write_bytes(b"a")
    dst.write_bytes(b"b")
    waits: list[float] = []
    monkeypatch.setattr(time, "sleep", waits.append)
    with pytest.raises(FileExistsError):
        confined.rename_with_retry(src, dst)
    assert waits == []
    assert dst.read_bytes() == b"b" and src.read_bytes() == b"a"


def test_replace_gives_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_bytes(b"new")
    tries: list[int] = []

    def refuse(_src: object, _dst: object) -> None:
        tries.append(1)
        raise PermissionError(13, "held by another program")

    monkeypatch.setattr(os, "replace", refuse)
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    with pytest.raises(PermissionError, match="held by another program"):
        confined.replace_with_retry(src, dst)
    assert len(tries) == 10


def test_replace_does_not_retry_other_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    def missing(_src: object, _dst: object) -> None:
        tries.append(1)
        raise FileNotFoundError(2, "gone")

    monkeypatch.setattr(os, "replace", missing)
    with pytest.raises(FileNotFoundError):
        confined.replace_with_retry(tmp_path / "a", tmp_path / "b")
    assert len(tries) == 1


def test_a_write_leaves_no_temp_file(root: Path) -> None:
    confined.write_text(root, "files/a.md", "one")
    confined.write_text(root, "files/a.md", "two")
    assert os.listdir(root / "files") == ["a.md"]
    assert confined.read_text(root, "files/a.md") == "two"


def test_write_stream_new_takes_the_next_free_name(root: Path) -> None:
    (root / "files" / "a.md").write_bytes(b"first")
    (root / "files" / "b.md").write_bytes(b"taken")
    with (root / "files" / "a.md").open("rb") as handle:
        name, size, _digest = confined.write_stream_new(
            root,
            "files",
            iter(["a.md", "b.md", "c.md"]),
            handle,
            max_bytes=100,
            too_large=lambda size: PathError("file_too_large", str(size)),
        )
    assert (name, size) == ("c.md", 5)
    assert (root / "files" / "b.md").read_bytes() == b"taken"
    assert sorted(os.listdir(root / "files")) == ["a.md", "b.md", "c.md"]
