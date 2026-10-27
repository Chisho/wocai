import hashlib
from pathlib import Path

import pytest

from tests.junctions import make_junction
from wocai.store.history import BlobStore
from wocai.store.paths import PathError
from wocai.store.tx import Tx

CAP = 1024


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = tmp_path / "demo"
    (project / "history").mkdir(parents=True)
    (project / "files").mkdir()
    return project


def tx(root: Path, capture: bool = True) -> Tx:
    return Tx(root=root, blobs=BlobStore(root), capture=capture, blob_cap=CAP)


def test_a_write_captures_the_old_bytes_as_a_blob_and_records_both_hashes(root):
    (root / "files" / "a.txt").write_bytes(b"old")
    t = tx(root)
    t.write_text("files/a.txt", "new")
    assert (root / "files" / "a.txt").read_text() == "new"
    [op] = t.ops
    assert op.op == "write" and op.path == "files/a.txt"
    assert op.before == sha(b"old") and op.after == sha(b"new") and op.captured
    assert t.blobs.get(op.before) == b"old"


def test_a_write_that_creates_a_file_records_no_before_and_the_parents_it_made(root):
    t = tx(root)
    t.write_text("agents/x/workspace/notes.md", "hi")
    kinds = [(op.op, op.path) for op in t.ops]
    assert kinds == [
        ("dir", "agents"),
        ("dir", "agents/x"),
        ("dir", "agents/x/workspace"),
        ("write", "agents/x/workspace/notes.md"),
    ]
    assert t.ops[-1].before is None and t.ops[-1].captured
    assert all(op.before == "0" and op.after == "1" for op in t.ops[:-1])


def test_write_text_pins_lf_like_the_handlers_did(root):
    t = tx(root)
    t.write_text("files/a.txt", "one\ntwo\n")
    assert (root / "files" / "a.txt").read_bytes() == b"one\ntwo\n"


def test_capture_off_records_the_op_without_hashing_or_blobs(root):
    (root / "files" / "a.txt").write_bytes(b"old")
    t = tx(root, capture=False)
    t.write_text("files/a.txt", "new")
    [op] = t.ops
    assert op.before is None and op.after is None and not op.captured
    assert not any((root / "history" / "blobs").glob("*"))


def test_a_file_over_the_cap_is_written_but_reported_and_not_captured(root):
    (root / "files" / "big.bin").write_bytes(b"x" * (CAP + 1))
    t = tx(root)
    t.write_bytes("files/big.bin", b"y")
    [op] = t.ops
    assert op.before == sha(b"x" * (CAP + 1)) and not op.captured
    assert t.over_cap == ["files/big.bin"]
    assert (root / "files" / "big.bin").read_bytes() == b"y"


def test_unlink_captures_and_records_a_delete(root):
    (root / "files" / "a.txt").write_bytes(b"gone")
    t = tx(root)
    t.unlink("files/a.txt")
    [op] = t.ops
    assert op.before == sha(b"gone") and op.after is None and op.captured
    assert not (root / "files" / "a.txt").exists()


def test_rmtree_records_every_file_then_every_folder_deepest_first(root):
    (root / "agents" / "x" / "workflow" / "10-a").mkdir(parents=True)
    (root / "agents" / "x" / "workflow" / "10-a" / "rules.md").write_bytes(b"r")
    (root / "agents" / "x" / "soul.md").write_bytes(b"s")
    t = tx(root)
    t.rmtree("agents/x")
    assert [(op.op, op.path) for op in t.ops] == [
        ("write", "agents/x/soul.md"),
        ("write", "agents/x/workflow/10-a/rules.md"),
        ("dir", "agents/x/workflow/10-a"),
        ("dir", "agents/x/workflow"),
        ("dir", "agents/x"),
    ]
    assert all(op.after is None for op in t.ops if op.op == "write")
    assert all(op.before == "1" and op.after == "0" for op in t.ops if op.op == "dir")
    assert not (root / "agents").exists() or not (root / "agents" / "x").exists()


def test_move_records_source_and_destination(root):
    (root / "agents" / "old").mkdir(parents=True)
    t = tx(root)
    t.move("agents/old", "agents/new")
    [op] = t.ops
    assert op.op == "move" and op.path == "agents/old" and op.to == "agents/new"
    assert (root / "agents" / "new").is_dir()


def test_append_captures_the_whole_file_before_and_after(root):
    (root / "files" / "log.txt").write_bytes(b"a\n")
    t = tx(root)
    t.append_text("files/log.txt", "b\n")
    [op] = t.ops
    assert op.before == sha(b"a\n") and op.after == sha(b"a\nb\n")
    assert (root / "files" / "log.txt").read_bytes() == b"a\nb\n"


def test_a_write_replaces_in_one_step_and_records_one_op(root):
    t = tx(root)
    t.write_text("agents/x/runs/r1/run.json", "{}\n")
    assert (root / "agents" / "x" / "runs" / "r1" / "run.json").read_text() == "{}\n"
    assert not list((root / "agents" / "x" / "runs" / "r1").glob(".*.tmp"))
    assert t.ops[-1].op == "write" and t.ops[-1].after == sha(b"{}\n")


def test_every_path_is_confined_to_the_project(root):
    t = tx(root)
    with pytest.raises(PathError):
        t.write_text("../outside.txt", "x")
    with pytest.raises(PathError):
        t.rmtree("..")


def test_blobs_are_content_addressed_and_deduplicated(root):
    blobs = BlobStore(root)
    a = blobs.put(b"same")
    b = blobs.put(b"same")
    assert a == b == sha(b"same")
    assert blobs.get(a) == b"same" and blobs.has(a)
    assert len(list((root / "history" / "blobs").iterdir())) == 1


def test_rmtree_records_a_junction_under_its_own_path_and_leaves_the_target_alone(root, tmp_path):
    """The data-loss guard: rmtree removes a junction itself and never goes
    through it, inside the project or out of it."""
    (root / "files" / "target.txt").write_bytes(b"keep")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "other.txt").write_bytes(b"also keep")
    (root / "agents" / "x").mkdir(parents=True)
    make_junction(root / "agents" / "x" / "dirlink", root / "files")
    make_junction(root / "agents" / "x" / "outlink", outside)
    t = tx(root)
    t.rmtree("agents/x")
    assert [(op.op, op.path) for op in t.ops] == [
        ("write", "agents/x/dirlink"),
        ("write", "agents/x/outlink"),
        ("dir", "agents/x"),
    ]
    assert all(op.before is None and op.captured for op in t.ops if op.op == "write")
    assert (root / "files" / "target.txt").read_bytes() == b"keep"
    assert (outside / "other.txt").read_bytes() == b"also keep"
    assert not (root / "agents" / "x").exists()
    assert not any((root / "history" / "blobs").glob("*"))
