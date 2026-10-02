import asyncio
import hashlib
from pathlib import Path

import pytest

from tests.env_helpers import run_managers
from tests.fake_llm import ScriptedModel, say, tool
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.store.author import Author
from wocai.store.commands import CreateProject, WriteFile
from wocai.store.config import ConfigStore, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


def tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.relative_to(root).as_posix().startswith(("history/", "assistant/"))
    }


class ManyModels:
    def __init__(self, adapters):
        self.adapters = adapters

    def adapter_for(self, label):
        return self.adapters[label]


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    for label in ("fake-assistant", "fake-agent"):
        config.save_model(ModelEntry(label=label, base_url="http://mock", model="fake-1", api_key="fake-api-key-1234567890"))
    user_config = set_assistant_model(config, "fake-assistant")
    await store.apply(CreateProject(name="demo"), USER)

    def make(model):
        models = ManyModels({"fake-assistant": model, "fake-agent": ScriptedModel([])})
        runs, environments = run_managers(store=store, config=config, models=models, executor=worker_client())
        return AssistantService(
            store=store, config=config, user_config=user_config, runs=runs, environments=environments,
            models=models,
        )

    return store, make


async def settle(service):
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def run_turn(service, text="build"):
    view = await service.start("demo", text, USER)
    await settle(service)
    return view.turn_id


async def test_undo_turn_reverts_the_turn_and_what_came_after_it(world):
    store, make = world
    root = store.project_root("demo")
    before = tree(root)
    service = make(ScriptedModel([
        tool("add_node", type="agent", name="extractor"),
        tool("add_node", type="stage", agent="extractor", name="extract"),
        tool("write_file", path="agents/extractor/soul.md", text="# extractor\n"),
        say("Built it."),
    ]))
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
    store, make = world
    root = store.project_root("demo")
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([tool("add_node", type="agent", name="a"), say("never")]))
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    await service.cancel("demo", view.turn_id, USER)
    gate.set()
    assert (root / "agents/a").is_dir()
    await store.undo_turn("demo", USER, turn_id=view.turn_id)
    assert not (root / "agents/a").exists()


async def test_undo_turn_refuses_an_unknown_or_empty_turn(world):
    store, make = world
    service = make(ScriptedModel([say("nothing to do")]))
    turn_id = await run_turn(service)
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id=turn_id)
    assert exc.value.code == "nothing_to_undo"
    with pytest.raises(PathError) as exc:
        await store.undo_turn("demo", USER, turn_id="20000101-000000")
    assert exc.value.code == "nothing_to_undo"
