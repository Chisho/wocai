from pathlib import Path

import pytest

from wocai.store.author import Author
from wocai.store.canvas import Position
from wocai.store.commands import CreateAgent, CreateProject, WriteFile
from wocai.store.config import Defaults
from wocai.store.history import MIRROR_COLLECT_EVERY, HistoryIndex, blob_refs
from wocai.store.store import ProjectStore

USER = Author()
RUN = Author(kind="agent_run", id="20260916-100000")


@pytest.fixture
async def store(tmp_path: Path) -> ProjectStore:
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root, defaults=Defaults(history_max_entries=10, history_max_bytes=400))
    await store.apply(CreateProject(name="demo"), USER)
    return store


async def test_entries_over_the_cap_are_pruned_oldest_first_with_hysteresis(store):
    for i in range(11):
        await store.apply(WriteFile(project="demo", path="files/a.md", text=f"v{i}"), USER)
    assert len(store.history("demo").entries) == 11          # 10% over is tolerated
    await store.apply(WriteFile(project="demo", path="files/a.md", text="v11"), USER)
    entries = store.history("demo").entries
    assert len(entries) == 10 and entries[0].seq == 3        # seq is never renumbered
    on_disk = (store.project_root("demo") / "history" / "log.jsonl").read_text().strip().splitlines()
    assert len(on_disk) == 10


async def test_pruned_blobs_are_collected_unless_the_mirror_or_a_kept_entry_needs_them(store, monkeypatch):
    # BUG-015: `keep_blobs` is a callable, asked for its set only when the
    # prune collects — not on every logged write.
    asked: list[bool] = []
    real_prune = HistoryIndex.prune

    def counting_prune(self, *, keep_blobs, **kwargs):
        called = False

        def keep():
            nonlocal called
            called = True
            return keep_blobs()

        collected = real_prune(self, keep_blobs=keep, **kwargs)
        asked.append(called)
        return collected

    monkeypatch.setattr(HistoryIndex, "prune", counting_prune)
    for i in range(12):
        await store.apply(WriteFile(project="demo", path="files/a.md", text=f"v{i:02d}"), USER)
    assert asked[:11] == [False] * 11 and asked[11] is True  # 10 % over is tolerated, then one collect
    blobs = store.history("demo").blobs
    kept = {op.before for e in store.history("demo").entries for op in e.files if op.before and op.captured}
    mirrored = {m.sha for m in store.mirror("demo").state.values()}
    on_disk = {p.name for p in blobs.root.iterdir()}
    assert on_disk == kept | mirrored


async def test_byte_cap_prunes_too(store):
    for i in range(6):
        await store.apply(WriteFile(project="demo", path="files/big.md", text="x" * 150 + str(i)), USER)
    assert store.history("demo").blob_bytes() <= 400 * 1.1 + 160


async def test_redo_survives_a_pruned_target(store):
    await store.apply(WriteFile(project="demo", path="files/a.md", text="one"), USER)
    original_id = store.history("demo").entries[-1].id
    await store.undo("demo", USER)
    for i in range(12):
        await store.apply(WriteFile(project="demo", path="files/b.md", text=f"{i}"), USER)
    # the original write and the undo entry that reverted it are both pruned
    # away by the later b.md writes; redo has nothing left to point at, and
    # undo is simply the newest surviving entry
    assert original_id not in store.history("demo").by_id
    status = store.history_status("demo")
    assert status.redo is None
    assert status.undo is not None and status.undo.id == store.history("demo").entries[-1].id


async def test_superseded_mirror_copies_are_collected_without_an_entry_prune(tmp_path: Path):
    """A run's write is not captured, but the mirror re-reads the file after
    it: each write leaves the previous copy in history/blobs/ with nothing
    referencing it. Past MIRROR_COLLECT_EVERY of them, a collect runs."""
    root = tmp_path / "projects"
    root.mkdir()
    store = ProjectStore(projects_root=root)  # the default caps: no entry prune here
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(CreateAgent(project="demo", name="x", position=Position(x=0, y=0)), USER)
    for i in range(250):
        await store.apply(WriteFile(project="demo", path="agents/x/workspace/n.md", text=f"v{i}"), RUN)
    blobs = store.history("demo").blobs
    kept = set().union(*(blob_refs(e) for e in store.history("demo").entries))
    mirrored = {m.sha for m in store.mirror("demo").state.values()}
    on_disk = {p.name for p in blobs.root.iterdir()}
    assert kept | mirrored <= on_disk
    assert len(on_disk) <= len(kept | mirrored) + MIRROR_COLLECT_EVERY
    assert store.mirror("demo").superseded_since_collect < MIRROR_COLLECT_EVERY
