"""TASK-048: two memory files, two tools, one prompt section. Project memory
is a logged, captured entry authored by the turn (undoable with it); app
memory never touches a project folder and is not undoable."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wocai.assistant.tools import AssistantToolset
from wocai.models.types import ToolCall
from wocai.store.author import Author
from wocai.store.commands import AppendAssistantLog, CreateProject, WriteFile
from wocai.store.config import ConfigStore
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore
from tests.env_helpers import run_managers
from tests.test_config_store import SECRET, entry
from tests.worker_harness import worker_client

TURN = Author(kind="assistant", id="t1")


@pytest.fixture
async def world(tmp_path: Path):
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=tmp_path / "projects")
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(entry())
    user_config = UserConfigStore(config)
    await store.apply(CreateProject(name="demo"), Author())
    # What AssistantService.start does before any tool runs: the turn's
    # first log line creates assistant/. Without it the memory file's write
    # would carry a dir-op for the store-owned folder, which no undo may
    # reverse — and this fixture would be testing a world no turn sees.
    await store.apply(AppendAssistantLog(project="demo", text="start t1\n"), TURN)
    runs, environments = run_managers(store=store, config=config, models=None, executor=worker_client())
    toolset = AssistantToolset(
        store=store, config=config, user_config=user_config, user="local",
        runs=runs, environments=environments,
        project="demo", author=TURN, redact=lambda text: text,
    )
    return store, user_config, toolset, tmp_path


async def call(toolset, name, **arguments):
    return await toolset.dispatch(ToolCall(id="c1", name=name, arguments=json.dumps(arguments)))


async def test_remember_project_is_a_captured_entry_by_the_turn_on_the_assistant_path(world):
    """The fixture models the Assistant's own path: assistant/ already
    exists from the turn's first log line, so the entry holds the write op
    alone."""
    store, user_config, toolset, _ = world
    result = await call(toolset, "remember", scope="project", fact="Outputs are CSV with a header row.")
    assert not result.is_error
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    assert text.startswith("# Assistant memory (this project)") and "CSV with a header row" in text
    e = store.history("demo").entries[-1]
    assert e.author == TURN and e.reversible and e.files[0].path == "assistant/memory.md"
    assert toolset.changes[-1].summary.startswith("remembered")
    await store.undo("demo", Author())
    assert not (store.project_root("demo") / "assistant" / "memory.md").exists()


async def test_remember_app_never_touches_the_project(world):
    store, user_config, toolset, tmp_path = world
    before = sorted(p.as_posix() for p in store.project_root("demo").rglob("*"))
    result = await call(toolset, "remember", scope="app", fact="The user prefers short replies.")
    assert not result.is_error
    assert "short replies" in user_config.read_memory("local")
    assert sorted(p.as_posix() for p in store.project_root("demo").rglob("*")) == before
    assert (tmp_path / "config" / "users" / "local" / "assistant-memory.md").is_file()
    assert "not undoable" in toolset.changes[-1].summary


async def test_forget_removes_the_matching_bullet_in_either_scope(world):
    store, user_config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="keep this")
    await call(toolset, "remember", scope="project", fact="drop this")
    result = await call(toolset, "forget", scope="project", fact="DROP this")
    assert not result.is_error
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    assert "keep this" in text and "drop this" not in text
    await call(toolset, "remember", scope="app", fact="app fact")
    assert not (await call(toolset, "forget", scope="app", fact="app fact")).is_error
    assert "app fact" not in user_config.read_memory("local")
    assert (await call(toolset, "forget", scope="app", fact="never")).is_error


async def test_a_fact_holding_a_configured_key_is_refused_in_both_scopes(world):
    store, user_config, toolset, _ = world
    for scope in ("project", "app"):
        result = await call(toolset, "remember", scope=scope, fact=f"the key is {SECRET}")
        assert result.is_error and SECRET not in result.content
    assert not (store.project_root("demo") / "assistant" / "memory.md").exists()
    assert user_config.read_memory("local") == ""


async def test_write_file_onto_the_memory_file_refuses_a_configured_key(world):
    """Security M-3: the memory file is read into every prompt, so the tool
    that can rewrite it whole gets the guard `remember` has."""
    store, user_config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="keep this")
    memory = store.project_root("demo") / "assistant" / "memory.md"
    before = memory.read_bytes()
    result = await call(
        toolset, "write_file", path="assistant/memory.md", text=f"# m\n\n- 2026-09-18: key {SECRET}\n"
    )
    assert result.is_error and SECRET not in result.content and "API key" in result.content
    assert memory.read_bytes() == before
    assert [c.command for c in toolset.changes] == ["Remember"]
    plain = await call(toolset, "write_file", path="assistant/memory.md", text="# m\n\n- 2026-09-18: fine\n")
    assert not plain.is_error
    # The three comparisons of this one path read the same (final review,
    # Minor 5): a case variant meets the key guard before the store's own
    # store-owned refusal, so the refusal names the key, not the folder.
    after_plain = memory.read_bytes()
    variant = await call(
        toolset, "write_file", path="ASSISTANT/Memory.md", text=f"# m\n\n- 2026-09-18: key {SECRET}\n"
    )
    assert variant.is_error and SECRET not in variant.content and "API key" in variant.content
    assert memory.read_bytes() == after_plain


async def test_a_fact_is_one_line_and_capped(world):
    store, user_config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="two\nlines " + "x" * 600)
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    bullets = [line for line in text.splitlines() if line.startswith("- ")]
    assert len(bullets) == 1 and len(bullets[0]) <= 520 and "\n" not in bullets[0]


async def test_remember_in_a_project_no_turn_has_touched_is_still_undoable(tmp_path: Path):
    """Fix round 1: the first memory write creates assistant/ itself, so the
    entry carries a dir-op on the store-owned folder. That one op is
    revertable (rmdir of an empty folder); the undo leaves nothing behind."""
    (tmp_path / "projects").mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=tmp_path / "projects")
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="fresh"), Author())
    runs, environments = run_managers(store=store, config=config, models=None, executor=worker_client())
    toolset = AssistantToolset(
        store=store, config=config, user_config=UserConfigStore(config), user="local",
        runs=runs, environments=environments,
        project="fresh", author=TURN, redact=lambda text: text,
    )
    assert not (store.project_root("fresh") / "assistant").exists()
    result = await call(toolset, "remember", scope="project", fact="first fact ever")
    assert not result.is_error
    e = store.history("fresh").entries[-1]
    assert [(op.op, op.path) for op in e.files] == [("dir", "assistant"), ("write", "assistant/memory.md")]
    assert e.reversible
    await store.undo("fresh", Author())
    folder = store.project_root("fresh") / "assistant"
    assert not folder.exists() or not any(folder.iterdir())
    assert not (folder / "memory.md").exists()


async def test_undo_of_the_first_memory_write_after_a_turn_wrote_its_log_leaves_the_folder(tmp_path: Path):
    """Final review, Minor 2: the entry's dir-op on assistant/ cannot be
    reversed once the turn's log sits there — store-owned files the user
    cannot delete, so that is not a conflict. The memory file is removed,
    the folder stays and is reported as left in place."""
    (tmp_path / "projects").mkdir()
    store = ProjectStore(projects_root=tmp_path / "projects")
    await store.apply(CreateProject(name="fresh"), Author())
    await store.apply(WriteFile(project="fresh", path="assistant/memory.md", text="# m\n\n- first\n"), Author())
    await store.apply(AppendAssistantLog(project="fresh", text="start t1\n"), TURN)
    folder = store.project_root("fresh") / "assistant"
    reverted, _ = await store.undo("fresh", Author())
    assert not (folder / "memory.md").exists()
    assert (folder / "assistant.log").is_file()  # the turn's trail, store-owned
    assert reverted.skipped == ["assistant"]
    # And forward again: the memory file comes back beside the log.
    await store.redo("fresh", Author())
    assert (folder / "memory.md").read_text(encoding="utf-8") == "# m\n\n- first\n"


async def test_forget_normalizes_its_needle_refuses_a_short_one_and_names_what_it_removed(world):
    """Security M3: a one-character or whitespace needle would match the
    first bullet whatever it says; the result names the line that went."""
    store, user_config, toolset, _ = world
    await call(toolset, "remember", scope="project", fact="stage 20 must not invent categories")
    await call(toolset, "remember", scope="app", fact="the user prefers short replies")
    for short in ("", " ", "a", "  20  ", "\t\n"):
        result = await call(toolset, "forget", scope="project", fact=short)
        assert result.is_error, short
    text = (store.project_root("demo") / "assistant" / "memory.md").read_text(encoding="utf-8")
    assert "invent categories" in text and "prefers short replies" in user_config.read_memory("local")
    result = await call(toolset, "forget", scope="project", fact="  invent   CATEGORIES ")
    assert not result.is_error
    out = json.loads(result.content)
    assert out["fact"] == "invent CATEGORIES" and out["removed"].endswith(": stage 20 must not invent categories")
    assert "invent categories" in toolset.changes[-1].summary
    result = await call(toolset, "forget", scope="app", fact="short  replies")
    out = json.loads(result.content)
    assert out["removed"].endswith(": the user prefers short replies")
    assert user_config.read_memory("local").count("- ") == 0


async def test_remember_and_forget_for_another_user_change_only_that_users_memory(world):
    """The user of a turn is the id of the person who sent it (Phase 10 reads
    it from the sign-in); `local` is only today's value."""
    store, user_config, local, tmp_path = world
    other = AssistantToolset(
        store=store, config=local._config, user_config=user_config, user="zed",
        runs=local._runs, environments=local._environments,
        project="demo", author=TURN, redact=lambda text: text,
    )
    assert not (await call(local, "remember", scope="app", fact="the local user likes tables")).is_error
    assert not (await call(other, "remember", scope="app", fact="zed likes bullet lists")).is_error
    assert "bullet lists" in user_config.read_memory("zed")
    assert "bullet lists" not in user_config.read_memory("local")
    assert "likes tables" not in user_config.read_memory("zed")
    users = tmp_path / "config" / "users"
    assert (users / "zed" / "assistant-memory.md").is_file()
    assert "bullet lists" not in (users / "local" / "assistant-memory.md").read_text(encoding="utf-8")
    # A fact of one user is not found by the other user's forget.
    assert (await call(other, "forget", scope="app", fact="the local user likes tables")).is_error
    assert "likes tables" in user_config.read_memory("local")
    assert not (await call(other, "forget", scope="app", fact="zed likes bullet")).is_error
    assert "bullet lists" not in user_config.read_memory("zed")
    assert "likes tables" in user_config.read_memory("local")
