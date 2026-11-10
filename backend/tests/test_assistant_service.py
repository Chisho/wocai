"""The Assistant service (copilot-local design §8.3): one turn is one start
of the fake Copilot in the project folder. The fake runs `wocai` commands
through the exchange of the turn, whose calls run on the test's event loop,
and edits files itself. A `wait_for` action holds a turn until the test writes the
gate file. No Copilot request is spent."""

import asyncio
import json
from pathlib import Path

import pytest

from tests.copilot_helpers import attempt_folders, final, queue_runs, say, shell, use_fake_copilot, write
from tests.local_runs import assistant_service
from wocai.assistant.service import ATTACHMENTS_CAP, AssistantService
from wocai.store.attempts import AttemptStore
from wocai.store.commands import Author, CreateProject, RecordAssistantTurn, WriteFile
from wocai.store.config import AppSettings, ConfigStore, Defaults
from wocai.store.paths import PathError
from wocai.store.store import ProjectStore
from wocai.store.transcript import TurnRecord

USER = Author()


def tool_start(name: str, arguments: dict) -> dict:
    """A fake Copilot action: the event of a tool call that starts."""
    return {"emit": {"type": "tool.execution_start", "data": {"toolName": name, "arguments": arguments}}}


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    await store.apply(CreateProject(name="demo"), USER)
    script = use_fake_copilot(monkeypatch, tmp_path)
    attempts = AttemptStore(tmp_path / "config")
    gate = tmp_path / "gate"

    def make(*turns: list[dict], events: list | None = None) -> AssistantService:
        """A service whose next turns are `turns`, done by the fake Copilot."""
        queue_runs(script, list(turns))

        async def emit(project, view):
            if events is not None:
                events.append(view.model_copy(deep=True))

        return assistant_service(store=store, config=config, attempts=attempts, emit=emit)

    yield store, attempts, gate, make
    # A held turn that a test left: let it end before the test ends.
    gate.write_text("go", encoding="utf-8")


async def settle(service: AssistantService) -> None:
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)


async def wait_until(predicate, seconds: float = 30) -> None:
    for _ in range(int(seconds / 0.05)):
        if predicate():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the condition did not come true in time")


def held(gate: Path) -> dict:
    return {"wait_for": str(gate)}


def prior_section(prompt: str) -> str:
    """The part of a turn's prompt that gives the earlier turns."""
    start = prompt.index("## The conversation before this message")
    return prompt[start : prompt.index("## The user's message")]


def prompt_of(store: ProjectStore, turn_id: str) -> str:
    return (store.project_root("demo") / "assistant" / "turns" / f"{turn_id}.md").read_text(encoding="utf-8")


async def test_a_turn_builds_something_and_is_recorded(world):
    store, attempts, gate, make = world
    events = []
    service = make(
        [
            tool_start("shell", {"command": "wocai add-node --type agent --name extractor"}),
            shell("wocai", "add-node", "--type", "agent", "--name", "extractor"),
            write("agents/extractor/soul.md", "# extractor\n"),
            say("Added the extractor agent and wrote its soul."),
            final("Added the extractor agent and wrote its soul."),
        ],
        events=events,
    )
    view = await service.start("demo", "add an extractor agent", USER)
    assert view.status == "running" and view.turn_id
    await settle(service)

    turns = service.list_turns("demo")
    assert len(turns) == 1
    done = turns[0]
    assert done.status == "finished", done.reason
    assert done.reply_text == "Added the extractor agent and wrote its soul."
    # The message and the final message are the same text: kept one time.
    assert done.messages == ["Added the extractor agent and wrote its soul."]
    assert [c.command for c in done.changes] == ["CreateAgent", "WriteFile"]
    assert done.changelog == "added Agent 'extractor', wrote soul.md"
    assert done.requested_by == USER
    assert done.model is None

    root = store.project_root("demo")
    assert (root / "agents" / "extractor" / "soul.md").read_text(encoding="utf-8") == "# extractor\n"
    assert (root / "assistant" / "transcript.md").is_file()
    log = (root / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert f"[start] {view.turn_id} add an extractor agent" in log
    assert f"[tool] {view.turn_id} shell" in log and "add-node" in log
    assert f"[end] {view.turn_id} finished" in log

    statuses = [e.status for e in events]
    assert statuses[0] == "running" and statuses[-1] == "finished"
    kinds = [s.kind for s in events[-1].steps]
    # Sandbox mode: the shell gives a start and a complete (F20).
    assert kinds == ["tool_call", "tool_call", "tool_result", "reply"]
    assert events[-1].steps[0].tool == "shell"
    assert events[-1].steps[1].tool == "powershell"
    assert events[-1].steps[2].tool == "shell" and "agents/extractor" in events[-1].steps[2].text
    assert events[-1].steps[3].text == "Added the extractor agent and wrote its soul."
    assert attempt_folders(attempts) == []


async def test_every_write_of_a_turn_is_authored_by_the_turn(world, monkeypatch):
    store, attempts, gate, make = world
    seen = []
    original = store.apply

    async def spy(cmd, author):
        seen.append((type(cmd).__name__, author))
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make(
        [shell("wocai", "add-node", "--type", "agent", "--name", "a"), write("agents/a/soul.md", "# a\n"), final("ok")]
    )
    view = await service.start("demo", "x", USER)
    await settle(service)
    turn_author = Author(kind="assistant", id=view.turn_id)
    assert all(author == turn_author for _, author in seen)
    assert {name for name, _ in seen} >= {
        "CreateAgent", "ReconcileDiskChange", "WriteTurnPrompt", "AppendAssistantLog", "RecordAssistantTurn",
    }


async def test_one_live_turn_per_project(world):
    store, attempts, gate, make = world
    service = make([held(gate), final("done")])
    await service.start("demo", "first", USER)
    with pytest.raises(PathError) as exc:
        await service.start("demo", "second", USER)
    assert exc.value.code == "turn_in_progress"
    gate.write_text("go", encoding="utf-8")
    await settle(service)
    assert len(service.list_turns("demo")) == 1


async def test_a_failed_start_does_not_leak_the_live_slot(world):
    """A start() that raises after the turn_in_progress guard (here: a
    corrupt canvas.json, hit while building the snapshot for the prompt)
    must not leave the project wedged behind a phantom live turn."""
    store, attempts, gate, make = world
    root = store.project_root("demo")
    (root / "canvas.json").write_text("not json", encoding="utf-8")
    service = make()

    with pytest.raises(PathError) as first:
        await service.start("demo", "x", USER)
    with pytest.raises(PathError) as second:
        await service.start("demo", "x", USER)

    assert first.value.code == second.value.code == "not_found"
    assert "demo" not in service._live
    assert not service.has_live_turn("demo")


async def test_a_record_failure_still_ends_the_turn_visibly(world, monkeypatch):
    """If RecordAssistantTurn itself cannot be written, the fallback in
    supervise() must still mark the view failed and notify — without going
    back through the store, since the store write is what just failed.

    Only the TERMINAL record is made to fail: `start` writes its own
    `running` record on the way in, and that one must still land."""
    store, attempts, gate, make = world
    events = []
    original = store.apply

    async def spy(cmd, author):
        if type(cmd).__name__ == "RecordAssistantTurn" and cmd.record.status != "running":
            raise RuntimeError("disk full")
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make([final("done")], events=events)
    await service.start("demo", "x", USER)
    await settle(service)

    assert events[-1].status == "failed"
    assert "could not record the turn" in events[-1].reason
    assert "demo" not in service._live


async def test_a_copilot_error_fails_the_turn_with_its_last_stderr_line(world):
    store, attempts, gate, make = world
    service = make([{"stderr": "Starting."}, {"stderr": "Error: the model gpt-x is not available."}, {"exit": 2}])
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed"
    assert turn.reason == "Error: the model gpt-x is not available."
    assert turn.reply_text is None
    assert attempt_folders(attempts) == []


async def test_a_copilot_that_ends_with_no_message_finishes_and_says_so(world):
    store, attempts, gate, make = world
    service = make([])
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "finished"
    assert turn.reply_text is None
    assert turn.reason == "Copilot ended and gave no message."


async def test_an_error_event_is_an_error_step(world):
    store, attempts, gate, make = world
    events = []
    service = make([{"emit": {"type": "session.error", "data": {"message": "rate limited"}}}, final("ok")], events=events)
    await service.start("demo", "x", USER)
    await settle(service)
    errors = [s for s in events[-1].steps if s.kind == "error"]
    assert [(s.text, s.is_error) for s in errors] == [("rate limited", True)]


async def test_intermediate_replies_are_live_in_order_and_on_disk_at_the_end(world):
    """D10 and fix round 1 (M7): a message given between tool calls is in
    the live view at once, so a reload during the turn (`list_turns`) has
    it, and in assistant.log. transcript.jsonl gets no line for it: one line
    at the start and one at the end, with every message."""
    store, attempts, gate, make = world
    service = make(
        [
            say("Looking at the canvas first."),
            held(gate),
            say("Now adding the agent."),
            final("Done."),
        ]
    )
    view = await service.start("demo", "x", USER)
    await wait_until(lambda: service.list_turns("demo")[0].messages)
    mid = service.list_turns("demo")[0]
    assert mid.status == "running"
    assert mid.messages == ["Looking at the canvas first."]
    assert [s.kind for s in mid.steps] == ["reply"]
    jsonl = store.project_root("demo") / "assistant" / "transcript.jsonl"
    assert len(jsonl.read_text(encoding="utf-8").splitlines()) == 1
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert f"[message] {view.turn_id} Looking at the canvas first." in log
    gate.write_text("go", encoding="utf-8")
    await settle(service)
    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    assert done.messages == ["Looking at the canvas first.", "Now adding the agent.", "Done."]
    md = (store.project_root("demo") / "assistant" / "transcript.md").read_text(encoding="utf-8")
    assert "Looking at the canvas first.\n\nNow adding the agent.\n\nDone." in md
    assert len(jsonl.read_text(encoding="utf-8").splitlines()) == 2


async def test_a_failed_turn_keeps_the_replies_it_gave(world):
    store, attempts, gate, make = world
    service = make([say("Here is what I found so far."), {"stderr": "Error: lost the session"}, {"exit": 1}])
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.status == "failed"
    assert turn.messages == ["Here is what I found so far."]
    assert turn.reason == "Error: lost the session"


async def test_a_full_length_reply_is_persisted_uncapped(world):
    """`STEP_TEXT_CAP` (200 characters) bounds the live `Step` only —
    `TurnRecord.messages` keeps the full reply (D10)."""
    store, attempts, gate, make = world
    long_reply = "A" * 250
    service = make([final(long_reply)])
    await service.start("demo", "x", USER)
    await settle(service)
    turn = service.list_turns("demo")[0]
    assert turn.messages == [long_reply]
    assert turn.reply_text == long_reply


async def test_live_is_registered_before_notify_so_a_read_in_the_gap_sees_running(world):
    """D10 delta 4: a read landing between the running record and the
    first event must see this turn as `running`, not `interrupted`."""
    store, attempts, gate, make = world
    service = make([held(gate), final("done")])
    seen: list[str] = []

    async def spying_notify(project, view):
        seen.append(service.list_turns(project)[0].status)

    service._emit = spying_notify
    await service.start("demo", "x", USER)
    assert seen[0] == "running"
    gate.write_text("go", encoding="utf-8")
    await settle(service)


async def test_cancel_ends_the_turn_and_keeps_what_landed(world):
    store, attempts, gate, make = world
    service = make([shell("wocai", "add-node", "--type", "agent", "--name", "a"), held(gate), final("never")])
    view = await service.start("demo", "x", USER)
    await wait_until(lambda: (store.project_root("demo") / "agents" / "a").is_dir())
    await wait_until(lambda: any(e.command == "CreateAgent" for e in store.history("demo").entries))
    cancelled = await service.cancel("demo", view.turn_id, USER)
    assert cancelled.status == "cancelled"
    assert cancelled.reason == "Cancelled by local"
    assert [c.command for c in cancelled.changes] == ["CreateAgent"]
    assert (store.project_root("demo") / "agents" / "a").is_dir()
    assert "demo" not in service._live
    assert attempt_folders(attempts) == []


async def test_a_cancel_whose_record_fails_still_ends_the_turn_visibly(world, monkeypatch):
    """The cancel branch of supervise() has the same fallback as the
    failure branch: a terminal event, and no live turn left behind."""
    store, attempts, gate, make = world
    events = []
    original = store.apply

    async def spy(cmd, author):
        if type(cmd).__name__ == "RecordAssistantTurn" and cmd.record.status == "cancelled":
            raise RuntimeError("disk full")
        return await original(cmd, author)

    monkeypatch.setattr(store, "apply", spy)
    service = make([write("{prompt_dir}/started.txt", "yes"), held(gate), final("never")], events=events)
    view = await service.start("demo", "x", USER)
    await wait_until(lambda: (store.project_root("demo") / "assistant/turns/started.txt").exists())
    await service.cancel("demo", view.turn_id, USER)
    assert events[-1].status == "cancelled"
    assert "could not record the turn" in events[-1].reason
    assert "demo" not in service._live
    assert not service.has_live_turn("demo")


async def test_a_cancelled_turn_keeps_the_reply_it_gave_before_the_cancel(world):
    store, attempts, gate, make = world
    service = make([say("Adding it now."), held(gate), final("never")])
    view = await service.start("demo", "x", USER)
    await wait_until(lambda: service.list_turns("demo")[0].messages)
    cancelled = await service.cancel("demo", view.turn_id, USER)
    assert cancelled.status == "cancelled"
    assert cancelled.messages == ["Adding it now."]


async def test_list_turns_shows_finished_ones_and_the_live_one(world):
    store, attempts, gate, make = world
    service = make([final("one")])
    await service.start("demo", "first", USER)
    await settle(service)

    service2 = make([held(gate), final("two")])
    live = await service2.start("demo", "second", USER)
    listed = service2.list_turns("demo")
    assert [t.status for t in listed] == ["finished", "running"]
    assert listed[1].turn_id == live.turn_id
    gate.write_text("go", encoding="utf-8")
    await settle(service2)


async def test_a_turn_is_on_disk_as_running_from_its_start(world):
    store, attempts, gate, make = world
    service = make([held(gate), final("done")])
    view = await service.start("demo", "first", USER)
    on_disk = store.list_turns("demo", live={view.turn_id})
    assert [t.status for t in on_disk] == ["running"] and on_disk[0].user_text == "first"
    assert [t.status for t in store.list_turns("demo")] == ["interrupted"]
    gate.write_text("go", encoding="utf-8")
    await settle(service)
    assert [t.status for t in service.list_turns("demo")] == ["finished"]


async def _seed_turns(store, n: int) -> list[str]:
    """`n` finished turns straight into the store, bypassing Copilot —
    paging cares about ordering and counts, not about running a turn."""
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
    store, attempts, gate, make = world
    service = make()
    ids = await _seed_turns(store, 5)
    page, has_more = service.list_turns_page("demo", limit=3)
    assert [t.turn_id for t in page] == ids[-3:]
    assert has_more is True


async def test_paging_with_before_returns_the_older_page_and_has_more_false_at_the_start(world):
    store, attempts, gate, make = world
    service = make()
    ids = await _seed_turns(store, 5)
    page, has_more = service.list_turns_page("demo", before=ids[-3], limit=3)
    assert [t.turn_id for t in page] == ids[:2]
    assert has_more is False


async def test_paging_an_unknown_before_id_is_a_clear_not_found(world):
    store, attempts, gate, make = world
    service = make()
    await _seed_turns(store, 2)
    with pytest.raises(PathError) as exc:
        service.list_turns_page("demo", before="ghost")
    assert exc.value.code == "not_found"


async def test_a_turns_own_running_record_is_not_fed_back_as_its_own_prior_context(world):
    """The running record `start` writes for THIS turn must not show up in
    the earlier turns of this same turn's prompt — or every turn would open
    by being told it just attempted and interrupted itself."""
    store, attempts, gate, make = world
    service = make([final("first reply")], [final("second reply")])

    first = await service.start("demo", "first message", USER)
    await settle(service)
    earlier = prior_section(prompt_of(store, first.turn_id))
    assert "This is the first turn of this project." in earlier
    assert "first message" not in earlier and "interrupted" not in earlier

    second = await service.start("demo", "second message", USER)
    await settle(service)
    earlier = prior_section(prompt_of(store, second.turn_id))
    assert "**User:** first message" in earlier
    assert "**Assistant:** first reply" in earlier
    assert "second message" not in earlier and "interrupted" not in earlier


async def test_the_prompt_gives_the_last_ten_turns_only(world):
    store, attempts, gate, make = world
    ids = await _seed_turns(store, 12)
    service = make([final("ok")])
    view = await service.start("demo", "next", USER)
    await settle(service)
    earlier = prior_section(prompt_of(store, view.turn_id))
    assert [turn_id for turn_id in ids if f"### Turn {turn_id}" in earlier] == ids[-10:]


async def test_turn_ids_do_not_collide_within_a_second(world, monkeypatch):
    import wocai.assistant.service as service_module

    store, attempts, gate, make = world
    fixed = service_module.datetime(2026, 9, 16, 12, 0, 0, tzinfo=service_module.timezone.utc)

    class FrozenDatetime(service_module.datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(service_module, "datetime", FrozenDatetime)

    service = make([final("a")])
    first = await service.start("demo", "x", USER)
    await settle(service)

    # Same frozen second again: the mint must fall back to a "-2" suffix
    # rather than reusing the id.
    second_id = service._mint_turn_id("demo")
    assert second_id != first.turn_id
    assert second_id.endswith("-2")


async def test_an_attachment_is_named_in_the_prompt_and_persisted(world):
    store, attempts, gate, make = world
    await store.apply(WriteFile(project="demo", path="files/source.pdf", text="%PDF"), USER)
    service = make([final("Looked at it.")])
    view = await service.start("demo", "please describe this", USER, attachments=["files/source.pdf"])
    assert view.attachments == ["files/source.pdf"]
    await settle(service)
    prompt = prompt_of(store, view.turn_id)
    assert prompt.endswith("## Attached files\n\n- files/source.pdf\n")
    turn = service.list_turns("demo")[0]
    assert turn.attachments == ["files/source.pdf"]


async def test_an_attachment_that_does_not_exist_refuses_the_turn_before_any_record(world):
    store, attempts, gate, make = world
    service = make()
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER, attachments=["files/ghost.pdf"])
    assert exc.value.code == "not_found" and "files/ghost.pdf" in exc.value.message
    assert service.list_turns("demo") == []


async def test_more_than_the_cap_of_attachments_refuses_the_turn_before_any_record(world):
    store, attempts, gate, make = world
    service = make()
    too_many = [f"files/f{i}.txt" for i in range(ATTACHMENTS_CAP + 1)]
    with pytest.raises(PathError) as exc:
        await service.start("demo", "x", USER, attachments=too_many)
    assert exc.value.code == "invalid_name" and str(ATTACHMENTS_CAP) in exc.value.message
    assert service.list_turns("demo") == []


async def test_a_later_turns_prompt_names_an_earlier_attachment(world):
    store, attempts, gate, make = world
    await store.apply(WriteFile(project="demo", path="files/source.pdf", text="%PDF"), USER)
    service = make([final("first reply")], [final("second reply")])
    await service.start("demo", "first message", USER, attachments=["files/source.pdf"])
    await settle(service)
    second = await service.start("demo", "second message", USER)
    await settle(service)
    earlier = prior_section(prompt_of(store, second.turn_id))
    assert "**User:** first message\n\nAttached files: files/source.pdf" in earlier


async def test_the_prompt_file_is_a_trail_and_no_history_entry(world):
    """The prompt and the session are the turn's records: the store writes
    the prompt, and neither is an undoable change."""
    store, attempts, gate, make = world
    service = make([final("ok")])
    view = await service.start("demo", "hello", USER)
    await settle(service)
    root = store.project_root("demo")
    assert (root / "assistant" / "turns" / f"{view.turn_id}.md").is_file()
    assert (root / "assistant" / "turns" / f"{view.turn_id}-session.md").is_file()
    assert all("assistant/" not in path for e in store.history("demo").entries for path in e.paths)
    argv = json.loads((root / "assistant" / "turns" / "argv.json").read_text(encoding="utf-8"))
    assert "--sandbox" in argv and "--add-dir" not in argv


async def test_an_edit_made_before_the_turn_is_not_the_turns(world):
    """The project is reconciled before the turn is live: an edit that the
    watcher has not recorded yet stays the watcher's, and "Undo this turn"
    does not take it."""
    store, attempts, gate, make = world
    root = store.project_root("demo")
    (root / "files").mkdir(exist_ok=True)
    (root / "files" / "early.md").write_text("made in VS Code", encoding="utf-8")
    service = make([write("files/late.md", "made by the turn"), final("ok")])
    view = await service.start("demo", "x", USER)
    await settle(service)
    by_path = {path: e.author for e in store.history("demo").entries for path in e.paths}
    assert by_path["files/early.md"] == Author(kind="disk_edit", id="watcher")
    assert by_path["files/late.md"] == Author(kind="assistant", id=view.turn_id)
    turn = service.list_turns("demo")[0]
    assert [c.paths for c in turn.changes] == [["files/late.md"]]


async def test_the_live_view_keeps_the_newest_steps_only(world):
    """Fix round 1 (M7): the view is sent whole on each event, so it keeps
    the last LIVE_STEPS steps; assistant.log has them all."""
    from wocai.assistant.service import LIVE_STEPS

    store, attempts, gate, make = world
    events = []
    service = make([*(say(f"step {i}") for i in range(LIVE_STEPS + 10)), final("ok")], events=events)
    view = await service.start("demo", "x", USER)
    await settle(service)
    assert max(len(e.steps) for e in events) == LIVE_STEPS
    assert [s.text for s in events[-1].steps][-1] == f"step {LIVE_STEPS + 9}"
    assert events[-1].steps[0].text == "step 10"
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert f"[message] {view.turn_id} step 0" in log


class TimeLimits:
    """A runner that records the time limit of each run it starts."""

    def __init__(self, runner) -> None:
        self._runner = runner
        self.seen: list[float] = []

    def __getattr__(self, name: str):
        # The mode and the venv of the real runner (`run_with_grant`).
        return getattr(self._runner, name)

    async def run(self, **fields):
        self.seen.append(fields["time_limit_s"])
        return await self._runner.run(**fields)


@pytest.mark.parametrize(("minutes", "seconds"), [(None, 900), (2, 120)])
async def test_the_turn_time_limit_of_the_settings_reaches_the_run(world, tmp_path, minutes, seconds):
    store, attempts, gate, make = world
    if minutes is not None:
        ConfigStore(config_root=tmp_path / "config").save_app_settings(
            AppSettings(defaults=Defaults(turn_time_limit_minutes=minutes))
        )
    service = make([final("ok")])
    spy = TimeLimits(service._runner)
    service._runner = spy
    await service.start("demo", "x", USER)
    await settle(service)
    assert spy.seen == [seconds]


async def test_a_turn_whose_attempt_folder_cannot_be_made_fails_with_the_error(world, monkeypatch):
    """W6: the turn records the exception, not "Copilot did not start"."""
    store, attempts, gate, make = world

    def broken():
        raise OSError(28, "There is not enough space on the disk")

    monkeypatch.setattr(attempts, "make", broken)
    service = make([final("never")])
    view = await service.start("demo", "Hello.", USER)
    await settle(service)
    turn = next(turn for turn in service.list_turns("demo") if turn.turn_id == view.turn_id)
    assert turn.status == "failed"
    assert turn.reason.startswith("OSError")
    assert attempt_folders(attempts) == []
