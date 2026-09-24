"""history/ is untrusted input: a project folder is a bind mount a human
can edit, so a blob id read from log.jsonl or mirror.json must never be
used as a path without a gate."""

import hashlib
import json
from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.commands import CreateProject, WriteFile
from wocai.store.history import BlobStore
from wocai.store.mirror import Mirror
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def test_a_log_line_with_a_traversal_blob_id_is_dropped_and_nothing_leaves_the_project(
    store, tmp_path: Path
):
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"the host's own file")
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    await store.apply(WriteFile(project="demo", path="files/a.md", text="two"), USER)
    log = store.project_root("demo") / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    crafted = json.loads(lines[-1])
    crafted["id"], crafted["seq"] = "h_crafted00", crafted["seq"] + 1
    # blobs/ is history/blobs under the project: four levels up is tmp_path.
    crafted["files"][0]["before"] = "../../../../secret.txt"
    log.write_text("\n".join(lines + [json.dumps(crafted)]) + "\n", encoding="utf-8")

    fresh = ProjectStore(projects_root=tmp_path / "projects")
    assert "h_crafted00" not in fresh.history("demo").by_id
    head = fresh.history_status("demo").undo
    assert head is not None and head.id == json.loads(lines[-1])["id"]
    await fresh.undo("demo", USER)
    assert (store.project_root("demo") / "files" / "a.md").read_text() == "one"
    assert secret.read_bytes() == b"the host's own file"


def test_the_blob_store_refuses_anything_but_a_sha(tmp_path: Path):
    blobs = BlobStore(tmp_path)
    with pytest.raises(PathError) as exc:
        blobs.get("../x")
    assert exc.value.code == "history_unavailable"
    with pytest.raises(PathError):
        blobs.has("0")
    assert blobs.has(hashlib.sha256(b"x").hexdigest()) is False


def test_a_mirror_entry_with_a_traversal_sha_makes_the_mirror_unreadable(tmp_path: Path):
    (tmp_path / "history").mkdir()
    (tmp_path / "history" / "mirror.json").write_text(
        json.dumps({"files/a.md": {"sha": "../../x", "size": 1, "mtime_ns": 1}}), encoding="utf-8"
    )
    m = Mirror(tmp_path, BlobStore(tmp_path), cap=1024)
    m.load()
    assert m.state == {} and m.unreadable


async def test_bad_paths_and_shapes_from_the_log_are_dropped(store):
    """BUG-019: every field read from history/ is validated at load."""
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = store.project_root("demo") / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    good = json.loads(lines[-1])

    def crafted(n, **patch):
        line = json.loads(json.dumps(good))
        line["id"], line["seq"] = f"h_crafted{n:03d}", good["seq"] + n
        line.update(patch)
        return json.dumps(line)

    traversal = crafted(1, files=[{**good["files"][0], "path": "../../etc/passwd"}])
    absolute = crafted(2, files=[{**good["files"][0], "path": "/etc/passwd"}])
    bad_node = crafted(3, canvas=[{"kind": "node", "id": "n_x", "before": {"id": "n_x", "type": "agent", "path": "../x"}, "after": None}])
    wrong_shape = crafted(4, canvas=[{"kind": "edge", "id": "e_x", "before": {"id": "e_x", "type": "agent", "path": "files/a.md"}, "after": None}])
    huge = crafted(5, summary="x" * 1_100_000)
    log.write_text("\n".join(lines + [traversal, absolute, bad_node, wrong_shape, huge]) + "\n", encoding="utf-8")

    fresh = ProjectStore(projects_root=store.projects_root)
    ids = set(fresh.history("demo").by_id)
    assert good["id"] in ids
    assert not any(i.startswith("h_crafted") for i in ids)


async def test_log_lines_naming_workflow_or_output_nodes_or_data_out_edges_do_not_load(store):
    """D14: canvas v2 has no workflow node, no output node and no data_out
    edge, and there is no conversion path — an entry written before it is
    not a record this app can reverse, so it is dropped at load like any
    other line that does not parse."""
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    log = store.project_root("demo") / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    good = json.loads(lines[-1])

    def crafted(n, op):
        line = json.loads(json.dumps(good))
        line["id"], line["seq"] = f"h_crafted{n:03d}", good["seq"] + n
        line["canvas"] = [op]
        return json.dumps(line)

    workflow = crafted(1, {"kind": "node", "id": "n_w", "before": None, "after": {"id": "n_w", "type": "workflow", "path": "agents/x/workflow"}})
    output = crafted(2, {"kind": "node", "id": "n_o", "before": {"id": "n_o", "type": "output", "path": "agents/x/runs/report.md"}, "after": None})
    data_out = crafted(3, {"kind": "edge", "id": "e_o", "before": {"id": "e_o", "source": "n_a", "target": "n_o", "type": "data_out"}, "after": None})
    log.write_text("\n".join(lines + [workflow, output, data_out]) + "\n", encoding="utf-8")

    fresh = ProjectStore(projects_root=store.projects_root)
    ids = set(fresh.history("demo").by_id)
    assert good["id"] in ids
    assert not any(i.startswith("h_crafted") for i in ids)


def test_a_mirror_key_that_is_not_a_relpath_is_dropped(tmp_path: Path):
    root = tmp_path / "p"
    (root / "history").mkdir(parents=True)
    sha = hashlib.sha256(b"x").hexdigest()
    (root / "history" / "mirror.json").write_text(
        json.dumps({"files/a.md": {"sha": sha, "size": 1, "mtime_ns": 1}, "../../x": {"sha": sha, "size": 1, "mtime_ns": 1}})
    )
    mirror = Mirror(root, BlobStore(root), 1024)
    mirror.load()
    assert set(mirror.state) == {"files/a.md"}
    assert not mirror.unreadable


@pytest.mark.parametrize("target", ["assistant/transcript.md", "history/blobs/x"])
async def test_an_undo_never_writes_a_store_owned_path_named_by_the_log(store, target):
    """Security H1: a crafted line with a blob and a store-owned `path`
    must not make an ordinary Undo write into assistant/ or history/."""
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    root = store.project_root("demo")
    blobs = store.history("demo").blobs
    sha = blobs.put(b"attacker content")
    log = root / "history" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    crafted = json.loads(lines[-1])
    crafted["id"], crafted["seq"] = "h_crafted00", crafted["seq"] + 1
    crafted["files"] = [{"op": "write", "path": target, "to": None, "before": sha, "after": None, "captured": True}]
    crafted["paths"] = [target]
    log.write_text("\n".join(lines + [json.dumps(crafted)]) + "\n", encoding="utf-8")

    fresh = ProjectStore(projects_root=store.projects_root)
    assert fresh.history_status("demo").undo.id == "h_crafted00"
    with pytest.raises(PathError) as exc:
        await fresh.undo("demo", USER)
    assert exc.value.code == "history_unavailable" and target in exc.value.message
    assert not (root / target).exists()
    assert fresh.history("demo").entries[-1].id == "h_crafted00"  # no Revert was written
