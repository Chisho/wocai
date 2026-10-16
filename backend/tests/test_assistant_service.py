import asyncio
import json
from pathlib import Path

import pytest

from tests.env_helpers import run_managers
from tests.fake_llm import ScriptedModel, boom, commentary, finish, say, tool, unmetered
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.store.commands import Author, CreateProject, WriteFile
from wocai.store.config import AppSettings, ConfigStore, Defaults, ModelEntry
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore

USER = Author()


class ManyModels:
    """label → adapter. The Assistant and an agent are two labels."""

    def __init__(self, adapters: dict) -> None:
        self.adapters = adapters

    def adapter_for(self, label: str):
        if label not in self.adapters:
            raise PathError("not_found", f"No model labelled {label!r}")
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

    def make(assistant_model, agent_model=None, events=None):
        models = ManyModels({"fake-assistant": assistant_model, "fake-agent": agent_model or ScriptedModel([])})
        runs, environments = run_managers(
            store=store,
            config=config,
            models=models,
            executor=worker_client(),
        )

        async def emit(project, view):
            if events is not None:
                events.append(view.model_copy(deep=True))

        return AssistantService(
            store=store, config=config, user_config=user_config, runs=runs, environments=environments,
            models=models, emit=emit,
        )

    return store, config, make


async def settle(service: AssistantService) -> None:
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def test_a_turn_builds_something_and_is_recorded(world):
    store, config, make = world
    events = []
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor"),
            tool("write_file", path="agents/extractor/soul.md", text="# extractor\n"),
            say("Added the extractor agent and wrote its soul."),
        ]
    )
    service = make(model, events=events)
    view = await service.start("demo", "add an extractor agent", USER)
    assert view.status == "running" and view.turn_id
    await settle(service)

    turns = service.list_turns("demo")
    assert len(turns) == 1
    done = turns[0]
    assert done.status == "finished"
    assert done.reply_text == "Added the extractor agent and wrote its soul."
    assert [c.command for c in done.changes] == ["CreateAgent", "WriteFile"]
    assert done.changelog
    assert done.iterations == 3 and done.usage.prompt_tokens == 30
    assert done.requested_by == USER

    root = store.project_root("demo")
    assert (root / "agents" / "extractor" / "soul.md").read_text(encoding="utf-8") == "# extractor\n"
    assert (root / "assistant" / "transcript.md").is_file()
    log = (root / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert "[tool_call]" in log and "add_node" in log
    assert "[start]" in log and view.turn_id in log

    statuses = [e.status for e in events]
    assert statuses[0] == "running" and statuses[-1] == "finished"
    kinds = [s.kind for s in events[-1].steps]
    assert kinds.count("tool_call") == 2 and kinds.count("tool_result") == 2
    assert kinds[-2] == "reply" and kinds[-1] == "end"
    assert events[-1].steps[-2].text == "Added the extractor agent and wrote its soul."


async def test_an_assistant_turn_records_cached_tokens(world):
    store, config, make = world
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor", prompt=1000, completion=10, cached=700),
            say("Added the extractor agent.", prompt=1200, completion=20, cached=900),
        ]
    )
    service = make(model)
    await service.start("demo", "add an extractor agent", USER)
    await settle(service)

    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    assert done.usage.prompt_tokens == 2200 and done.usage.cached_tokens == 1600
    assert done.cache_reported
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "2 iterations; 2200 prompt / 30 completion tokens, 1600 cached (72%)" in md


async def test_an_unmetered_turn_records_its_spend_as_unknown(world):
    """The observer is the one accumulator of a turn: it also carries
    `usage_known`, which the loop's outcome used to overwrite."""
    store, config, make = world
    service = make(ScriptedModel([unmetered("Nothing to change.")]))
    await service.start("demo", "look around", USER)
    await settle(service)

    done = service.list_turns("demo")[0]
    assert done.status == "finished" and not done.usage_known and not done.cache_reported
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "spend unknown" in md


async def test_a_turn_records_its_model_and_the_prompt_of_its_last_call(world):
    """R6: the context meter shows how full the last request was, so the
    turn keeps the prompt tokens of its last call, and the model it ran on.
    The observer sets both, live, next to the one accumulator of spend."""
    store, config, make = world
    events = []
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor", prompt=1000, completion=10),
            say("Added the extractor agent.", prompt=1400, completion=20),
        ]
    )
    service = make(model, events=events)
    view = await service.start("demo", "add an extractor agent", USER)
    assert view.model == "fake-assistant"
    assert view.context_tokens is None
    await settle(service)

    assert any(e.status == "running" and e.context_tokens == 1000 for e in events)
    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    assert done.model == "fake-assistant"
    assert done.context_tokens == 1400
    assert done.usage.prompt_tokens == 2400  # the sum stays the sum
    last = (store.project_root("demo") / "assistant" / "transcript.jsonl").read_text(encoding="utf-8")
    assert json.loads(last.splitlines()[-1])["context_tokens"] == 1400


async def test_a_last_call_with_no_usage_keeps_the_context_tokens_of_the_call_before(world):
    """The size is that of the last call that REPORTED usage. A last call
    with no usage block does not set it back to None."""
    store, config, make = world
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="extractor", prompt=1000, completion=10),
            unmetered("Added the extractor agent."),
        ]
    )
    service = make(model)
    await service.start("demo", "add an extractor agent", USER)
    await settle(service)

    done = service.list_turns("demo")[0]
    assert done.status == "finished" and not done.usage_known
    assert done.context_tokens == 1000


async def test_a_turn_with_no_reported_usage_has_no_context_tokens(world):
    store, config, make = world
    service = make(ScriptedModel([unmetered("Nothing to change.")]))
    await service.start("demo", "look around", USER)
    await settle(service)

    done = service.list_turns("demo")[0]
    assert done.model == "fake-assistant"
    assert done.context_tokens is None


async def test_a_tool_result_containing_the_word_error_is_not_flagged_as_one(world):
    """A successful tool's own content can say ": error" without it being one
    (e.g. text a file happens to contain) — only the loop's own "name: ok/error"
    head, before " — ", decides `is_error`."""
    store, config, make = world
    events = []
    model = ScriptedModel(
        [
            tool("add_node", type="agent", name="a"),
            tool("write_file", path="agents/a/notes.md", text="status: error-free"),
            tool("read_file", path="agents/a/notes.md"),
            say("done"),
        ]
    )
    service = make(model, events=events)
    await service.start("demo", "x", USER)
    await settle(service)

    turn = service.list_turns("demo")[0]
    assert turn.status == "finished"

    results = [s for s in events[-1].steps if s.kind == "tool_result"]
    assert len(results) == 3
    assert all(step.is_error is False for step in results)


async def test_every_write_of_a_turn_is_authored_by_the_turn(world, monkeypatch):
    store, config, make = world
    seen = []
    original = store.apply

    async def spy(cmd, author):
        seen.append((type(cmd).__name__, author))
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make(ScriptedModel([tool("add_node", type="agent", name="a"), say("ok")]))
    view = await service.start("demo", "x", USER)
    await settle(service)
    turn_author = Author(kind="assistant", id=view.turn_id)
    assert all(author == turn_author for _, author in seen)
    assert {name for name, _ in seen} >= {"CreateAgent", "AppendAssistantLog", "RecordAssistantTurn"}


async def test_one_live_turn_per_project(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([say("done")]))
    await service.start("demo", "first", USER)
    with pytest.raises(PathError) as exc:
        await service.start("demo", "second", USER)
    assert exc.value.code == "turn_in_progress"
    gate.set()
    await settle(service)
    assert len(service.list_turns("demo")) == 1


async def test_a_failed_start_does_not_leak_the_live_slot(world):
    """A start() that raises after the turn_in_progress guard (here: a
    corrupt canvas.json, hit while building the snapshot for the prompt)
    must not leave the project wedged behind a phantom live turn."""
    store, config, make = world
    root = store.project_root("demo")
    (root / "canvas.json").write_text("not json", encoding="utf-8")
    service = make(ScriptedModel([say("x")]))

    with pytest.raises(PathError) as first:
        await service.start("demo", "x", USER)
    with pytest.raises(PathError) as second:
        await service.start("demo", "x", USER)

    assert first.value.code == second.value.code == "not_found"
    assert service.live_turn("demo") is None
    assert not service.has_live_turn("demo")


async def test_a_record_failure_still_ends_the_turn_visibly(world, monkeypatch):
    """If RecordAssistantTurn itself cannot be written, the fallback in
    supervise() must still mark the view failed and notify — without going
    back through the store, since the store write is what just failed.

    Only the TERMINAL record is made to fail: `start` now writes its own
    `running` record on the way in, and that one must still land, or this
    test would be asserting about `start()` raising rather than about the
    fallback `_finish` exists for."""
    store, config, make = world
    events = []
    original = store.apply

    async def spy(cmd, author):
        if type(cmd).__name__ == "RecordAssistantTurn" and cmd.record.status != "running":
            raise RuntimeError("disk full")
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make(ScriptedModel([say("done")]), events=events)
    await service.start("demo", "x", USER)
    await settle(service)

    assert events[-1].status == "failed"
    assert "could not record the turn" in events[-1].reason
    assert service.live_turn("demo") is None


async def test_no_assistant_model_is_a_clear_refusal(world):
    store, config, make = world
    set_assistant_model(config, None)
    service = make(ScriptedModel([say("x")]))
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER)
    assert exc.value.code == "model_not_configured"
    assert service.list_turns("demo") == []


async def test_a_model_error_fails_the_turn_and_names_the_cause(world):
    store, config, make = world
    service = make(ScriptedModel([boom("auth", "the key was refused")]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed"
    assert turn.reason == "auth: the key was refused"
    assert turn.reply_text is None


async def test_the_iteration_rail_applies_per_turn(world):
    store, config, make = world
    config.save_app_settings(
        AppSettings(defaults=Defaults(max_iterations=1))
    )
    service = make(ScriptedModel([tool("get_canvas"), tool("get_canvas"), say("never")]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed" and "1 iterations" in turn.reason


async def test_intermediate_replies_are_persisted_as_they_happen_in_order(world):
    """D10: a reply given between tool calls used to live only in the live
    `Step` list and vanish at reload. It must be on disk, in order, before
    the turn even finishes — checked here by reading the store directly
    while the turn is still mid-flight, gated on its second model call."""
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    model = Held(
        [
            commentary("get_canvas", text="Looking at the canvas first."),
            commentary("add_node", text="Now adding the agent.", type="agent", name="a"),
            say("Done."),
        ]
    )
    service = make(model)
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)  # let the first reply land before the gate blocks the second call
    mid = store.list_turns("demo", live={view.turn_id})[0]
    assert mid.status == "running"
    assert mid.messages == ["Looking at the canvas first."]
    gate.set()
    await settle(service)
    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    assert done.messages == ["Looking at the canvas first.", "Now adding the agent.", "Done."]


async def test_a_failed_turn_keeps_the_replies_it_gave(world):
    """D10: a turn that never reaches `finished` — here, the iteration rail
    trips right after its one reply — must not lose that reply."""
    store, config, make = world
    config.save_app_settings(
        AppSettings(defaults=Defaults(max_iterations=1))
    )
    service = make(
        ScriptedModel([commentary("get_canvas", text="Here is what I found so far.")])
    )
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed"
    assert turn.messages == ["Here is what I found so far."]
    assert "1 iterations" in turn.reason


async def test_a_full_length_reply_is_persisted_uncapped(world):
    """`STEP_TEXT_CAP` (200 characters) bounds the live `Step` only —
    `TurnRecord.messages` keeps the full reply (D10)."""
    store, config, make = world
    long_reply = "A" * 250
    service = make(ScriptedModel([say(long_reply)]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.messages == [long_reply]
    assert len(turn.messages[0]) == 250


async def test_live_is_registered_before_notify_so_a_read_in_the_gap_sees_running(world):
    """D10 delta 4: before the fix, `_notify` ran first, so a read landing in
    the gap between the two saw this turn's own `running` line on disk with
    no live entry yet to say a task was holding it, and reported it back as
    `interrupted` instead."""
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([say("done")]))
    seen: list[str] = []

    async def spying_notify(project, view):
        seen.append(service.list_turns(project)[0].status)

    service._emit = spying_notify
    await service.start("demo", "x", USER)
    assert seen[0] == "running"
    gate.set()
    await settle(service)


async def test_cancel_ends_the_turn_and_keeps_what_landed(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([tool("add_node", type="agent", name="a"), say("never")]))
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    cancelled = await service.cancel("demo", view.turn_id, USER)
    assert cancelled.status == "cancelled"
    assert [c.command for c in cancelled.changes] == ["CreateAgent"]
    assert (store.project_root("demo") / "agents" / "a").is_dir()
    assert service.live_turn("demo") is None
    gate.set()


async def test_a_cancel_whose_record_fails_still_ends_the_turn_visibly(world, monkeypatch):
    """The cancel branch of supervise() has the same fallback as the
    failure branch: a terminal event, and no live turn left behind."""
    store, config, make = world
    events = []
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    original = store.apply

    async def spy(cmd, author):
        if type(cmd).__name__ == "RecordAssistantTurn" and cmd.record.status == "cancelled":
            raise RuntimeError("disk full")
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make(Held([say("never")]), events=events)
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    await service.cancel("demo", view.turn_id, USER)
    assert events[-1].status == "cancelled"
    assert "could not record the turn" in events[-1].reason
    assert service.live_turn("demo") is None
    assert not service.has_live_turn("demo")
    gate.set()


async def test_a_cancelled_turn_keeps_the_reply_it_gave_before_the_cancel(world):
    """D10: cancellation is one more way a turn can end without `finished` —
    whatever it already said stays."""
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            if len(self.calls) == 1:
                await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([commentary("add_node", text="Adding it now.", type="agent", name="a"), say("never")]))
    view = await service.start("demo", "x", USER)
    await asyncio.sleep(0.05)
    cancelled = await service.cancel("demo", view.turn_id, USER)
    assert cancelled.status == "cancelled"
    assert cancelled.messages == ["Adding it now."]
    gate.set()


async def test_list_turns_shows_finished_ones_and_the_live_one(world):
    store, config, make = world
    service = make(ScriptedModel([say("one")]))
    await service.start("demo", "first", USER)
    await settle(service)
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service2 = make(Held([say("two")]))
    live = await service2.start("demo", "second", USER)
    listed = service2.list_turns("demo")
    assert [t.status for t in listed] == ["finished", "running"]
    assert listed[1].turn_id == live.turn_id
    gate.set()
    await settle(service2)


async def test_a_turn_is_on_disk_as_running_from_its_start(world):
    store, config, make = world
    gate = asyncio.Event()

    class Held(ScriptedModel):
        async def complete(self, messages, tools):
            await gate.wait()
            return await super().complete(messages, tools)

    service = make(Held([say("done")]))
    view = await service.start("demo", "first", USER)
    on_disk = store.list_turns("demo", live={view.turn_id})
    assert [t.status for t in on_disk] == ["running"] and on_disk[0].user_text == "first"
    assert [t.status for t in store.list_turns("demo")] == ["interrupted"]
    gate.set()
    await settle(service)
    assert [t.status for t in service.list_turns("demo")] == ["finished"]


async def _seed_turns(store, n: int) -> list[str]:
    """`n` finished turns straight into the store, bypassing the model —
    paging cares about ordering and counts, not about running a loop."""
    from wocai.store.commands import RecordAssistantTurn
    from wocai.store.transcript import TurnRecord

    ids = [f"t{i:03d}" for i in range(n)]
    for turn_id in ids:
        await store.apply(
            RecordAssistantTurn(
                project="demo",
                record=TurnRecord(
                    turn_id=turn_id,
                    project="demo",
                    status="finished",
                    created_at=f"2026-09-16T10:{int(turn_id[1:]):02d}:00Z",
                    finished_at=f"2026-09-16T10:{int(turn_id[1:]):02d}:05Z",
                    requested_by=USER,
                    user_text=turn_id,
                    reply_text=turn_id,
                ),
            ),
            Author(kind="assistant", id=turn_id),
        )
    return ids


async def test_paging_with_no_before_returns_the_newest_page_oldest_first(world):
    store, config, make = world
    service = make(ScriptedModel([]))
    ids = await _seed_turns(store, 5)
    page, has_more = service.list_turns_page("demo", limit=3)
    assert [t.turn_id for t in page] == ids[-3:]
    assert has_more is True


async def test_paging_with_before_returns_the_older_page_and_has_more_false_at_the_start(world):
    store, config, make = world
    service = make(ScriptedModel([]))
    ids = await _seed_turns(store, 5)
    page, has_more = service.list_turns_page("demo", before=ids[-3], limit=3)
    assert [t.turn_id for t in page] == ids[:2]
    assert has_more is False


async def test_paging_an_unknown_before_id_is_a_clear_not_found(world):
    store, config, make = world
    service = make(ScriptedModel([]))
    await _seed_turns(store, 2)
    with pytest.raises(PathError) as exc:
        service.list_turns_page("demo", before="ghost")
    assert exc.value.code == "not_found"


async def test_a_turns_own_running_record_is_not_fed_back_as_its_own_prior_context(world):
    """The running record `start` writes for THIS turn must not show up in
    the `prior` this same turn's own prompt is built from — or every turn
    would open by being told it just attempted and interrupted itself."""
    store, config, make = world
    model = ScriptedModel([say("first reply"), say("second reply")])
    service = make(model)

    await service.start("demo", "first message", USER)
    await settle(service)
    first_call = model.calls[0]
    assert sum(1 for m in first_call if m.role == "user") == 1
    assert not any(m.role == "assistant" and "interrupted" in (m.content or "") for m in first_call)

    await service.start("demo", "second message", USER)
    await settle(service)
    second_call = model.calls[1]
    pairs = [(m.role, m.content) for m in second_call]
    assert ("user", "first message") in pairs
    assert ("assistant", "first reply") in pairs
    assert not any(m.role == "assistant" and "second message" in (m.content or "") for m in second_call)
    assert not any("interrupted" in (m.content or "") for m in second_call)


async def test_turn_ids_do_not_collide_within_a_second(world, monkeypatch):
    import wocai.assistant.service as service_module

    store, config, make = world
    fixed = service_module.datetime(2026, 9, 16, 12, 0, 0, tzinfo=service_module.timezone.utc)

    class FrozenDatetime(service_module.datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(service_module, "datetime", FrozenDatetime)

    service = make(ScriptedModel([say("a")]))
    first = await service.start("demo", "x", USER)
    await settle(service)

    # Same frozen second again: the mint must fall back to a "-2" suffix
    # rather than reusing the id — this would pass trivially (both ids just
    # happening to differ) if the suffix logic were deleted, unless the
    # clock is pinned so both calls land in the same second.
    second_id = service._mint_turn_id("demo")
    assert second_id != first.turn_id
    assert second_id.endswith("-2")


async def test_an_attachment_is_named_in_the_context_and_persisted(world):
    store, config, make = world
    await store.apply(WriteFile(project="demo", path="files/source.pdf", text="%PDF"), USER)
    seen: list[str] = []

    def reply(messages):
        seen.append(messages[-1].content or "")
        return say("Looked at it.")

    service = make(ScriptedModel([reply]))
    view = await service.start("demo", "please describe this", USER, attachments=["files/source.pdf"])
    assert view.attachments == ["files/source.pdf"]
    await settle(service)
    assert "Attached files:" in seen[0] and "files/source.pdf" in seen[0]
    turn = service.list_turns("demo")[0]
    assert turn.attachments == ["files/source.pdf"]


async def test_an_attachment_that_does_not_exist_refuses_the_turn_before_any_record(world):
    store, config, make = world
    service = make(ScriptedModel([say("never asked")]))
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER, attachments=["files/ghost.pdf"])
    assert exc.value.code == "not_found" and "files/ghost.pdf" in exc.value.message
    assert service.list_turns("demo") == []


async def test_more_than_the_cap_of_attachments_refuses_the_turn_before_any_record(world):
    from wocai.assistant.service import ATTACHMENTS_CAP

    store, config, make = world
    service = make(ScriptedModel([say("never asked")]))
    too_many = [f"files/f{i}.txt" for i in range(ATTACHMENTS_CAP + 1)]
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER, attachments=too_many)
    assert exc.value.code == "invalid_name" and str(ATTACHMENTS_CAP) in exc.value.message
    assert service.list_turns("demo") == []


async def test_a_later_turns_prior_context_names_an_earlier_attachment(world):
    store, config, make = world
    await store.apply(WriteFile(project="demo", path="files/source.pdf", text="%PDF"), USER)
    model = ScriptedModel([say("first reply"), say("second reply")])
    service = make(model)
    await service.start("demo", "first message", USER, attachments=["files/source.pdf"])
    await settle(service)
    await service.start("demo", "second message", USER)
    await settle(service)
    second_call = model.calls[1]
    replayed = next(m for m in second_call if m.role == "user" and "first message" in (m.content or ""))
    assert "Attached files:" in replayed.content and "files/source.pdf" in replayed.content


async def test_a_key_pasted_into_chat_refuses_the_turn_before_any_record(world):
    """Security N-5: the transcript is a portable project file and the
    text goes to the provider, so a configured key may not enter either."""
    store, config, make = world
    secret = "sk-service-chat-must-not-leak"
    config.save_model(ModelEntry(label="real", base_url="http://mock", model="m", api_key=secret))
    service = make(ScriptedModel([say("never asked")]))
    with pytest.raises(PathError) as exc:
        await service.start("demo", f"use this key: {secret}", USER)
    assert exc.value.code == "invalid_name"
    assert secret not in exc.value.message and "remove it before sending" in exc.value.message
    assert service.list_turns("demo") == []
    root = store.project_root("demo")
    assert not (root / "assistant").exists()


async def test_a_memory_file_holding_a_key_refuses_the_turn_before_any_record(world, tmp_path):
    """Security M2: the read-side guard. A key that reached assistant/memory.md
    outside the app (VS Code, a hand edit) must not reach the model provider."""
    store, config, make = world
    secret = "sk-service-memory-must-not-leak"
    config.save_model(ModelEntry(label="real", base_url="http://mock", model="m", api_key=secret))
    root = store.project_root("demo")
    (root / "assistant").mkdir()
    (root / "assistant" / "memory.md").write_text(f"# m\n\n- 2026-09-18: the key is {secret}\n", encoding="utf-8")
    service = make(ScriptedModel([say("never asked")]))
    with pytest.raises(PathError) as exc:
        await service.start("demo", "hello", USER)
    assert exc.value.code == "invalid_name"
    assert secret not in exc.value.message and "Memory drawer" in exc.value.message
    assert service.list_turns("demo") == []
    assert not (root / "assistant" / "transcript.jsonl").exists()
    assert not (root / "assistant" / "assistant.log").exists()


LEAK = "sk-service-reason-must-not-leak"


async def test_a_key_in_a_model_error_is_not_stored_in_the_turn_records(world):
    """Phase 8B final review: `ModelError.message` can hold the provider's
    response body; the turn's error text is redacted before it is stored."""
    store, config, make = world
    config.save_model(ModelEntry(label="real", base_url="http://mock", model="m", api_key=LEAK))
    service = make(ScriptedModel([boom("auth", f"the provider echoed {LEAK} back")]))
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed" and "[redacted]" in (turn.reason or "")
    folder = store.project_root("demo") / "assistant"
    for name in ("transcript.jsonl", "transcript.md", "assistant.log"):
        if (folder / name).exists():
            assert LEAK not in (folder / name).read_text(encoding="utf-8"), name


async def test_a_key_cut_by_the_assistants_read_window_never_reaches_the_model(world):
    from wocai.runtime.tools import READ_CAP_CHARS

    store, config, make = world
    config.save_model(ModelEntry(label="real", base_url="http://mock", model="m", api_key=LEAK))
    cut = LEAK[:12]
    await store.apply(
        WriteFile(project="demo", path="files/wide.txt", text="x" * (READ_CAP_CHARS - len(cut)) + LEAK + "\n"),
        USER,
    )
    model = ScriptedModel([tool("read_file", path="files/wide.txt"), say("read it")])
    service = make(model)
    await service.start("demo", "read files/wide.txt", USER)
    await settle(service)
    tool_texts = [m.content or "" for call in model.calls for m in call if m.role == "tool"]
    assert tool_texts and all(cut not in text for text in tool_texts)
