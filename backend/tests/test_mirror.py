import hashlib
from pathlib import Path

import pytest

from wocai.store.history import BlobStore, FileOp
from wocai.store.mirror import Mirror, on_surface


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("canvas.json", True),
        ("files/a.pdf", True),
        ("agents/x/soul.md", True),
        ("agents/x/agent.json", True),
        ("agents/x/workflow/10-a/rules.md", True),
        ("agents/x/workflow/10-a/scripts/c.py", True),
        ("agents/x/workspace/notes.md", True),
        ("agents/x/runs/r1/report.md", False),
        ("history/log.jsonl", False),
        ("assistant/transcript.md", False),
        (".canvas.json.tmp", False),
        ("agents/x/workflow/.reorder-0/rules.md", False),
        ("files/.env", True),
        ("files/a.tmp", False),
        ("files/a.md~", False),
        ("agents/x/workspace/.a.md.swp", False),
    ],
)
def test_the_recording_surface(path, expected):
    assert on_surface(path) is expected


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "demo"
    (root / "history").mkdir(parents=True)
    (root / "files").mkdir()
    (root / "agents" / "x" / "workspace").mkdir(parents=True)
    return root


def test_refresh_records_sha_and_keeps_a_copy_under_the_cap(project):
    (project / "files" / "a.md").write_bytes(b"hello")
    m = Mirror(project, BlobStore(project), cap=1024)
    new_sha, captured = m.refresh("files/a.md")
    assert new_sha == sha(b"hello") and captured
    assert m.state["files/a.md"].sha == new_sha
    assert m.blobs.get(new_sha) == b"hello"
    m.save()
    again = Mirror(project, BlobStore(project), cap=1024)
    again.load()
    assert again.state["files/a.md"].sha == new_sha


def test_a_file_over_the_mirror_cap_keeps_the_hash_only(project):
    (project / "files" / "big.bin").write_bytes(b"x" * 2048)
    m = Mirror(project, BlobStore(project), cap=1024)
    new_sha, captured = m.refresh("files/big.bin")
    assert new_sha == sha(b"x" * 2048) and not captured
    assert not m.blobs.has(new_sha)


def test_scan_finds_changed_new_and_deleted_surface_files(project):
    (project / "files" / "a.md").write_bytes(b"one")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.refresh("files/a.md")
    (project / "files" / "a.md").write_bytes(b"two!")
    (project / "files" / "b.md").write_bytes(b"new")
    (project / "agents" / "x" / "runs").mkdir()
    (project / "agents" / "x" / "runs" / "ignored.txt").write_bytes(b"r")
    assert sorted(m.scan()) == ["files/a.md", "files/b.md"]
    (project / "files" / "a.md").unlink()
    assert sorted(m.scan()) == ["files/a.md", "files/b.md"]


def test_a_deleted_file_is_refreshed_to_absent(project):
    (project / "files" / "a.md").write_bytes(b"one")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.refresh("files/a.md")
    (project / "files" / "a.md").unlink()
    assert m.refresh("files/a.md") == (None, True)
    assert "files/a.md" not in m.state


def test_a_moved_file_is_followed_to_its_new_name(project):
    (project / "files" / "a.md").write_bytes(b"one")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.refresh("files/a.md")
    (project / "files" / "a.md").rename(project / "files" / "b.md")
    m.update_from_ops([FileOp(op="move", path="files/a.md", to="files/b.md")])
    assert "files/a.md" not in m.state and m.state["files/b.md"].sha == sha(b"one")


def test_a_corrupt_mirror_file_loads_empty_and_says_so(project):
    (project / "history" / "mirror.json").write_text("{not json", encoding="utf-8")
    m = Mirror(project, BlobStore(project), cap=1024)
    m.load()
    assert m.state == {} and m.unreadable
    m.save()
    assert not m.unreadable
