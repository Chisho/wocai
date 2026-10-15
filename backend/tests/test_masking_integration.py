"""The masking view in the loop (Phase 8D, Task 7), under the fake LLM.

The loop sends the view `build_request_view` returns; the message list it
keeps is not changed. A clearing is a `mask` event: the run manager records
it in run.json, in run.log and in the stage section of that attempt; the
Assistant writes it to assistant.log. No test here spends a token.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.env_helpers import ready_env, run_manager, run_managers
from tests.fake_llm import ScriptedModel, fail, finish, say, tool
from tests.user_helpers import set_assistant_model
from tests.worker_harness import worker_client
from wocai.assistant.service import AssistantService
from wocai.models.types import ChatResponse, Message, ToolCall, ToolSpec, Usage
from wocai.runtime.loop import Budget, LoopEvent, run_loop
from wocai.runtime.masking import MaskingSettings
from wocai.runtime.tools import CLEARABLE, ToolResult
from wocai.store.canvas import Position
from wocai.store.commands import (
    Author,
    CreateAgent,
    CreateProject,
    CreateStage,
    UpdateAgentSettings,
    WriteFile,
)
from wocai.store.config import AppSettings, ConfigStore, Defaults, Masking, ModelEntry
from wocai.store.runstate import MaskRecord, RunState
from wocai.store.store import ProjectStore
from wocai.store.user_config import UserConfigStore

USER = Author()
RESULT_CHARS = 6_000
STUB_OPENING = "[Old tool result cleared:"
KEY = "sk-masking-leak-0123456789"


# -- the loop alone ---------------------------------------------------


class SizedToolset:
    """read_file and run_script answer with a fixed-size text; finish_stage
    ends the stage. No disk, no worker: the sizes are exact."""

    def __init__(self, filler: str = "x") -> None:
        self.filler = filler

    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(name=name, description=f"The {name} tool.", parameters={"type": "object"})
            for name in ("read_file", "run_script", "finish_stage")
        ]

    async def dispatch(self, call: ToolCall) -> ToolResult:
        if call.name == "finish_stage":
            return ToolResult(content="Stage finished.", terminal="finish", report="Done.")
        head = f"{call.name} {call.id}: "
        body = (self.filler * RESULT_CHARS)[: RESULT_CHARS - len(head)]
        return ToolResult(content=head + body)


def _chars(messages: list[Message]) -> int:
    """The same count the estimate makes: content, and each call's name and
    arguments."""
    return sum(
        len(m.content or "") + sum(len(c.name) + len(c.arguments) for c in m.tool_calls)
        for m in messages
    )


def metered(make: ChatResponse) -> Callable[[list[Message]], ChatResponse]:
    """A reply whose prompt_tokens is what a provider would report for the
    view it got: chars ÷ 4 of that view. Deterministic."""

    def reply(messages: list[Message]) -> ChatResponse:
        return make.model_copy(
            update={"usage": Usage(prompt_tokens=_chars(messages) // 4, completion_tokens=5)}
        )

    return reply


def seeded() -> list[Message]:
    return [
        Message(role="system", content="You are the agent. Do the stage."),
        Message(role="user", content="Run stage 10."),
    ]


def settings(**overrides) -> MaskingSettings:
    values = {"enabled": True, "trigger_ratio": 0.5, "keep_recent": 1, "min_clear_tokens": 1_000}
    values.update(overrides)
    return MaskingSettings(**values)


def canonical(message: Message) -> str:
    return json.dumps(message.model_dump(), sort_keys=True)


async def _run(model, *, messages=None, masking=None, trigger=30_000, toolset=None, redact=None):
    events: list[LoopEvent] = []

    async def observe(event: LoopEvent) -> None:
        events.append(event)

    messages = messages if messages is not None else seeded()
    outcome = await run_loop(
        adapter=model,
        messages=messages,
        toolset=toolset or SizedToolset(),
        redact=redact or (lambda text: text),
        budget=Budget(max_iterations=None, stage_token_budget=None),
        observer=observe,
        masking=masking,
        trigger_tokens=trigger,
        clearable=CLEARABLE,
    )
    return outcome, events, messages


def fifty_tool_calls() -> list:
    """50 tool iterations, read_file and run_script in turn, then finish."""
    replies = []
    for n in range(50):
        if n % 2 == 0:
            replies.append(metered(tool("read_file", path=f"notes/f{n:02d}.txt")))
        else:
            replies.append(metered(tool("run_script", path=f"s{n:02d}.py")))
    replies.append(metered(finish([], "Done.")))
    return replies


async def test_a_50_iteration_stage_keeps_the_message_wise_prefix_between_clearings():
    """Each iteration adds about 1,508 tokens (a 6,000-char result and its
    call). With a 30,000-token trigger and keep_recent 1, the view passes
    the trigger with 20 full results: the call of iteration 21 clears the 19
    oldest. Then 19 stubs and a growing tail of full results: the call of
    iteration 40 clears the next 19. Iteration 51 (finish) is far from a
    third one."""
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings())

    assert outcome.status == "finished" and outcome.iterations == 51
    clearings = [e for e in events if e.kind == "mask"]
    assert [(e.iteration, e.mask.count) for e in clearings] == [(21, 19), (40, 19)]
    for event in clearings:
        assert event.detail == (
            f"cleared {event.mask.count} tool results, about {event.mask.estimated_tokens} tokens"
        )
    cleared_at = {e.iteration for e in clearings}

    head = 2
    for index in range(1, len(model.calls)):
        before, after = model.calls[index - 1], model.calls[index]
        assert len(after) > len(before)
        changed = [
            j for j in range(len(before)) if canonical(before[j]) != canonical(after[j])
        ]
        # model.calls[index] is the request of iteration index + 1.
        if index + 1 in cleared_at:
            assert changed and min(changed) >= head
            assert all(STUB_OPENING in (after[j].content or "") for j in changed)
            # Only newly cleared results change: a stored stub never does.
            assert all(STUB_OPENING not in (before[j].content or "") for j in changed)
        else:
            assert changed == [], f"the prefix changed between iterations {index} and {index + 1}"

    tools = [json.dumps([t.model_dump() for t in offered]) for offered in model.tools_offered]
    assert len(set(tools)) == 1


async def test_the_messages_list_in_memory_is_unchanged_after_the_loop():
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings())

    assert any(e.kind == "mask" for e in events)
    assert not any(STUB_OPENING in (m.content or "") for m in messages)
    *results, finished = [m for m in messages if m.role == "tool"]
    assert len(results) == 50 and all(len(m.content) == RESULT_CHARS for m in results)
    assert finished.content == "Stage finished."
    # The last request was a view with stubs; the list itself holds every
    # original, and the last request is a prefix of it message by message.
    last = model.calls[-1]
    assert any(STUB_OPENING in (m.content or "") for m in last)
    assert [m.role for m in last] == [m.role for m in messages[: len(last)]]


async def test_disabled_masking_sends_the_full_list():
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(model, masking=settings(enabled=False))

    assert outcome.status == "finished"
    assert not any(e.kind == "mask" for e in events)
    for request in model.calls:
        assert not any(STUB_OPENING in (m.content or "") for m in request)
        assert [canonical(m) for m in request] == [canonical(m) for m in messages[: len(request)]]


async def test_no_masking_settings_send_the_full_list():
    """The default of `run_loop`: no settings, no masking."""
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, _ = await _run(model, masking=None)

    assert outcome.status == "finished"
    assert not any(e.kind == "mask" for e in events)
    assert not any(STUB_OPENING in (m.content or "") for r in model.calls for m in r)


async def test_a_cleared_result_that_held_a_key_never_reaches_the_adapter():
    """Review Focus 3. The loop redacts a result before it is stored; the
    stub is made from the stored text, so it gives the redacted length and
    never the key."""
    redacted = "[redacted]"
    model = ScriptedModel(fifty_tool_calls())
    outcome, events, messages = await _run(
        model,
        masking=settings(),
        toolset=SizedToolset(filler=KEY + " "),
        redact=lambda text: text.replace(KEY, redacted),
        trigger=10_000,
    )

    assert any(e.kind == "mask" for e in events)
    for request in model.calls:
        for message in request:
            assert KEY not in (message.content or "")
    assert all(KEY not in e.detail for e in events)
    stored = next(m for m in messages if m.role == "tool")
    stubbed = model.calls[-1][3]  # the first result, cleared by the last request
    assert STUB_OPENING in stubbed.content
    assert f"{len(stored.content)} chars" in stubbed.content


async def test_a_provider_with_no_usage_still_masks():
    """Review Focus 1. No usage block: the estimate is chars ÷ 4 of the
    whole view and of the tool specs, and the clearing still happens."""
    replies = []
    for n in range(30):
        replies.append(
            tool("read_file", path=f"f{n}.txt").model_copy(
                update={"usage": Usage(), "usage_reported": False}
            )
        )
    replies.append(finish([], "Done.").model_copy(update={"usage": Usage(), "usage_reported": False}))
    model = ScriptedModel(replies)
    outcome, events, _ = await _run(model, masking=settings())

    assert outcome.usage_known is False
    clearings = [e for e in events if e.kind == "mask"]
    assert clearings, "a provider with no usage block must still mask"
    assert STUB_OPENING in (model.calls[-1][3].content or "")


# -- runs -------------------------------------------------------------

MASK_SETTINGS = Masking(enabled=True, trigger_ratio=0.5, keep_recent=1, min_clear_tokens=0)
"""With context_window 1024 the trigger is 512 tokens: any request with two
6,000-char results is over it. keep_recent 1 keeps the newest result, so
each call from the third one on clears exactly one result: the one before
the newest."""


@pytest.fixture
async def world(tmp_path: Path):
    projects = tmp_path / "projects"
    projects.mkdir()
    (tmp_path / "config").mkdir()
    store = ProjectStore(projects_root=projects)
    config = ConfigStore(config_root=tmp_path / "config")
    config.save_model(
        ModelEntry(
            label="fake", base_url="http://mock", model="fake-1",
            api_key="fake-api-key-1234567890", context_window=1024,
        )
    )
    config.save_app_settings(
        AppSettings(defaults=Defaults(masking=MASK_SETTINGS))
    )
    set_assistant_model(config, "fake")
    await store.apply(CreateProject(name="demo"), USER)
    await store.apply(
        CreateAgent(project="demo", name="extractor", position=Position(x=0, y=0)), USER
    )
    await store.apply(CreateStage(project="demo", agent="extractor", name="extract"), USER)
    await store.apply(
        UpdateAgentSettings(project="demo", agent="extractor", model="fake", budgets={}), USER
    )
    for n in range(3):
        await store.apply(
            WriteFile(
                project="demo",
                path=f"agents/extractor/workspace/part{n}.txt",
                text=f"part {n}\n" + ("y" * 99 + "\n") * 60,
            ),
            USER,
        )
    await ready_env(store, "demo")
    return store, config


class OneModel:
    def __init__(self, adapter) -> None:
        self.adapter = adapter

    def adapter_for(self, label: str):
        return self.adapter


def runner(store, config, model):
    return run_manager(store=store, config=config, models=OneModel(model), executor=worker_client())


async def settle(run) -> None:
    await asyncio.gather(*list(run._tasks.values()), return_exceptions=True)


def reads() -> list:
    return [tool("read_file", path=f"agents/extractor/workspace/part{n}.txt") for n in range(3)]


def section_lines(report: str, marker: str) -> list[str]:
    """The masking lines of the one section whose heading holds `marker`."""
    sections = report.split("\n## ")
    found = [s for s in sections if s.startswith("Stage") and marker in s.split("\n", 1)[0]]
    assert len(found) == 1, (marker, report)
    return [line for line in found[0].splitlines() if line.startswith("Context masking:")]


def line(record: MaskRecord) -> str:
    """The report line of a clearing. Every clearing in these runs clears
    one result, so the noun is singular."""
    assert record.count == 1
    return (
        f"Context masking: cleared 1 tool result, about "
        f"{record.estimated_tokens} tokens (iteration {record.iteration})."
    )


async def test_each_clearing_is_in_run_json_and_in_the_stage_section(world):
    store, config = world
    model = ScriptedModel([*reads(), finish([], "Read the three parts.")])
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    records = final.stages[0].masking
    assert [(r.attempt, r.iteration, r.count) for r in records] == [(1, 3, 1), (1, 4, 1)]
    assert all(r.estimated_tokens > 0 for r in records)
    assert final.masking_settings == MASK_SETTINGS
    assert final.masking_trigger_tokens == 512  # 0.5 × the 1024-token window

    folder = f"agents/extractor/runs/{state.run_id}"
    report = store.read_file("demo", f"{folder}/run-report.md").text
    assert section_lines(report, "Stage 10") == [line(r) for r in records]
    log = store.read_file("demo", f"{folder}/run.log").text
    mask_lines = [l for l in log.splitlines() if "[mask]" in l]
    assert len(mask_lines) == 2
    assert f"10-extract #3 cleared 1 tool result, about {records[0].estimated_tokens} tokens" in mask_lines[0]
    # The request of iteration 3 had the first result cleared.
    assert STUB_OPENING in (model.calls[2][3].content or "")


class ThenHang:
    """Plays `script`, then a call that never returns — a backend stop
    lands during it."""

    label = "fake"
    max_tokens = None
    send_reasoning = False

    def __init__(self, script: list) -> None:
        self.inner = ScriptedModel(script)
        self.hanging = asyncio.Event()

    @property
    def calls(self):
        return self.inner.calls

    async def complete(self, messages, tools):
        if self.inner._script:
            return await self.inner.complete(messages, tools)
        self.inner.calls.append([m.model_copy(deep=True) for m in messages])
        self.hanging.set()
        await asyncio.sleep(3600)


async def test_a_stop_and_resume_puts_the_clearings_in_the_interrupted_section(world):
    """Review Focus 2. The attempt a backend stop ended gets its section at
    resume; its clearings were persisted live, so the section lists them."""
    store, config = world
    first = ThenHang(reads())
    run = runner(store, config, first)
    state = await run.start("demo", "extractor", USER)
    await asyncio.wait_for(first.hanging.wait(), timeout=10)
    await run.stop(timeout_s=5)

    folder = f"agents/extractor/runs/{state.run_id}"
    on_disk = RunState.model_validate_json(store.read_file("demo", f"{folder}/run.json").text)
    # Iteration 4 is the hanging call: its view cleared before the call.
    assert [(r.attempt, r.iteration) for r in on_disk.stages[0].masking] == [(1, 3), (1, 4)]

    second = ScriptedModel([*reads(), finish([], "Read the three parts again.")])
    again = runner(store, config, second)
    await again.resume("demo", "extractor", state.run_id, USER)
    await settle(again)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished"
    records = final.stages[0].masking
    assert [(r.attempt, r.iteration) for r in records] == [(1, 3), (1, 4), (2, 3), (2, 4)]
    report = store.read_file("demo", f"{folder}/run-report.md").text
    assert section_lines(report, "(INTERRUPTED)") == [line(r) for r in records[:2]]
    assert section_lines(report, "attempt 2") == [line(r) for r in records[2:]]


async def test_masking_state_starts_empty_on_a_resume(world):
    """A resumed attempt builds a new message list and a new MaskState: its
    first request holds no stub, and it clears exactly as the first attempt
    did, one result at iteration 3."""
    store, config = world
    first = ScriptedModel([*reads(), fail("reading", "a second try")])
    run = runner(store, config, first)
    state = await run.start("demo", "extractor", USER)
    await settle(run)
    failed = store.read_run("demo", "extractor", state.run_id, live=set())
    assert failed.status == "failed"
    assert [(r.attempt, r.iteration, r.count) for r in failed.stages[0].masking] == [
        (1, 3, 1), (1, 4, 1)
    ]

    second = ScriptedModel([*reads(), finish([], "Done on the second try.")])
    again = runner(store, config, second)
    await again.resume("demo", "extractor", state.run_id, USER)
    await settle(again)

    assert not any(STUB_OPENING in (m.content or "") for m in second.calls[0])
    assert not any(STUB_OPENING in (m.content or "") for m in second.calls[1])
    assert STUB_OPENING in (second.calls[2][3].content or "")
    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert [(r.attempt, r.iteration, r.count) for r in final.stages[0].masking] == [
        (1, 3, 1), (1, 4, 1), (2, 3, 1), (2, 4, 1)
    ]
    report = store.read_file("demo", f"agents/extractor/runs/{state.run_id}/run-report.md").text
    records = final.stages[0].masking
    assert section_lines(report, "(FAILED)") == [line(r) for r in records[:2]]
    assert section_lines(report, "attempt 2") == [line(r) for r in records[2:]]


# -- the Assistant ----------------------------------------------------


async def test_an_assistant_turn_masks_inside_the_turn_and_logs_the_line(world):
    store, config = world
    model = ScriptedModel([*reads(), say("I read the three parts.")])
    runs, environments = run_managers(
        store=store, config=config, models=OneModel(model), executor=worker_client()
    )
    service = AssistantService(
        store=store, config=config, user_config=UserConfigStore(config), runs=runs,
        environments=environments, models=OneModel(model),
    )
    await service.start("demo", "read the three parts", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)

    done = service.list_turns("demo")[0]
    assert done.status == "finished"
    # A clearing is not a step of the turn: the chat shows no line for it.
    assert AssistantService._step_for(
        LoopEvent(kind="mask", iteration=3, detail="cleared 1 tool result, about 9 tokens")
    ) is None
    assert STUB_OPENING in (model.calls[2][3].content or "")
    assert "Call read_file again with the same arguments" in model.calls[2][3].content
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    mask_lines = [l for l in log.splitlines() if "[mask]" in l]
    assert len(mask_lines) == 2
    assert "#3 cleared 1 tool result, about " in mask_lines[0]
    assert "#4 cleared 1 tool result, about " in mask_lines[1]


async def test_a_tool_result_seeded_in_the_head_is_never_stubbed():
    """R7: the seeded messages are the head, even when one of them is a
    large tool result. Clearings happen after it, never to it."""
    seeded_call = ToolCall(id="seed", name="read_file", arguments='{"path": "big.txt"}')
    messages = [
        *seeded(),
        Message(role="assistant", tool_calls=[seeded_call]),
        Message(role="tool", tool_call_id="seed", content="s" * 40_000),
    ]
    replies = [metered(tool("read_file", path=f"f{n}.txt")) for n in range(25)]
    model = ScriptedModel([*replies, metered(finish([], "Done."))])
    outcome, events, _ = await _run(model, messages=messages, masking=settings())

    assert outcome.status == "finished"
    assert any(e.kind == "mask" for e in events)
    assert any(STUB_OPENING in (m.content or "") for m in model.calls[-1])
    for request in model.calls:
        assert request[3].content == "s" * 40_000


async def test_a_model_entry_deleted_between_stages_does_not_fail_the_next_stage(world):
    """A missing entry at a stage start gives no context window, so the
    flat trigger applies; the masking lookup adds no failure. With the
    1024-token window, stage 20's three reads would clear at iterations 3
    and 4; under the flat 100,000-token trigger nothing is cleared."""
    store, config = world
    await store.apply(CreateStage(project="demo", agent="extractor", name="report"), USER)

    def delete_then_finish(messages):
        config.delete_model("fake")
        return finish([], "Stage 10 done.")

    model = ScriptedModel([delete_then_finish, *reads(), finish([], "Read the three parts.")])
    run = runner(store, config, model)
    state = await run.start("demo", "extractor", USER)
    await settle(run)

    final = store.read_run("demo", "extractor", state.run_id, live=set())
    assert final.status == "finished", final.reason
    assert [s.ended_by for s in final.stages] == ["finish_stage", "finish_stage"]
    assert final.stages[1].masking == []
    assert final.masking_trigger_tokens == 100_000  # stage 20 ran under the flat trigger
    assert not any(STUB_OPENING in (m.content or "") for r in model.calls for m in r)


async def test_an_assistant_turn_with_no_model_entry_uses_the_flat_trigger(world):
    store, config = world
    config.delete_model("fake")
    model = ScriptedModel([*reads(), say("I read the three parts.")])
    runs, environments = run_managers(
        store=store, config=config, models=OneModel(model), executor=worker_client()
    )
    service = AssistantService(
        store=store, config=config, user_config=UserConfigStore(config), runs=runs,
        environments=environments, models=OneModel(model),
    )
    await service.start("demo", "read the three parts", USER)
    await asyncio.gather(*list(service._tasks.values()), return_exceptions=True)

    done = service.list_turns("demo")[0]
    assert done.status == "finished", done.reason
    log = (store.project_root("demo") / "assistant" / "assistant.log").read_text(encoding="utf-8")
    assert "[mask]" not in log
