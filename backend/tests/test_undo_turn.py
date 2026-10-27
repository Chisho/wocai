"""Undo of one Assistant turn (CR-004 delta 5), with turns that the fake
Copilot does: the `wocai` commands and the files it wrote itself are undone
together."""

import asyncio
import hashlib
from pathlib import Path

import pytest

from tests.copilot_helpers import call_server, final, queue_runs, shell, use_fake_copilot, write
from tests.local_runs import assistant_service
from wocai.copilot.tokens import TokenRegistry
from wocai.store.author import Author
from wocai.store.commands import CreateProject, WriteFile
from wocai.store.config import ConfigStore
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.relative_to(root).as_posix().startswith(("history/", "assistant/"))
    }


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    script = use_fake_copilot(monkeypatch, tmp_path)
    tokens = TokenRegistry()
    with call_server(tokens, asyncio.get_running_loop()) as url:
        service = assistant_service(store=store, config=config, tokens=tokens, base_url=url)
        yield store, service, script


async def settle(service):
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def run_turn(service, text="build"):
    view = await service.start("demo", text, USER)
    await settle(service)
    return view.turn_id


async def test_undo_turn_reverts_the_turn_and_what_came_after_it(world):
    store, service, script = world
    root = store.project_root("demo")
    before = tree(root)
    queue_runs(script, [[
        shell("wocai", "add-node", "--type", "agent", "--name", "extractor"),
        shell("wocai", "add-node", "--type", "stage", "--agent", "extractor", "--name", "extract"),
        write("agents/extractor/soul.md", "# extractor\n"),
        final("Built it."),
    ]])
    turn_id = await run_turn(service)
    await store.apply(WriteFile(project="demo", path="files/later.md", text="a user edit after the turn"), USER)
    entry, _ = await store.undo_turn("demo", USER, turn_id=turn_id)
    assert len(entry.undo_of) == 4
    assert tree(root) == before
    assert [t.turn_id for t in store.list_turns("demo")] == [turn_id]      # the transcript keeps the turn
    await store.redo("demo", USER)
    assert (root / "agents/extractor/soul.md").read_text() == "# extractor\n"
    assert (root / "files/later.md").is_file()


async def test_a_cancelled_turn_is_undone_as_what_landed(world):
    store, service, script = world
    root = store.project_root("demo")
    queue_runs(script, [[
        shell("wocai", "add-node", "--type", "agent", "--name", "a"),
        write("agents/a/soul.md", "# a\n"),
        {"sleep": 30},
        final("never"),
    ]])
    view = await service.start("demo", "x", USER)
    soul = root / "agents/a/soul.md"
    for _ in range(600):
        if soul.exists() and soul.read_text(encoding="utf-8") == "# a\n":
            break
        await asyncio.sleep(0.05)
    cancelled = await service.cancel("demo", view.turn_id, USER)
    assert cancelled.status == "cancelled"
    assert (root / "agents/a").is_dir()
    # The soul that Copilot wrote before the stop is the turn's too.
    mine = [e for e in store.history("demo").entries if e.author == Author(kind="assistant", id=view.turn_id)]
    assert [e.command for e in mine] == ["CreateAgent", "ReconcileDiskChange"]
    await store.undo_turn("demo", USER, turn_id=view.turn_id)
    assert not (root / "agents/a").exists()


async def test_undo_turn_refuses_an_unknown_or_empty_turn(world):
    store, service, script = world
    queue_runs(script, [[final("nothing to do")]])
    turn_id = await run_turn(service)
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id=turn_id)
    assert exc.value.code == "nothing_to_undo"
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id="20000101-000000")
    assert exc.value.code == "nothing_to_undo"
